import json
import time
from pathlib import Path
from typing import Any, Literal

import pandas as pd
from pydantic import Field, StrictBool, model_validator

from .datasets import load_dataset, read_table, stage_dataset
from .models import Artifact, Model, ToolResult
from .ordering import sort_directions
from .storage import digest, safe_path


class ListArgs(Model):
    directory: Literal["inputs"] = "inputs"


class ReadArgs(Model):
    path: str
    sheet_name: str | int = 0


class TextArgs(Model):
    path: str
    offset: int = Field(default=0, ge=0)
    max_chars: int = Field(default=12000, ge=1, le=12000)


class MergeArgs(Model):
    dataset_ids: list[str] = Field(min_length=1, max_length=10)


class CleanArgs(Model):
    dataset_id: str
    drop_duplicates: bool = False
    duplicate_subset: list[str] | None = None
    drop_nulls: list[str] = Field(default_factory=list)
    fill_nulls: dict[str, str | int | float] = Field(default_factory=dict)
    cast: dict[str, Literal["Int64", "Float64", "string", "datetime64[ns]"]] = Field(
        default_factory=dict)


class Metric(Model):
    column: str
    operation: Literal["sum", "mean", "count", "min", "max"]
    output: str


class AggregateArgs(Model):
    dataset_id: str
    group_by: list[str] = Field(min_length=1)
    metrics: list[Metric] = Field(min_length=1)


class ExcelArgs(Model):
    dataset_id: str
    name: str = "summary.xlsx"
    sheet_name: str = "Sheet1"


class MarkdownArgs(Model):
    dataset_id: str
    name: str = "report.md"
    title: str = "Analysis report"
    notes: str = ""
    sections: list[str] = Field(default_factory=list)
    decimal_places: dict[str, int] = Field(default_factory=dict)


class Predicate(Model):
    column: str
    op: Literal["eq", "ne", "gt", "ge", "lt", "le", "in", "not_null"]
    value: Any = None


class TransformArgs(Model):
    dataset_id: str
    rename: dict[str, str] = Field(default_factory=dict)
    columns: list[str] = Field(default_factory=list)
    filters: list[Predicate] = Field(default_factory=list)
    sort_by: list[str] = Field(default_factory=list)
    ascending: StrictBool | list[StrictBool] = Field(default=True, description=(
        "Sort direction: false for descending, true for ascending, or one boolean per sort_by column."))
    na_position: Literal["first", "last"] = "last"
    round_decimals: dict[str, int] = Field(default_factory=dict)

    @model_validator(mode="after")
    def valid_sort(self):
        sort_directions(self.sort_by, self.ascending)
        return self


class JoinArgs(Model):
    left_id: str
    right_id: str
    on: list[str] = Field(min_length=1)
    how: Literal["inner", "left"] = "inner"
    cardinality: Literal["one_to_one", "many_to_one"] = Field(default="many_to_one", alias="validate")


class ExtractArgs(Model):
    path: str
    section: str | None = None


def markdown_frame(text, section=None):
    if section:
        marker = "## " + section
        if marker not in text.splitlines():
            raise ValueError("Markdown section not found")
        text = text.split(marker, 1)[1].split("\n## ", 1)[0]
    lines = [line for line in text.splitlines() if line.startswith("| ")]
    cells = [[part.strip() for part in line.strip("|").split("|")] for line in lines]
    if len(cells) < 2 or any(set(c.replace(":", "")) - {"-", " "} for c in cells[1]):
        raise ValueError("Expected a Markdown table header and separator")
    frame = pd.DataFrame(cells[2:], columns=cells[0])
    for column in frame:
        try:
            frame[column] = pd.to_numeric(frame[column], errors="raise")
        except ValueError:
            pass
    return frame


class InspectArgs(Model):
    artifact_id: str


SCHEMAS = {
    "list_files": ListArgs, "read_table": ReadArgs, "read_markdown": TextArgs,
    "merge_datasets": MergeArgs, "clean_data": CleanArgs, "aggregate_data": AggregateArgs,
    "write_excel": ExcelArgs, "write_markdown": MarkdownArgs, "inspect_artifact": InspectArgs,
    "transform_data": TransformArgs, "join_data": JoinArgs,
    "extract_markdown_table": ExtractArgs,
}


def tool_definitions():
    return {name: schema.model_json_schema() for name, schema in SCHEMAS.items()}


