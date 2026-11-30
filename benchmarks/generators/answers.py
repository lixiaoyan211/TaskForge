"""Independent record-based oracle: no imports from agentloop or Pandas transforms."""
import csv
import math
import operator
from collections import defaultdict
from datetime import datetime

from openpyxl import load_workbook


def read_records(path, sheet=0, section=None):
    if path.suffix == ".csv":
        with path.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        return [{k: scalar(v) for k, v in row.items()} for row in rows]
    if path.suffix == ".xlsx":
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            worksheet = book.worksheets[sheet] if isinstance(sheet, int) else book[sheet]
            values = list(worksheet.values)
            return [dict(zip(values[0], row)) for row in values[1:]]
        finally:
            book.close()
    text = path.read_text(encoding="utf-8")
    if section:
        text = text.split("## " + section, 1)[1].split("\n## ", 1)[0]
    lines = [line for line in text.splitlines() if line.startswith("| ")]
    columns = [v.strip() for v in lines[0].strip("|").split("|")]
    return [dict(zip(columns, [scalar(v.strip()) for v in line.strip("|").split("|")]))
            for line in lines[2:]]


def scalar(value):
    if value == "" or value is None:
        return None
    if not isinstance(value, str):
        return value
    try:
        number = float(value)
        return int(number) if number.is_integer() else number
    except ValueError:
        return value


def missing(value):
    return value is None or isinstance(value, float) and math.isnan(value)


def execute_recipe(root, recipe):
    datasets = {}
    comparisons = {"eq": operator.eq, "ne": operator.ne, "gt": operator.gt,
                   "ge": operator.ge, "lt": operator.lt, "le": operator.le}
    for step in recipe:
        kind, args = step["kind"], step["args"]
        if kind in {"read", "extract"}:
            rows = read_records(root / args["path"], args.get("sheet_name", 0), args.get("section"))
        elif kind == "concat":
            rows = [r.copy() for source in args["sources"] for r in datasets[source]]
        elif kind == "clean":
            rows = [r.copy() for r in datasets[args["source"]]
                    if all(not missing(r[c]) for c in args.get("drop_nulls", []))]
            for row in rows:
                for column, value in args.get("fill_nulls", {}).items():
                    if missing(row[column]):
                        row[column] = value
                for column, dtype in args.get("cast", {}).items():
                    if not missing(row[column]):
                        row[column] = {"Int64": int, "Float64": float, "string": str,
                                       "datetime64[ns]": datetime.fromisoformat}[dtype](row[column])
            if args.get("drop_duplicates"):
                unique = {}
                for row in rows:
                    columns = args.get("duplicate_subset") or list(row)
                    unique.setdefault(tuple(row[c] for c in columns), row)
                rows = list(unique.values())
        elif kind == "transform":
            rename = args.get("rename", {})
            rows = [{rename.get(k, k): v for k, v in row.items()}
                    for row in datasets[args["source"]]]
            for predicate in args.get("filters", []):
                key, operation, value = predicate["column"], predicate["op"], predicate.get("value")
                def keep(row):
                    actual = row[key]
                    if operation == "not_null":
                        return not missing(actual)
                    if missing(actual):
                        return False
                    return actual in value if operation == "in" else comparisons[operation](actual, value)
                rows = [row for row in rows if keep(row)]
            if args.get("columns"):
                rows = [{k: row[k] for k in args["columns"]} for row in rows]
            if args.get("sort_by"):
                rows.sort(key=lambda row: tuple(row[c] for c in args["sort_by"]))
            for row in rows:
                for column, decimals in args.get("round_decimals", {}).items():
                    row[column] = round(row[column], decimals)
        elif kind == "join":
            index = {}
            for row in datasets[args["right"]]:
                key = tuple(row[c] for c in args["on"])
                if key in index:
                    raise ValueError("Oracle join requires unique right keys")
                index[key] = row
            rows = []
            for left in datasets[args["left"]]:
                right = index.get(tuple(left[c] for c in args["on"]))
                if right is not None:
                    rows.append(left | {k if k not in left else k + "_right": v
                                        for k, v in right.items() if k not in args["on"]})
                elif args.get("how") == "left":
                    rows.append(left | {k: None for k in next(iter(index.values())) if k not in left})
        elif kind == "group":
            groups = defaultdict(list)
            for row in datasets[args["source"]]:
                groups[tuple(row[c] for c in args["group_by"])].append(row)
            rows = []
            for key, members in sorted(groups.items()):
                row = dict(zip(args["group_by"], key))
                for metric in args["metrics"]:
                    values = [r[metric["column"]] for r in members if not missing(r[metric["column"]])]
                    op = metric["operation"]
                    reducers = {"sum": sum, "count": len, "mean": lambda v: sum(v) / len(v),
                                "min": min, "max": max}
                    row[metric["output"]] = reducers[op](values) if values or op in {"sum", "count"} else None
                rows.append(row)
        else:
            raise ValueError(f"Unknown oracle recipe kind {kind}")
        datasets[step["id"]] = rows
    return datasets
