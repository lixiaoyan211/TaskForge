import math
from io import StringIO
from collections import defaultdict

import pandas as pd

from .datasets import load_dataset, read_table
from .models import EvaluationResult
from .ordering import (column_key, ordered_rows, original_columns, preserves_original_columns,
                       requested_columns, requested_order, sort_directions)
from .storage import safe_path
from .tools import input_path, inspect_artifact


def evaluation(checks, unverified=None):
    return EvaluationResult(passed=all(checks.values()), checks=checks,
                            failed=[k for k, v in checks.items() if not v],
                            unverified=unverified or [])


def equal_frames(actual, expected, tolerance=1e-7):
    if list(actual.columns) != list(expected.columns) or len(actual) != len(expected):
        return False
    def normalize(value):
        if pd.isna(value):
            return None
        return value
    # Compare row multisets without relying on Pandas aggregation or row ordering.
    remaining = [list(map(normalize, row)) for row in expected.itertuples(index=False, name=None)]
    for row in actual.itertuples(index=False, name=None):
        row = list(map(normalize, row))
        found = None
        for index, candidate in enumerate(remaining):
            matches = True
            for left, right in zip(row, candidate):
                if isinstance(left, (int, float)) and isinstance(right, (int, float)):
                    matches &= math.isclose(left, right, rel_tol=tolerance, abs_tol=tolerance)
                else:
                    matches &= left == right
            if matches:
                found = index
                break
        if found is None:
            return False
        remaining.pop(found)
    return not remaining


def markdown_table_frame(text, expected):
    lines = [line for line in text.splitlines() if line.startswith("| ")]
    cells = [[part.strip() for part in line.strip("|").split("|")] for line in lines]
    if len(cells) != len(expected) + 2 or cells[0] != list(expected.columns):
        raise ValueError("Markdown table structure does not match expected data")
    parsed = pd.DataFrame(cells[2:], columns=expected.columns)
    for column in expected.columns:
        if pd.api.types.is_numeric_dtype(expected[column]):
            parsed[column] = pd.to_numeric(parsed[column].replace({"None": None, "nan": None}))
    return parsed


def markdown_table_matches(text, expected):
    try:
        return equal_frames(markdown_table_frame(text, expected), expected)
    except (ValueError, TypeError):
        return False


class StepEvaluator:
    def __init__(self, store):
        self.store = store

    def evaluate(self, task_id, step, result):
        checks = {"tool_success": result.success}
        if not result.success:
            return evaluation(checks)
        try:
            if "dataset_id" in result.data:
                frame = load_dataset(self.store, task_id, result.data["dataset_id"])
                checks["required_columns"] = set(step.contract.columns).issubset(frame.columns)
                checks["minimum_rows"] = len(frame) >= step.contract.min_rows
                ref = self.store.get("dataset", result.data["dataset_id"])
                checks["column_types"] = all(ref["schema"].get(k) == v
                                            for k, v in step.contract.dtypes.items())
            if "artifact_id" in result.data:
                inspect_artifact(self.store, task_id, result.data["artifact_id"])
                checks["artifact_integrity"] = True
        except (ValueError, OSError, KeyError, PermissionError):
            checks["result_integrity"] = False
        return evaluation(checks)


