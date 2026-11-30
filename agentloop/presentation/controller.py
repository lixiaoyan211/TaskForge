import concurrent.futures
from contextlib import closing
import json
import sqlite3
import threading
from pathlib import Path

from filelock import FileLock, Timeout

from ..storage import key_for


class UIService:
    """UI actions delegate to the existing service; no workflow or storage changes."""

    def __init__(self, app):
        self.app = app
        self.pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self._lock = threading.Lock()
        self.future = None
        self.active_id = None
        self.worker_errors = {}

    def busy(self):
        if self.future is not None and not self.future.done():
            return True
        try:
            with FileLock(str(self.app.store.home / "runner.lock"), timeout=0):
                return False
        except Timeout:
            return True

    def _submit(self, identifier, resume=False):
        self.active_id = identifier
        future = self.pool.submit(self.app.run, identifier, resume)
        self.future = future
        def finished(result):
            try:
                result.result()
            except Exception as exc:
                self.worker_errors[identifier] = f"{type(exc).__name__}: {exc}"
        future.add_done_callback(finished)

    def start(self, goal, files):
        with self._lock:
            if self.busy():
                raise ValueError("已有任务正在执行，请等待完成或先取消当前任务。")
            identifier = self.app.create(goal, files or [])
            self._submit(identifier)
            return identifier

    def resume(self, identifier):
        with self._lock:
            if self.busy():
                raise ValueError("已有执行或恢复正在进行，未重复提交。")
            task = self.app.inspect(identifier)["task"]
            if task["status"] != "interrupted":
                raise ValueError("只有已中断的任务可以恢复。已完成的任务可直接查看结果。")
            if task["options"]["variant"] in {"B0", "no_recovery"}:
                raise ValueError("该任务的实验配置关闭了跨进程恢复。")
            self._submit(identifier, resume=True)
            return "已提交恢复。界面将按真实执行记录更新。"

    def cancel(self, identifier):
        task = self.app.inspect(identifier)["task"]
        if task["status"] not in {"pending", "running"}:
            raise ValueError("当前任务没有正在进行的执行。")
        self.app.cancel(identifier)
        return "已请求取消；运行时将在工具边界处理，状态以账本为准。"

    def snapshot(self, identifier):
        snapshot = self.app.inspect(identifier)
        snapshot["evaluations"] = self.app.store.list("evaluation", identifier)
        snapshot["charges"] = [c for c in self.app.store.costs() if c["task_id"] == identifier]
        snapshot["checkpoint"] = checkpoint_metadata(self.app.store.home, identifier)
        snapshot["ui_worker_error"] = self.worker_errors.get(identifier)
        try:
            snapshot["cancel_requested"] = self.app.store.get("control", identifier).get("cancel", False)
        except KeyError:
            snapshot["cancel_requested"] = False
        snapshot["download_error"] = None
        snapshot["deliveries"] = []
        try:
            paths = self.app.delivery_paths(identifier)
            artifacts = {a["artifact_id"]: a for a in snapshot["artifacts"]}
            for aid, path in zip(snapshot["task"]["deliveries"], paths):
                artifact = artifacts[aid]
                # Native Gradio downloads still receive the unchanged validated backend path.
                snapshot["deliveries"].append({"id": aid, "name": artifact["display_name"],
                    "path": path, "size": Path(path).stat().st_size,
                    "type": Path(path).suffix.lower().lstrip("."), "checksum": artifact["checksum"]})
        except (ValueError, OSError, KeyError, PermissionError) as exc:
            snapshot["download_error"] = f"交付文件校验未通过：{exc}"
        return snapshot

    def history(self, query="", status="全部"):
        tasks = self.app.store.list("task")
        query = (query or "").strip().lower()
        selected = [task for task in tasks if (not query or query in task["id"].lower()
                    or query in task["goal"].lower()) and (status == "全部" or task["status"] == status)]
        selected.sort(key=lambda task: task["created"], reverse=True)
        return [{"task": task, "events": self.app.store.events(task["id"])} for task in selected]

    def close(self):
        self.pool.shutdown(wait=True)


def checkpoint_metadata(home, task_id):
    path = Path(home) / "checkpoints.db"
    if not path.is_file():
        return None
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
            connection.row_factory = sqlite3.Row
            row = connection.execute(
                "SELECT checkpoint_id,parent_checkpoint_id,metadata FROM checkpoints "
                "WHERE thread_id=? AND checkpoint_ns='' ORDER BY checkpoint_id DESC LIMIT 1",
                (task_id,)).fetchone()
            if row is None:
                return None
            data = dict(row)
            try:
                data["metadata"] = json.loads(data["metadata"])
            except (ValueError, TypeError):
                data["metadata"] = {"note": "元数据格式暂不支持展示"}
            data["scope"] = "该任务最后持久化的 Checkpoint；未记录每次恢复具体读取的 ID"
            return data
    except sqlite3.Error:
        return {"unavailable": "Checkpoint 元数据暂不可读，未更改数据库。"}


def snapshot_fingerprint(snapshot):
    return key_for(snapshot)


def uploaded_files(files):
    output = []
    for value in files or []:
        path = Path(value)
        output.append({"name": path.name, "type": path.suffix.lower().lstrip("."),
                       "size": path.stat().st_size})
    return output


def safe_task_id(value):
    value = (value or "").strip()
    if len(value) != 32 or not all(c in "0123456789abcdef" for c in value):
        raise ValueError("请输入完整的 32 位任务 ID，或从历史任务中选择。")
    return value
