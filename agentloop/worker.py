"""Killable, bounded tool worker. No model-generated code is evaluated."""
import json
import sys
import time
from pathlib import Path

from .storage import Store, atomic_json
from .tools import execute_local


def execute_request(request):
    try:
        receipt = execute_local(Store(request["home"]), request["task_id"],
                                request["execution_id"], request["tool"],
                                request["arguments"], request["max_rows"])
        response = {"receipt": receipt}
    except Exception as exc:
        category = "permission" if isinstance(exc, PermissionError) else "parameter"
        if (not isinstance(exc, PermissionError) and isinstance(exc, (OSError, TimeoutError))
                and not isinstance(exc, FileNotFoundError)):
            category = "transient"
        response = {"error_type": category, "error_message": str(exc)}
    return response


def serve(connection):
    """Tool RPC only: dispatch order and task loops remain exclusively in LangGraph."""
    try:
        while True:
            request = connection.recv()
            if request is None:
                break
            if request.get("fault_pause"):
                connection.send({"worker_started": True})
                time.sleep(1)
            connection.send(execute_request(request))
    except (EOFError, BrokenPipeError):
        pass
    finally:
        connection.close()


def main():
    request = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    atomic_json(Path(sys.argv[2]), execute_request(request))


if __name__ == "__main__":
    main()