def input_path(store, task_id, relative):
    root = store.task_dir(task_id)
    path = safe_path(root, relative)
    manifest = store.get("task", task_id)["manifest"]
    item = next((m for m in manifest if m["path"] == relative), None)
    if item is None or path.parent != (root / "inputs").resolve():
        raise PermissionError("Only manifested input files can be read")
    if digest(path) != item["checksum"]:
        raise ValueError("Input manifest mismatch; create a new task")
    return path


def inspect_artifact(store, task_id, identifier):
    artifact = Artifact.model_validate(store.get("artifact", identifier))
    if artifact.task_id != task_id:
        raise PermissionError("Artifact belongs to another task")
    path = safe_path(store.task_dir(task_id), artifact.storage_path)
    if digest(path) != artifact.checksum:
        raise ValueError("Artifact checksum mismatch")
    if path.suffix == ".xlsx":
        pd.read_excel(path)
    elif path.suffix == ".md":
        if not path.read_text(encoding="utf-8").strip():
            raise ValueError("Empty Markdown artifact")
    else:
        raise ValueError("Unsupported artifact format")
    return artifact


def execute_local(store, task_id, execution_id, tool, arguments, max_rows):
    started = time.monotonic()
    args = SCHEMAS[tool].model_validate(arguments)
    root = store.task_dir(task_id)
    result = {}
    receipt = {"datasets": [], "artifacts": [], "files": []}
    frame = None
    parents = []
    if tool == "list_files":
        result = {"files": store.get("task", task_id)["manifest"]}
    elif tool == "read_markdown":
        path = input_path(store, task_id, args.path)
        if path.suffix.lower() != ".md":
            raise ValueError("Expected Markdown input")
        # Bounded observations: full input remains available on disk.
        text = path.read_text(encoding="utf-8")
        end = args.offset + args.max_chars
        result = {"text": text[args.offset:end], "source_path": args.path,
                  "offset": args.offset, "next_offset": min(end, len(text)), "eof": end >= len(text)}
    elif tool == "extract_markdown_table":
        path = input_path(store, task_id, args.path)
        if path.suffix.lower() != ".md":
            raise ValueError("Expected Markdown input")
        frame = markdown_frame(path.read_text(encoding="utf-8"), args.section)
    elif tool == "read_table":
        frame = read_table(input_path(store, task_id, args.path), args.sheet_name)
    elif tool == "merge_datasets":
        parents = args.dataset_ids
        frames = [load_dataset(store, task_id, identifier) for identifier in parents]
        if any(list(f.columns) != list(frames[0].columns) for f in frames):
            raise ValueError("Merge requires matching ordered columns; normalize inputs first")
        frame = pd.concat(frames, ignore_index=True)
    elif tool == "clean_data":
        parents = [args.dataset_id]
        frame = load_dataset(store, task_id, args.dataset_id).copy()
        if args.drop_nulls:
            frame = frame.dropna(subset=args.drop_nulls)
        if args.fill_nulls:
            if not set(args.fill_nulls).issubset(frame.columns):
                raise ValueError("Unknown fill column")
            frame = frame.fillna(args.fill_nulls)
        for column, dtype in args.cast.items():
            if dtype == "datetime64[ns]":
                frame[column] = pd.to_datetime(frame[column], errors="raise")
            else:
                frame[column] = frame[column].astype(dtype)
        if args.drop_duplicates:
            frame = frame.drop_duplicates(subset=args.duplicate_subset)
    elif tool == "transform_data":
        parents = [args.dataset_id]
        frame = load_dataset(store, task_id, args.dataset_id).copy()
        if not set(args.rename).issubset(frame.columns):
            raise ValueError("Unknown rename column")
        frame = frame.rename(columns=args.rename)
        if not frame.columns.is_unique:
            raise ValueError("Rename would create duplicate columns")
        for predicate in args.filters:
            values = frame[predicate.column]
            value = predicate.value
            if pd.api.types.is_datetime64_any_dtype(values) and predicate.op not in {"in", "not_null"}:
                value = pd.Timestamp(value)
            if predicate.op == "in":
                mask = values.isin(value)
            elif predicate.op == "not_null":
                mask = values.notna()
            else:
                mask = getattr(values, predicate.op)(value)
            frame = frame.loc[mask.fillna(False)]
        if args.columns:
            frame = frame[args.columns]
        if args.sort_by:
            frame = frame.sort_values(args.sort_by, ascending=args.ascending,
                                      na_position=args.na_position, kind="stable")
        for column, decimals in args.round_decimals.items():
            if not 0 <= decimals <= 10:
                raise ValueError("Rounding precision must be between 0 and 10")
            frame[column] = frame[column].round(decimals)
        frame = frame.reset_index(drop=True)
    elif tool == "join_data":
        parents = [args.left_id, args.right_id]
        frame = load_dataset(store, task_id, args.left_id).merge(
            load_dataset(store, task_id, args.right_id), on=args.on, how=args.how,
            validate=args.cardinality, suffixes=("", "_right"))
    elif tool == "aggregate_data":
        parents = [args.dataset_id]
        source = load_dataset(store, task_id, args.dataset_id)
        outputs = [m.output for m in args.metrics]
        if len(set(outputs)) != len(outputs) or set(outputs) & set(args.group_by):
            raise ValueError("Metric output names must be unique and distinct from group keys")
        for metric in args.metrics:
            if metric.operation in {"sum", "mean"} and not pd.api.types.is_numeric_dtype(
                source[metric.column]):
                raise ValueError("sum/mean require numeric columns; use explicit clean_data casts")
        frame = source.groupby(args.group_by, dropna=False, sort=True).agg(
            **{m.output: pd.NamedAgg(column=m.column, aggfunc=m.operation) for m in args.metrics}
        ).reset_index()
    elif tool in {"write_excel", "write_markdown"}:
        frame_source = load_dataset(store, task_id, args.dataset_id)
        suffix = ".xlsx" if tool == "write_excel" else ".md"
        if Path(args.name).name != args.name or not args.name.endswith(suffix):
            raise PermissionError("Output name must be a basename with the expected extension")
        artifact_id = execution_id + "a"
        temporary = safe_path(root, f"temp/{execution_id}/{artifact_id}{suffix}")
        temporary.parent.mkdir(parents=True, exist_ok=True)
        if tool == "write_excel":
            frame_source.to_excel(temporary, index=False, sheet_name=args.sheet_name)
            pd.read_excel(temporary)
        else:
            # Render verified data deterministically. Model notes are untrusted commentary.
            header = "| " + " | ".join(map(str, frame_source.columns)) + " |"
            divider = "| " + " | ".join(["---"] * len(frame_source.columns)) + " |"
            def cell(column, value):
                if column in args.decimal_places and isinstance(value, (int, float)):
                    return f"{value:.{args.decimal_places[column]}f}"
                return str(value)
            rows = ["| " + " | ".join(cell(c, x) for c, x in zip(frame_source.columns, row)) + " |"
                    for row in frame_source.itertuples(index=False, name=None)]
            table = "\n".join([header, divider, *rows])
            sections = []
            table_added = False
            for index, section in enumerate(args.sections):
                if section.lower() in {"results", "结果"}:
                    content = table
                    table_added = True
                elif index == 0 and args.notes:
                    content = args.notes
                elif any("\u4e00" <= c <= "\u9fff" for c in section):
                    content = f"数据行数：{len(frame_source)}；列数：{len(frame_source.columns)}。"
                else:
                    content = f"Rows: {len(frame_source)}; columns: {len(frame_source.columns)}."
                sections.append("## " + section + "\n\n" + content)
            if not table_added:
                sections.append(table)
            if not args.sections and args.notes:
                sections.insert(0, args.notes)
            temporary.write_text(
                f"# {args.title}\n\n" + "\n\n".join(sections) + "\n",
                encoding="utf-8")
        target = f"artifacts/{artifact_id}{suffix}"
        artifact = Artifact(artifact_id=artifact_id, task_id=task_id, storage_path=target,
                            display_name=args.name, checksum=digest(temporary),
                            execution_id=execution_id)
        receipt["artifacts"].append(artifact.model_dump())
        receipt["files"].append({"source": str(temporary.relative_to(root)), "target": target,
                                 "checksum": artifact.checksum})
        result = {"artifact_id": artifact_id, "dataset_id": args.dataset_id}
    elif tool == "inspect_artifact":
        artifact = inspect_artifact(store, task_id, args.artifact_id)
        result = {"artifact_id": artifact.artifact_id, "parseable": True}
    if frame is not None:
        ref, files = stage_dataset(store, task_id, execution_id, frame, parents, max_rows)
        receipt["datasets"].append(ref)
        receipt["files"].extend(files)
        result = {"dataset_id": ref["dataset_id"], "rows": ref["row_count"],
                  "schema": ref["schema"],
                  "sample": json.loads(frame.head(3).to_json(orient="records", date_format="iso"))}
    receipt["result"] = ToolResult(success=True, data=result,
                                   elapsed=time.monotonic() - started).model_dump()
    return receipt
