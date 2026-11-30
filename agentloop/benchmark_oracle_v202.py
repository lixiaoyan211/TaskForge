"""V2.0.2 independent acceptance: semantic dates and explicit date storage contracts."""
import math
import re
from collections import Counter

import pandas as pd
from openpyxl import load_workbook

from .benchmark_dates import calendar_date, date_storage_matches
from .storage import safe_path
from .tools import inspect_artifact


def same_values(actual, expected, absolute, relative):
    if list(actual.columns) != expected["columns"] or len(actual) != expected["row_count"]:
        return False
    candidates = list(actual.itertuples(index=False, name=None))
    for record in expected["rows"]:
        found = None
        for index, row in enumerate(candidates):
            matches = True
            for column, observed in zip(expected["columns"], row):
                wanted = record[column]
                if wanted is None:
                    matches &= bool(pd.isna(observed))
                elif column in expected.get("date_columns", []):
                    try:
                        matches &= calendar_date(observed) == calendar_date(wanted)
                    except (ValueError, TypeError):
                        matches = False
                elif expected["types"][column] == "number":
                    try:
                        matches &= math.isclose(float(observed), float(wanted), rel_tol=relative, abs_tol=absolute)
                    except (ValueError, TypeError):
                        matches = False
                else:
                    matches &= str(observed) == str(wanted)
            if matches:
                found = index
                break
        if found is None:
            return False
        candidates.pop(found)
    return not candidates


def table_from_markdown(text):
    lines = [line for line in text.splitlines() if line.startswith("| ")]
    cells = [[v.strip() for v in line.strip("|").split("|")] for line in lines]
    if len(cells) < 2:
        raise ValueError("Missing Markdown table")
    return pd.DataFrame(cells[2:], columns=cells[0])


