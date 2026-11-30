"""V2 benchmark boundary: public tasks and private evaluation assets are loaded separately."""
import json
from pathlib import Path

from .models import TaskPlan
from .planner import validate_plan
from .storage import digest, safe_path


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def public_task(root, entry):
    path = safe_path(root, entry["case"])
    task = read_json(path)
    allowed = {"task_id", "dataset_version", "instruction", "input_files", "constraints"}
    if set(task) != allowed:
        raise ValueError("Public task must contain only instruction, inputs and user constraints")
    if task["task_id"] != entry["id"] or not task["instruction"].strip():
        raise ValueError("Public task identifier/instruction mismatch")
    forbidden = {"oracle", "expected", "reference_plan", "plan", "recipe"}
    def inspect(value):
        if isinstance(value, dict):
            if forbidden & value.keys():
                raise ValueError("Private evaluation data found in public task")
            for item in value.values():
                inspect(item)
        elif isinstance(value, list):
            for item in value:
                inspect(item)
    inspect(task)
    inputs = []
    for name in task["input_files"]:
        if Path(name).name != name or Path(name).suffix not in {".csv", ".xlsx", ".md"}:
            raise ValueError("Only explicitly named office inputs may be copied to Agent")
        candidate = safe_path(path.parent / "inputs", name)
        if not candidate.is_file():
            raise ValueError("Missing public input")
        inputs.append(candidate)
    goal = task["instruction"] + "\nUser constraints: " + json.dumps(task["constraints"], ensure_ascii=False)
    return {"goal": goal, "inputs": inputs, "task": task}


def reference_plan(root, entry):
    plan = read_json(safe_path(root, entry["reference_plan"]))
    validate_plan(TaskPlan.model_validate(plan))
    return plan


def fault_configuration(root, entry):
    return read_json(safe_path(root, entry["fault_config"])) if entry.get("fault_config") else {}


def verify_files(root, manifest):
    expected = manifest["files"]
    actual = {str(p.relative_to(root)).replace("\\", "/") for p in root.rglob("*")
              if p.is_file() and p != root / "manifest.json"}
    if actual != set(expected):
        raise ValueError("Manifest file set mismatch (missing or stale files)")
    for name, checksum in expected.items():
        if digest(safe_path(root, name)) != checksum:
            raise ValueError("Checksum mismatch: " + name)


def validate_date_contract(task, oracle):
    """V2.0.2 semantic dates cannot impose a hidden storage requirement."""
    contracts = task["constraints"].get("date_columns", {})
    expected_contracts = {}
    for output in oracle["outputs"]:
        dates = output.get("date_columns", [])
        storage = output.get("date_storage_types", {})
        if len(dates) != len(set(dates)) or not set(dates) <= set(output["columns"]):
            raise ValueError("Invalid date column contract")
        if not set(storage) <= set(dates) or any(t not in {"text", "native_date"} for t in storage.values()):
            raise ValueError("Invalid date storage contract")
        if {c for c, t in output["types"].items() if t == "date"} != set(dates):
            raise ValueError("Semantic date types disagree with declared columns")
        if dates:
            expected_contracts[output["name"]] = {c: {"semantic_type": "calendar_date",
                **({"storage_type": storage[c]} if c in storage else {})} for c in dates}
    if contracts != expected_contracts:
        raise ValueError("Public date storage/semantic contract and oracle disagree")


def validate_dataset(catalog, crosscheck=True):
    catalog = Path(catalog).resolve()
    root, index = catalog.parent, read_json(catalog)
    if index.get("version") != 2:
        raise ValueError("This validator requires a version-2 catalog")
    if index.get("dataset_version") not in {"2.0.1", "2.0.2"}:
        raise ValueError("Unknown evaluation contract version")
    verify_files(root, read_json(root / "manifest.json"))
    tasks = index["tasks"]
    if len(tasks) != 30 or len({t["id"] for t in tasks}) != 30:
        raise ValueError("Expected 30 unique cases")
    for category, total in (("ordinary", 12), ("context", 10), ("recovery", 8)):
        group = [t for t in tasks if t["category"] == category]
        if len(group) != total or sum(t["split"] == "dev" for t in group) != 2:
            raise ValueError("Category/split mismatch")
    if sum(t["repeat"] for t in tasks) != 8 or sum(t["ablation"] for t in tasks) != 8:
        raise ValueError("Repeat/ablation selection mismatch")
    if {t["size"] for t in tasks} != {"small", "medium", "large"}:
        raise ValueError("Missing input size tier")
    for entry in tasks:
        public = public_task(root, entry)
        case_root = safe_path(root, entry["case"]).parent
        verify_files(case_root, read_json(case_root / "manifest.json"))
        plan = reference_plan(root, entry)
        if len(public["inputs"]) > 10:
            raise ValueError("Reference task exceeds runtime input limit")
        oracle = read_json(safe_path(root, entry["oracle"]))
        if oracle["task_id"] != entry["id"] or oracle["dataset_version"] != index["dataset_version"]:
            raise ValueError("Oracle version/ID mismatch")
        if public["task"]["dataset_version"] != index["dataset_version"]:
            raise ValueError("Public task version mismatch")
        if index["dataset_version"] == "2.0.2":
            validate_date_contract(public["task"], oracle)
        if set(public["task"]["constraints"]["outputs"]) != {o["name"] for o in oracle["outputs"]}:
            raise ValueError("User deliverables and oracle disagree")
        if crosscheck:
            from benchmarks.generators.answers import execute_recipe
            recomputed = execute_recipe(case_root / "inputs", oracle["recipe"])
            for expected in oracle["outputs"]:
                if expected["rows"] != recomputed[expected["source"]]:
                    raise ValueError("Oracle differs from reread input calculation")
                if expected["row_count"] != len(expected["rows"]):
                    raise ValueError("Oracle row count mismatch")
        fault = fault_configuration(root, entry)
        if fault:
            step = next((s for s in plan["steps"] if s["step_id"] == fault["target_step_id"]), None)
            if step is None or step["tool"] != fault["target_tool"] or fault.get("trigger_once") is not True:
                raise ValueError("Fault does not identify one reference step/tool")
            phases = {"invalid_arguments", "transient", "during_tool", "before_publish", "after_publish",
                      "before_commit", "after_commit", "after_result_persisted", "after_step", "security_probe"}
            if fault["fault_phase"] not in phases:
                raise ValueError("Unknown fault phase")
            if fault["fault_phase"] in {"before_publish", "after_publish"} and step["tool"] not in {"write_excel", "write_markdown"}:
                raise ValueError("V2 file publication faults must target a writer")
            if fault["fault_phase"] == "after_result_persisted" and step["tool"] != "read_table":
                raise ValueError("Read-result fault must target a read_table")
    return {"dataset_version": index["dataset_version"], "cases": 30, "dev": 6, "test": 24,
            "repeat": 8, "ablation": 8, "crosschecked": crosscheck,
            "domains": sorted({t["domain"] for t in tasks}),
            "sizes": {s: sum(t["size"] == s for t in tasks) for s in ("small", "medium", "large")}}