class FinalEvaluator:
    """Recompute from input lineage; never call aggregate_data to derive expected values."""

    def __init__(self, store):
        self.store = store

    def source_frame(self, task, step_id, visiting=None):
        visiting = set() if visiting is None else visiting
        if step_id in visiting:
            raise ValueError("Cyclic lineage")
        visiting = visiting | {step_id}
        record = task["steps"][step_id]
        tool, args = record["tool"], record["resolved"]

        def parent(identifier):
            ref = self.store.get("dataset", identifier)
            execution = self.store.get("execution", ref["execution_id"])
            return self.source_frame(task, execution["step_id"], visiting)

        if tool == "read_table":
            return read_table(input_path(self.store, task["id"], args["path"]),
                              args.get("sheet_name", 0))
        if tool == "extract_markdown_table":
            text = input_path(self.store, task["id"], args["path"]).read_text("utf-8")
            if args.get("section"):
                text = text.split("## " + args["section"], 1)[1].split("\n## ", 1)[0]
            lines = [line.strip().strip("|") for line in text.splitlines() if line.startswith("| ")]
            table = "\n".join([lines[0], *lines[2:]])
            frame = pd.read_csv(StringIO(table), sep="|", skipinitialspace=True)
            frame.columns = frame.columns.str.strip()
            for column in frame.select_dtypes(include="object"):
                frame[column] = frame[column].str.strip()
            return frame
        if tool == "merge_datasets":
            return pd.concat([parent(d) for d in args["dataset_ids"]], ignore_index=True)
        if tool == "clean_data":
            frame = parent(args["dataset_id"]).copy()
            # Cleaning semantics are deterministic; aggregation below is an independent reducer.
            if args.get("drop_nulls"):
                frame = frame.dropna(subset=args["drop_nulls"])
            frame = frame.fillna(args.get("fill_nulls", {}))
            for column, dtype in args.get("cast", {}).items():
                frame[column] = (pd.to_datetime(frame[column], errors="raise")
                                 if dtype == "datetime64[ns]" else frame[column].astype(dtype))
            return frame.drop_duplicates(subset=args.get("duplicate_subset")) if args.get("drop_duplicates") else frame
        if tool == "transform_data":
            frame = parent(args["dataset_id"]).rename(columns=args.get("rename", {}))
            for predicate in args.get("filters", []):
                column, op, value = predicate["column"], predicate["op"], predicate.get("value")
                series = frame[column]
                if pd.api.types.is_datetime64_any_dtype(series) and op not in {"in", "not_null"}:
                    value = pd.Timestamp(value)
                if op == "in":
                    mask = series.isin(value)
                elif op == "not_null":
                    mask = series.notna()
                else:
                    mask = getattr(series, op)(value)
                frame = frame[mask.fillna(False)]
            if args.get("columns"):
                frame = frame[args["columns"]]
            if args.get("sort_by"):
                frame = frame.sort_values(args["sort_by"], ascending=args.get("ascending", True),
                                          na_position=args.get("na_position", "last"), kind="stable")
            return frame.round(args.get("round_decimals", {})).reset_index(drop=True)
        if tool == "join_data":
            return parent(args["left_id"]).merge(parent(args["right_id"]), on=args["on"],
                how=args.get("how", "inner"), validate=args.get("validate", "many_to_one"),
                suffixes=("", "_right"))
        if tool == "aggregate_data":
            frame = parent(args["dataset_id"])
            groups = defaultdict(list)
            for row in frame.to_dict("records"):
                key = tuple(None if pd.isna(row[c]) else row[c] for c in args["group_by"])
                groups[key].append(row)
            output = []
            for key, rows in groups.items():
                record = dict(zip(args["group_by"], key))
                for metric in args["metrics"]:
                    values = [r[metric["column"]] for r in rows
                              if not pd.isna(r[metric["column"]])]
                    operation = metric["operation"]
                    if operation == "sum":
                        value = sum(values)
                    elif operation == "count":
                        value = len(values)
                    elif not values:
                        value = None
                    elif operation == "mean":
                        value = sum(values) / len(values)
                    elif operation == "min":
                        value = min(values)
                    else:
                        value = max(values)
                    record[metric["output"]] = value
                output.append(record)
            return pd.DataFrame(output, columns=args["group_by"] +
                                [m["output"] for m in args["metrics"]])
        if tool in {"write_excel", "write_markdown"}:
            return parent(args["dataset_id"])
        raise ValueError(f"Unsupported numerical lineage: {tool}")

    def evaluate(self, task, plan):
        checks = {"necessary_steps": all(task["steps"].get(s.step_id, {}).get("status") == "completed"
                                         for s in plan.steps)}
        artifacts = []
        report_texts = []
        output_columns, output_sheets, output_frames = {}, {}, {}
        # Retain superseded outputs for audit, but verify only current delivery lineage.
        writers = {}
        for step in plan.steps:
            record = task["steps"].get(step.step_id, {})
            if step.tool in {"write_excel", "write_markdown"} and record.get("result", {}).get("data", {}).get("artifact_id"):
                identifier = record["result"]["data"]["artifact_id"]
                artifact = self.store.get("artifact", identifier)
                writers[artifact["display_name"]] = step.step_id
        active = set(writers.values())

        def include_parents(step_id):
            record = task["steps"].get(step_id, {})
            args = record.get("resolved", {})
            identifiers = args.get("dataset_ids", []) + ([args["dataset_id"]] if args.get("dataset_id") else [])
            identifiers += [args[k] for k in ("left_id", "right_id") if k in args]
            for identifier in identifiers:
                ref = self.store.get("dataset", identifier)
                parent = self.store.get("execution", ref["execution_id"])["step_id"]
                if parent not in active:
                    active.add(parent)
                    include_parents(parent)
        for writer in writers.values():
            include_parents(writer)
        if not writers:
            active = {s.step_id for s in plan.steps}
        for step in plan.steps:
            if step.step_id not in active:
                continue
            record = task["steps"].get(step.step_id, {})
            data = record.get("result", {}).get("data", {})
            try:
                if step.tool == "aggregate_data" and data.get("dataset_id"):
                    checks[f"statistics:{step.step_id}"] = equal_frames(
                        load_dataset(self.store, task["id"], data["dataset_id"]),
                        self.source_frame(task, step.step_id))
                if step.tool in {"write_excel", "write_markdown"} and data.get("artifact_id"):
                    artifact = inspect_artifact(self.store, task["id"], data["artifact_id"])
                    artifacts.append(artifact)
                    path = safe_path(self.store.task_dir(task["id"]), artifact.storage_path)
                    expected = self.source_frame(task, step.step_id)
                    if step.tool == "write_excel":
                        with pd.ExcelFile(path) as book:
                            output_sheets[artifact.display_name] = book.sheet_names
                            actual = pd.read_excel(book, sheet_name=record["resolved"].get("sheet_name", 0))
                        output_columns[artifact.display_name] = list(actual.columns)
                        checks[f"output_values:{step.step_id}"] = equal_frames(
                            actual, expected)
                        output_frames[artifact.display_name] = actual
                    else:
                        text = path.read_text("utf-8")
                        report_texts.append(text)
                        header = next((line for line in text.splitlines() if line.startswith("| ")), "")
                        output_columns[artifact.display_name] = [part.strip() for part in header.strip("|").split("|")]
                        # Data table rows must match the independently reconstructed source.
                        checks[f"report_values:{step.step_id}"] = markdown_table_matches(text, expected)
                        output_frames[artifact.display_name] = markdown_table_frame(text, expected)
            except (ValueError, KeyError, OSError, PermissionError, TypeError):
                checks[f"integrity:{step.step_id}"] = False
        names = [a.display_name for a in artifacts]
        for name in plan.verification.required_outputs:
            checks[f"required_output:{name}"] = name in names
        for term in plan.verification.report_contains:
            checks[f"report_constraint:{term}"] = any(term in t for t in report_texts)
        for name, columns in plan.verification.expected_columns.items():
            checks[f"columns:{name}"] = output_columns.get(name) == columns
        for name, sheet in plan.verification.expected_sheets.items():
            checks[f"worksheet:{name}"] = output_sheets.get(name) == [sheet]
        checked_orders = set()
        for name, spec in plan.verification.expected_order.items():
            frame = output_frames.get(name)
            checks[f"sort_order:{name}"] = frame is not None and ordered_rows(
                frame, spec.columns, spec.ascending, spec.na_position)
            checked_orders.add(tuple(zip(map(column_key, spec.columns), sort_directions(spec.columns, spec.ascending))))
        # Independently consult the original user goal. A missing or wrong planner
        # contract must not turn an explicit descending request into "unverified" success.
        try:
            requested = requested_order(task["goal"])
        except ValueError:
            checks["requested_sort_contract"] = False
            requested = []
        if requested:
            checks["requested_sort_outputs"] = bool(output_frames)
            checked_orders.add(tuple(requested))
            for name in set(plan.verification.required_outputs) | set(output_frames):
                frame = output_frames.get(name)
                columns = requested_columns(frame, requested) if frame is not None else None
                contract = plan.verification.expected_order.get(name)
                checks[f"requested_sort:{name}"] = columns is not None and ordered_rows(
                    frame, columns, [up for _, up in requested], contract.na_position if contract else "last")
        if preserves_original_columns(task["goal"]):
            original = original_columns(task["manifest"])
            checks["original_columns_contract"] = original is not None
            for name in set(plan.verification.required_outputs) | set(output_frames):
                frame = output_frames.get(name)
                checks[f"original_columns:{name}"] = original is not None and frame is not None and (
                    len(frame.columns) == len(original) and set(frame.columns) == set(original))
        unverified = []
        for requirement in plan.verification.semantic_requirements:
            try:
                parsed = requested_order(requirement)
            except ValueError:
                parsed = []
            if not parsed or tuple(parsed) not in checked_orders:
                unverified.append(requirement)
        return evaluation(checks, unverified)
