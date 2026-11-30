import shutil
import time
from pathlib import Path
from typing import TypedDict

from filelock import FileLock, Timeout
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from .context import ContextManager
from .datasets import read_table
from .evaluation import FinalEvaluator, StepEvaluator
from .models import RunOptions, TaskPlan, ToolResult
from .planner import REFERENCE_ARGUMENTS, FixturePlanner, LLMProvider, Planner, validate_plan
from .registry import Registry
from .storage import Store, digest, safe_path, uid
from .tools import SCHEMAS, inspect_artifact


class GraphState(TypedDict, total=False):
    task_id: str
    route: str
    step_id: str | None
    result: dict | None
    error: str | None


def resolve(value, task):
    if isinstance(value, dict):
        if "ref" in value:
            from .models import OutputRef
            ref = OutputRef.model_validate(value)
            record = task["steps"][ref.ref]
            if record["status"] != "completed":
                raise ValueError("Reference is not completed")
            return record["result"]["data"][ref.field]
        return {k: resolve(v, task) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, task) for v in value]
    return value


class AgentLoop:
    def __init__(self, home=".agentloop"):
        self.store = Store(home)
        self.registry = Registry(self.store)
        self.context = ContextManager()
        self._planner = None

    def create(self, goal, inputs, options=None, fixture_plan=None):
        if not goal.strip():
            raise ValueError("Task goal cannot be empty")
        options = options or RunOptions()
        paths = [Path(p).resolve() for p in inputs]
        if not paths or len(paths) > options.limits.max_files:
            raise ValueError("Upload between 1 and max_files inputs")
        if len({p.name.casefold() for p in paths}) != len(paths):
            raise ValueError("Input basenames must be unique")
        for path in paths:
            if not path.is_file() or path.suffix.lower() not in {".csv", ".xlsx", ".md"}:
                raise ValueError("Only existing CSV, XLSX and Markdown files are accepted")
            if path.stat().st_size > options.limits.max_file_bytes:
                raise ValueError("Input exceeds file size limit")
        if fixture_plan is not None:
            validate_plan(TaskPlan.model_validate(fixture_plan))
        identifier = uid()
        root = self.store.task_dir(identifier)
        for name in ("inputs", "datasets", "temp", "artifacts"):
            (root / name).mkdir(parents=True, exist_ok=True)
        manifest = []
        total_rows = 0
        for path in paths:
            target = root / "inputs" / path.name
            shutil.copyfile(path, target)
            item = {"path": f"inputs/{path.name}", "size": target.stat().st_size,
                    "checksum": digest(target)}
            if path.suffix.lower() in {".xlsx", ".csv"}:
                frame = read_table(target)
                total_rows += len(frame)
                if total_rows > options.limits.max_rows:
                    raise ValueError("Total input rows exceed limit")
                item.update(columns=list(map(str, frame.columns)),
                            dtypes={str(k): str(v) for k, v in frame.dtypes.items()}, rows=len(frame))
            manifest.append(item)
        task = {"id": identifier, "goal": goal, "status": "pending", "manifest": manifest,
                "options": options.model_dump(), "fixture_plan": fixture_plan,
                "steps": {}, "completion_order": [], "plan": None, "attempts": 0, "requests": 0,
                "repairs": 0, "replans": 0, "active_seconds": 0.0, "created": time.time(),
                "final": None, "deliveries": [], "error": None}
        self.save(task)
        self.store.event(identifier, "task_created", mode="fixture" if fixture_plan else "model")
        return identifier

    def save(self, task):
        self.store.put("task", task["id"], task["id"], task)

    def cancel(self, task_id):
        self.store.get("task", task_id)
        self.store.put("control", task_id, task_id, {"cancel": True})
        self.store.event(task_id, "cancel_requested")

    def guard(self, task):
        try:
            if self.store.get("control", task["id"])["cancel"]:
                task["status"] = "cancelled"
                self.save(task)
                return False
        except KeyError:
            pass
        limits = task["options"]["limits"]
        if task["attempts"] > limits["max_attempts"] or task["active_seconds"] >= limits["task_seconds"]:
            raise RuntimeError("Task execution budget exhausted")
        return True

    def planner(self, task):
        if self._planner is None:
            self._planner = (FixturePlanner(task["fixture_plan"]) if task["fixture_plan"] is not None
                             else Planner(LLMProvider(self.store)))
        return self._planner

    def plan_node(self, state):
        task = self.store.get("task", state["task_id"])
        if not self.guard(task):
            return {"route": "end"}
        if task["plan"] is None:
            plan = self.planner(task).create(task)
            if len(plan.steps) > task["options"]["limits"]["max_steps"]:
                raise RuntimeError("Logical step budget exhausted")
            task = self.store.get("task", task["id"])
            task["plan"] = plan.model_dump()
            self.save(task)
            self.store.event(task["id"], "plan_created", plan=task["plan"])
        return {"route": "prepare"}

    def prepare_node(self, state):
        task = self.store.get("task", state["task_id"])
        if not self.guard(task):
            return {"route": "end"}
        plan = TaskPlan.model_validate(task["plan"])
        pending = [s for s in plan.steps
                   if task["steps"].get(s.step_id, {}).get("status") != "completed"]
        if not pending:
            return {"route": "final", "step_id": None}
        ready = next((s for s in pending if all(
            task["steps"].get(d, {}).get("status") == "completed" for d in s.depends_on)), None)
        if ready is None:
            raise ValueError("No executable step in validated plan")
        record = task["steps"].get(ready.step_id)
        if record is None or record.get("resolved") is None:
            arguments = resolve(ready.arguments, task)
            context = self.context.build(task, plan,
                                        task["options"]["variant"] not in {"B0", "no_context"})
            self.store.event(task["id"], "context_built", step_id=ready.step_id,
                             characters=len(context), estimated_tokens=(len(context) + 2) // 3,
                             estimator="characters_div_3_not_model_tokenizer",
                             configured_budget=task["options"]["limits"]["context_tokens"])
            try:
                bound = self.planner(task).bind(task, ready, arguments, context)
                # Equivalent symbolic refs are resolved identically for every variant.
                bound = resolve(bound, task)
                SCHEMAS[ready.tool].model_validate(bound)
            except (ValueError, KeyError) as exc:
                if task["options"]["variant"] in {"B0", "no_recovery"}:
                    raise
                return {"route": "repair", "step_id": ready.step_id, "error": str(exc)}
            # Models may bind text/configuration, but never substitute persisted data identities.
            def refs_unchanged(original, modified):
                if isinstance(original, dict):
                    for k, value in original.items():
                        if k in REFERENCE_ARGUMENTS:
                            if modified.get(k) != value:
                                raise PermissionError("Model changed an immutable input reference")
            refs_unchanged(arguments, bound)
            task = self.store.get("task", task["id"])
            record = {"step_id": ready.step_id, "tool": ready.tool, "resolved": bound,
                      "status": "pending", "retries": 0}
            task["steps"][ready.step_id] = record
            self.save(task)
        return {"route": "execute", "step_id": ready.step_id, "result": None}

    def execute_node(self, state):
        task = self.store.get("task", state["task_id"])
        if not self.guard(task):
            return {"route": "end"}
        record = task["steps"][state["step_id"]]
        if record["status"] == "completed":
            return {"route": "prepare", "result": record["result"]}
        if task["attempts"] >= task["options"]["limits"]["max_attempts"]:
            raise RuntimeError("Task execution budget exhausted")
        task["attempts"] += 1
        record["status"] = "running"
        self.save(task)
        options = RunOptions.model_validate(task["options"])
        result = self.registry.execute(task["id"], record["step_id"], record["tool"],
                                       record["resolved"], options.limits)
        return {"route": "evaluate", "result": result.model_dump()}

    def evaluate_node(self, state):
        task = self.store.get("task", state["task_id"])
        record = task["steps"][state["step_id"]]
        step = next(s for s in TaskPlan.model_validate(task["plan"]).steps
                    if s.step_id == state["step_id"])
        result = ToolResult.model_validate(state["result"])
        verdict = StepEvaluator(self.store).evaluate(task["id"], step, result)
        record.update(result=result.model_dump(), evaluation=verdict.model_dump())
        self.store.put("evaluation", uid(), task["id"],
                       {"step_id": step.step_id, **verdict.model_dump()})
        if verdict.passed:
            record["status"] = "completed"
            record.setdefault("completed_at", time.time())
            completed = task.setdefault("completion_order", [])
            if step.step_id not in completed:
                completed.append(step.step_id)
            if result.data.get("artifact_id"):
                artifact = self.store.get("artifact", result.data["artifact_id"])
                artifact["verified"] = True
                self.store.put("artifact", artifact["artifact_id"], task["id"], artifact)
            self.save(task)
            self.store.event(task["id"], "step_completed", step_id=step.step_id)
            self.registry._fault(task["id"], step.step_id, "after_step")
            return {"route": "prepare"}
        recovery = task["options"]["variant"] not in {"B0", "no_recovery"}
        category = result.error_type or "verification"
        if recovery and category == "transient" and record["retries"] < task["options"]["limits"]["max_retries"]:
            record["retries"] += 1
            record["status"] = "pending"
            self.save(task)
            self.store.event(task["id"], "retry_started", step_id=step.step_id,
                             retry=record["retries"])
            return {"route": "execute"}
        record["status"] = "failed"
        self.save(task)
        if recovery and category in {"parameter", "verification"}:
            return {"route": "repair", "error": result.error_message or str({
                "failed_checks": verdict.failed,
                "expected_contract": step.contract.model_dump(),
                "observed_schema": result.data.get("schema"),
                "observed_rows": result.data.get("rows"),
            })}
        task.update(status="failed", error=result.error_message or str(verdict.failed))
        self.save(task)
        return {"route": "end"}

    def repair_node(self, state):
        task = self.store.get("task", state["task_id"])
        if not self.guard(task):
            return {"route": "end"}
        counter = "repairs" if state.get("step_id") else "replans"
        maximum = task["options"]["limits"]["max_repairs" if counter == "repairs" else "max_replans"]
        if task[counter] >= maximum:
            task.update(status="failed", error="Repair/replanning limit exhausted")
            self.save(task)
            return {"route": "end"}
        task[counter] += 1
        self.save(task)
        old_plan = TaskPlan.model_validate(task["plan"])
        context = self.context.build(task, old_plan,
                                    task["options"]["variant"] not in {"B0", "no_context"})
        revised = self.planner(task).repair(task, old_plan, context, state.get("error"))
        task = self.store.get("task", task["id"])
        old = {s.step_id: s for s in old_plan.steps}
        for step in revised.steps:
            if step.step_id in task["steps"] and task["steps"][step.step_id]["status"] != "completed":
                task["steps"].pop(step.step_id)
        seen = set(task["steps"]) | set(old) | {s.step_id for s in revised.steps}
        if len(seen) > task["options"]["limits"]["max_steps"]:
            raise RuntimeError("Logical step budget exhausted")
        task["plan"] = revised.model_dump()
        self.save(task)
        self.store.event(task["id"], "plan_revised", version=revised.version)
        return {"route": "prepare", "result": None}

    def final_node(self, state):
        task = self.store.get("task", state["task_id"])
        if not self.guard(task):
            return {"route": "end"}
        plan = TaskPlan.model_validate(task["plan"])
        if task["options"]["variant"] == "B0":
            from .evaluation import evaluation
            verdict = evaluation({"steps_completed": True}, ["Runtime final verification disabled in B0"])
        else:
            verdict = FinalEvaluator(self.store).evaluate(task, plan)
        self.store.put("evaluation", uid(), task["id"],
                       {"step_id": None, **verdict.model_dump()})
        task["final"] = verdict.model_dump()
        if verdict.passed:
            task["deliveries"] = list(dict.fromkeys(
                task["steps"][s.step_id]["result"]["data"]["artifact_id"]
                for s in plan.steps if s.tool in {"write_excel", "write_markdown"}))
            # Only the last logical writer of a display name is delivered.
            named = {}
            for identifier in task["deliveries"]:
                artifact = self.store.get("artifact", identifier)
                if not artifact["verified"]:
                    raise ValueError("Unverified delivery")
                named[artifact["display_name"]] = identifier
            task["deliveries"] = list(named.values())
            task["status"] = "completed"
            self.save(task)
            self.store.event(task["id"], "task_completed", evaluation=task["final"])
            return {"route": "end"}
        self.save(task)
        if task["options"]["variant"] not in {"B0", "no_recovery"}:
            return {"route": "repair", "step_id": None, "error": str(verdict.failed)}
        task.update(status="failed", error=str(verdict.failed))
        self.save(task)
        return {"route": "end"}

    def graph(self, checkpointer):
        graph = StateGraph(GraphState)
        nodes = {"plan": self.plan_node, "prepare": self.prepare_node,
                 "execute": self.execute_node, "evaluate": self.evaluate_node,
                 "repair": self.repair_node, "final": self.final_node}
        for name, function in nodes.items():
            def timed(state, fn=function):
                started = time.monotonic()
                try:
                    return fn(state)
                finally:
                    task = self.store.get("task", state["task_id"])
                    task["active_seconds"] += time.monotonic() - started
                    self.save(task)
            graph.add_node(name, timed)
        graph.add_edge(START, "plan")
        destinations = {name: name for name in nodes} | {"end": END}
        for name in nodes:
            graph.add_conditional_edges(name, lambda state: state["route"], destinations)
        return graph.compile(checkpointer=checkpointer)

    def run(self, task_id, resume=False):
        # A single global runner lock implements the explicit single-task MVP contract.
        lock = FileLock(str(self.store.home / "runner.lock"))
        try:
            lock.acquire(timeout=0)
        except Timeout as exc:
            raise RuntimeError("Another task is running; duplicate run/resume rejected") from exc
        try:
            task = self.store.get("task", task_id)
            if "completion_order" not in task:
                task["completion_order"] = list(dict.fromkeys(
                    event["payload"]["step_id"] for event in self.store.events(task_id)
                    if event["type"] == "step_completed"))
            if task["status"] in {"completed", "cancelled"}:
                return task
            if resume and task["options"]["variant"] in {"B0", "no_recovery"}:
                raise ValueError("This variant disables cross-process recovery")
            if not resume and task["status"] != "pending":
                raise ValueError("Use resume for an existing interrupted task")
            if resume:
                task["status"] = "interrupted"
                self.save(task)
                self.store.event(task_id, "task_interrupted")
            for item in task["manifest"]:
                path = safe_path(self.store.task_dir(task_id), item["path"])
                if not path.exists() or digest(path) != item["checksum"]:
                    raise ValueError("Input manifest mismatch; create a new task")
            if resume:
                self.registry.reconcile(task_id)
            task["status"] = "running"
            task["error"] = None
            self.save(task)
            with SqliteSaver.from_conn_string(str(self.store.home / "checkpoints.db")) as saver:
                graph = self.graph(saver)
                config = {"configurable": {"thread_id": task_id}, "recursion_limit": 400}
                snapshot = graph.get_state(config)
                initial = None if resume and snapshot.next else {"task_id": task_id}
                graph.invoke(initial, config, durability="sync")
            return self.store.get("task", task_id)
        except Exception as exc:
            task = self.store.get("task", task_id)
            if task["status"] not in {"completed", "cancelled"}:
                task.update(status="failed", error=f"{type(exc).__name__}: {exc}")
                self.save(task)
                self.store.event(task_id, "task_failed", error=task["error"])
            raise
        finally:
            self.registry.close()
            if isinstance(self._planner, Planner):
                self._planner.provider.client.close()
            self._planner = None
            lock.release()

    def inspect(self, task_id):
        task = self.store.get("task", task_id)
        if task["status"] == "running":
            try:
                with FileLock(str(self.store.home / "runner.lock"), timeout=0):
                    task["status"] = "interrupted"
                    self.save(task)
            except Timeout:
                pass
        return {"task": task, "events": self.store.events(task_id),
                "executions": self.store.list("execution", task_id),
                "datasets": self.store.list("dataset", task_id),
                "artifacts": self.store.list("artifact", task_id)}

    def delivery_paths(self, task_id):
        task = self.store.get("task", task_id)
        return [str(safe_path(self.store.task_dir(task_id),
                              inspect_artifact(self.store, task_id, a).storage_path))
                for a in task["deliveries"]]