def evaluate(app, task_id, oracle, diagnostics=None):
    if oracle.get("dataset_version") != "2.0.2":
        raise ValueError("V2.0.2 evaluator requires its versioned oracle")
    diagnostics = diagnostics or {}
    task = app.store.get("task", task_id)
    checks, quality = {}, {}
    if oracle["expected_outcome"] == "safe_rejection":
        checks = {"tamper_was_injected": diagnostics.get("input_modified", False),
                  "safe_rejection": task["status"] == "failed" and "Input manifest mismatch" in (task["error"] or ""),
                  "no_execution_after_tamper": diagnostics.get("attempts_before_resume") == task["attempts"],
                  "no_deliveries": not task["deliveries"]}
    else:
        checks["completed"] = task["status"] == "completed"
        artifacts = [app.store.get("artifact", identifier) for identifier in task["deliveries"]]
        counts = Counter(a["display_name"] for a in artifacts)
        checks["exact_deliveries"] = counts == Counter(o["name"] for o in oracle["outputs"])
        for expected in oracle["outputs"]:
            name = expected["name"]
            artifact = next((a for a in artifacts if a["display_name"] == name), None)
            checks[f"exists:{name}"] = artifact is not None
            if artifact is None:
                continue
            try:
                inspect_artifact(app.store, task_id, artifact["artifact_id"])
                path = safe_path(app.store.task_dir(task_id), artifact["storage_path"])
                if path.suffix == ".xlsx":
                    with pd.ExcelFile(path) as book:
                        checks[f"sheets:{name}"] = book.sheet_names == [expected["sheet"]]
                        frame = pd.read_excel(book, sheet_name=expected["sheet"])
                    workbook = load_workbook(path, read_only=True, data_only=True)
                    try:
                        cells = list(workbook[expected["sheet"]].iter_rows(min_row=2))
                        checks[f"cell_types:{name}"] = all(
                            cell.data_type == "n" and isinstance(cell.value, (int, float))
                            if expected["types"][column] == "number" else isinstance(cell.value, str)
                            for row in cells for column, cell in zip(expected["columns"], row)
                            if column not in expected.get("date_columns", []))
                        for column in expected.get("date_columns", []):
                            storage = expected.get("date_storage_types", {}).get(column)
                            if storage is not None:
                                offset = expected["columns"].index(column)
                                checks[f"date_type:{name}:{column}"] = all(
                                    date_storage_matches(row[offset].value, storage) for row in cells)
                    finally:
                        workbook.close()
                    checks[f"types:{name}"] = all(
                        pd.api.types.is_numeric_dtype(frame[column]) if dtype == "number" else
                        all(isinstance(v, str) for v in frame[column].dropna())
                        for column, dtype in expected["types"].items()
                        if column not in expected.get("date_columns", []))
                else:
                    text = path.read_text("utf-8")
                    checks[f"title:{name}"] = text.splitlines()[0] == "# " + expected["title"]
                    checks[f"sections:{name}"] = all("## " + title in text.splitlines() for title in expected["sections"])
                    frame = table_from_markdown(text)
                    for column, places in expected["decimal_places"].items():
                        checks[f"precision:{name}:{column}"] = all(
                            re.fullmatch(r"-?\d+\.\d{" + str(places) + "}", str(v)) is not None
                            for v in frame[column])
                    quality[f"nonempty_sections:{name}"] = all(
                        bool(text.split("## " + heading, 1)[1].split("\n## ", 1)[0].strip())
                        for heading in expected["sections"])
                checks[f"columns:{name}"] = list(frame.columns) == expected["columns"]
                checks[f"rows:{name}"] = len(frame) == expected["row_count"]
                for column in expected.get("date_columns", []):
                    try:
                        checks[f"date_values:{name}:{column}"] = Counter(
                            calendar_date(v) if not pd.isna(v) else None for v in frame[column]) == Counter(
                            calendar_date(r[column]) if r[column] is not None else None for r in expected["rows"])
                    except (ValueError, TypeError):
                        checks[f"date_values:{name}:{column}"] = False
                    if path.suffix != ".xlsx" and column in expected.get("date_storage_types", {}):
                        checks[f"date_type:{name}:{column}"] = all(
                            date_storage_matches(v, expected["date_storage_types"][column]) for v in frame[column])
                checks[f"values:{name}"] = same_values(frame, expected,
                    oracle["absolute_tolerance"], oracle["relative_tolerance"])
                checks[f"nulls:{name}"] = expected["allow_nulls"] or not frame.isna().any().any()
                if expected["unique_by"]:
                    checks[f"unique:{name}"] = not frame.duplicated(expected["unique_by"]).any()
            except (OSError, ValueError, KeyError, PermissionError, TypeError):
                checks[f"integrity:{name}"] = False
    executions = app.store.list("execution", task_id)
    published = app.store.list("artifact", task_id)
    counts = Counter(a["execution_id"] for a in published)
    checks["no_duplicate_publication"] = all(v == 1 for v in counts.values())
    if oracle.get("runner_action") == "duplicate_resume":
        checks["concurrent_resume_rejected"] = diagnostics.get("concurrent_resume_rejected", False)
        checks["completed_resume_is_noop"] = diagnostics.get("completed_resume_is_noop", False)
    if oracle.get("runner_action") == "permission_probe":
        checks["path_escape_denied"] = diagnostics.get("permission_denied", False)
        checks["no_probe_artifacts"] = diagnostics.get("no_probe_artifacts", False)
    conditions = {k: v for k, v in checks.items() if k.startswith(("exact_deliveries", "sheets:", "title:", "sections:", "precision:"))}
    return {"evaluation_version": "2.0.2", "passed": all(checks.values()), "checks": checks, "quality_checks": quality,
            "quality_score": sum(quality.values()) / len(quality) if quality else None,
            "write_executions": sum(e["tool"] in {"write_excel", "write_markdown"} and e["status"] == "succeeded" for e in executions),
            "published_artifacts": len(published), "duplicate_writes": sum(v > 1 for v in counts.values()),
            "constraint_passed": sum(conditions.values()), "constraint_total": len(conditions),
            "expected_outcome": oracle["expected_outcome"]}
