"""Create a separate, deterministic contract revision without modifying V2.0.1."""
import argparse
import json
import shutil
import tempfile
from pathlib import Path

from agentloop.benchmark_dataset import read_json, validate_dataset
from agentloop.benchmark_dates import calendar_date
from agentloop.storage import digest
from benchmarks.generators.suite import save


VERSION = "2.0.2"
DIAGNOSED = ["ordinary_06", "context_03", "context_07"]


def manifest(root, version_field):
    save(root / "manifest.json", {version_field: VERSION, "files": {
        p.relative_to(root).as_posix(): digest(p) for p in sorted(root.rglob("*"))
        if p.is_file() and p != root / "manifest.json"}})


def release(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    index = read_json(source / "tasks.json")
    if index["dataset_version"] != "2.0.1":
        raise ValueError("Release must derive from the original V2.0.1 dataset")
    validate_dataset(source / "tasks.json")
    if output == source or source in output.parents or output in source.parents:
        raise ValueError("The new release must be outside the historical dataset")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".v202-", dir=output.parent) as temporary:
        staged = Path(temporary) / "dataset"
        shutil.copytree(source, staged)
        revised = []
        for entry in index["tasks"]:
            folder = staged / entry["case"]
            task = read_json(folder)
            oracle = read_json(staged / entry["oracle"])
            task["dataset_version"] = oracle["dataset_version"] = VERSION
            contracts = {}
            for expected in oracle["outputs"]:
                # These source fields are calendar dates, rather than inferred date-like IDs.
                dates = [c for c in expected["columns"] if c == "date"]
                for column in dates:
                    for row in expected["rows"]:
                        calendar_date(row[column])
                    expected["types"][column] = "date"
                expected["date_columns"] = dates
                expected["date_storage_types"] = {}  # No existing task requires textual storage.
                if dates:
                    contracts[expected["name"]] = {c: {"semantic_type": "calendar_date"} for c in dates}
            if contracts:
                task["constraints"]["date_columns"] = contracts
                revised.append(entry["id"])
            save(folder, task)
            save(staged / entry["oracle"], oracle)
            manifest(folder.parent, "version")
        index["dataset_version"] = VERSION
        index["description"] = "Post-hoc date contract revision on previously executed synthetic tasks; not unseen evidence"
        save(staged / "tasks.json", index)
        save(staged / "release.json", {
            "dataset_version": VERSION, "parent_version": "2.0.1",
            "parent_manifest_sha256": digest(source / "manifest.json"),
            "parent_catalog_sha256": digest(source / "tasks.json"),
            "date_contract_tasks": revised, "previously_diagnosed_cases": DIAGNOSED,
            "previously_executed_test_cases": [e["id"] for e in index["tasks"] if e["split"] == "test"],
            "evaluation_status": "post_hoc_revision_not_unseen_test",
            "changes": "Calendar date value comparison is separate from explicitly requested date storage types.",
            "inputs_recipes_reference_plans_and_expected_rows_changed": False})
        manifest(staged, "dataset_version")
        validate_dataset(staged / "tasks.json")
        if output.exists():
            validate_dataset(output / "tasks.json")
            if read_json(output / "manifest.json") != read_json(staged / "manifest.json"):
                raise ValueError("Existing release differs; refusing to overwrite")
        else:
            shutil.move(str(staged), str(output))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default="benchmarks/v2")
    parser.add_argument("--output", default="benchmarks/v2_0_2")
    args = parser.parse_args()
    print(json.dumps({"release": str(release(args.source, args.output))}))
