import json
import multiprocessing
import os
import shutil

from pydantic import ValidationError

from .models import ToolResult
from .storage import atomic_json, digest, key_for, safe_path, uid
from .tools import SCHEMAS
from .worker import serve


class Registry:
    def __init__(self, store):
        self.store = store
        self._process = None
        self._connection = None

    def close(self):
        if self._connection is not None:
            self._connection.close()
            self._connection = None
        if self._process is not None:
            if self._process.is_alive():
                self._process.terminate()
            self._process.join(timeout=5)
            self._process.close()
            self._process = None

    def call_worker(self, request, timeout):
        if self._process is None or not self._process.is_alive():
            self.close()
            context = multiprocessing.get_context("spawn")
            parent, child = context.Pipe()
            self._process = context.Process(target=serve, args=(child,), daemon=True)
            self._process.start()
            child.close()
            self._connection = parent
        try:
            self._connection.send(request)
            if not self._connection.poll(timeout):
                self.close()
                raise TimeoutError("Tool worker exceeded execution deadline and was terminated")
            response = self._connection.recv()
            if response.get("worker_started"):
                self._fault(request["task_id"], request["step_id"], "during_tool")
                if not self._connection.poll(timeout):
                    self.close()
                    raise TimeoutError("Tool worker exceeded execution deadline and was terminated")
                response = self._connection.recv()
            return response
        except (EOFError, BrokenPipeError) as exc:
            self.close()
            raise ValueError("Tool worker exited without a result") from exc

    def _fault(self, task_id, step_id, phase):
        task = self.store.get("task", task_id)
        fault = task["options"].get("fault", {})
        if fault.get("fault_phase", fault.get("phase")) != phase:
            return
        target = fault.get("target_step_id", fault.get("step"))
        target_tool = fault.get("target_tool", fault.get("tool"))
        if target_tool:
            plan_step = next((s for s in task["plan"]["steps"] if s["step_id"] == step_id), None)
            if plan_step is None or plan_step["tool"] != target_tool:
                return
        if target and target != step_id:
            if any(s["step_id"] == target for s in task["plan"]["steps"]):
                return
            matches = [s["step_id"] for s in task["plan"]["steps"] if s["tool"] == target_tool
                       and all(s["arguments"].get(k) == v
                               for k, v in fault.get("argument_match", {}).items())]
            if matches != [step_id]:
                return
        if fault.get("argument_match"):
            plan_step = next(s for s in task["plan"]["steps"] if s["step_id"] == step_id)
            if not all(plan_step["arguments"].get(k) == v
                       for k, v in fault["argument_match"].items()):
                return
        marker = key_for([task_id, fault, phase])
        try:
            self.store.get("fault", marker)
            return
        except KeyError:
            pass
        self.store.put("fault", marker, task_id,
                       {"fired": True, "fault_id": fault.get("fault_id"), "step_id": step_id})
        self.store.event(task_id, "fault_injected", step_id=step_id, phase=phase,
                         fault_id=fault.get("fault_id"), target_step_id=target,
                         matched_exact_id=target == step_id)
        if phase == "transient":
            raise TimeoutError("Injected transient tool failure")
        if phase == "invalid_arguments":
            raise ValueError("Injected invalid parameter: expected a string dataset ID")
        if phase == "during_tool":
            self.close()
        # Deliberately bypass Python cleanup to test actual process recovery.
        os._exit(86)

    def publish(self, task_id, receipt):
        root = self.store.task_dir(task_id)
        for item in receipt["files"]:
            source = safe_path(root, item["source"])
            target = safe_path(root, item["target"])
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                if digest(target) != item["checksum"]:
                    raise ValueError("Immutable published file checksum mismatch")
                continue
            if digest(source) != item["checksum"]:
                raise ValueError("Staged file checksum mismatch")
            # Hard-link publication is atomic and fails if target already exists.
            # Staging and destination live on the same task filesystem.
            os.link(source, target)
        for item in receipt["files"]:
            if digest(safe_path(root, item["target"])) != item["checksum"]:
                raise ValueError("Published file checksum mismatch")

    def reconcile(self, task_id):
        root = self.store.task_dir(task_id)
        for execution in self.store.list("execution", task_id):
            if execution["status"] == "succeeded":
                # Never silently recompute a corrupted committed output.
                receipt = json.loads(safe_path(root, execution["receipt"]).read_text("utf-8"))
                for item in receipt["files"]:
                    if digest(safe_path(root, item["target"])) != item["checksum"]:
                        raise ValueError("Committed output missing or corrupt")
            elif execution["status"] == "started":
                receipt_path = safe_path(root, execution["receipt"])
                if receipt_path.exists():
                    receipt = json.loads(receipt_path.read_text("utf-8"))
                    self.publish(task_id, receipt)
                    self.store.finish_execution(execution, receipt)
                    self.store.event(task_id, "execution_reconciled", execution_id=execution["id"])

    def execute(self, task_id, step_id, tool, arguments, limits):
        try:
            self._fault(task_id, step_id, "invalid_arguments")
        except ValueError as exc:
            return ToolResult(success=False, error_type="parameter", error_message=str(exc))
        if tool not in SCHEMAS:
            return ToolResult(success=False, error_type="parameter", error_message="Unknown tool")
        try:
            SCHEMAS[tool].model_validate(arguments)
        except ValidationError as exc:
            return ToolResult(success=False, error_type="parameter", error_message=str(exc))
        key = key_for([task_id, step_id, tool, arguments])
        execution = next((e for e in self.store.list("execution", task_id)
                          if e["idempotency_key"] == key), None)
        if execution and execution["status"] == "succeeded":
            self.store.event(task_id, "execution_reused", execution_id=execution["id"])
            return ToolResult.model_validate(execution["result"])
        if execution is None:
            identifier = uid()
            suffix = ".xlsx" if tool == "write_excel" else ".md"
            execution = {"id": identifier, "task_id": task_id, "step_id": step_id,
                         "tool": tool, "arguments": arguments, "idempotency_key": key,
                         "status": "started", "receipt": f"temp/{identifier}/receipt.json",
                         "allocated_dataset_id": identifier + "d",
                         "allocated_artifact_id": identifier + "a",
                         "allocated_artifact_path": f"artifacts/{identifier}a{suffix}"}
        execution["status"] = "started"
        self.store.put("execution", execution["id"], task_id, execution)
        root = self.store.task_dir(task_id)
        temporary = safe_path(root, f"temp/{execution['id']}")
        if temporary.exists():
            # Only this execution's private, resolved directory is removed.
            if not temporary.is_relative_to((root / "temp").resolve()):
                raise PermissionError("Invalid staging directory")
            shutil.rmtree(temporary)
        temporary.mkdir(parents=True)
        request = {"home": str(self.store.home), "task_id": task_id,
                   "execution_id": execution["id"], "tool": tool, "arguments": arguments,
                   "max_rows": limits.max_rows}
        atomic_json(temporary / "request.json", request)
        self.store.event(task_id, "tool_called", step_id=step_id, tool=tool,
                         execution_id=execution["id"])
        try:
            self._fault(task_id, step_id, "transient")
            request["step_id"] = step_id
            fault = self.store.get("task", task_id)["options"].get("fault", {})
            request["fault_pause"] = fault.get("fault_phase") == "during_tool"
            response = self.call_worker(request, limits.tool_seconds)
            if "receipt" not in response:
                result = ToolResult(success=False, **response)
            else:
                receipt = response["receipt"]
                atomic_json(safe_path(root, execution["receipt"]), receipt)
                self._fault(task_id, step_id, "before_publish")
                self.publish(task_id, receipt)
                self._fault(task_id, step_id, "after_publish")
                self._fault(task_id, step_id, "before_commit")
                self.store.finish_execution(execution, receipt)
                self._fault(task_id, step_id, "after_result_persisted")
                self._fault(task_id, step_id, "after_commit")
                result = ToolResult.model_validate(receipt["result"])
        except TimeoutError as exc:
            result = ToolResult(success=False, error_type="transient", error_message=str(exc))
        except PermissionError as exc:
            result = ToolResult(success=False, error_type="permission", error_message=str(exc))
        except (ValueError, OSError) as exc:
            result = ToolResult(success=False, error_type="integrity", error_message=str(exc))
        if not result.success:
            execution.update(status="failed", result=result.model_dump())
            self.store.put("execution", execution["id"], task_id, execution)
        self.store.event(task_id, "tool_completed" if result.success else "tool_failed",
                         step_id=step_id, result=result.model_dump())
        return result
