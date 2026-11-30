"""Explicit sort constraints and an independent adjacent-row order checker."""
import re

import pandas as pd


def sort_directions(columns, ascending=True):
    if len(set(columns)) != len(columns) or any(not c.strip() for c in columns):
        raise ValueError("Sort columns must be unique and nonempty")
    if not columns:
        if ascending is not True:
            raise ValueError("Sort directions require sort columns")
        return []
    directions = ascending if isinstance(ascending, list) else [ascending] * len(columns)
    if len(directions) != len(columns) or any(type(d) is not bool for d in directions):
        raise ValueError("ascending must be a boolean or one boolean per sort column")
    return directions


def column_key(value):
    return value.strip().strip("`\"'“”‘’ ").casefold()


# Reviewed descriptions, never model-provided alias declarations. Literal headers
# take priority; a description with multiple candidate headers remains ambiguous.
COLUMN_ALIASES = (
    frozenset({"year", "年份", "年度", "年"}),
    frozenset({"total_bill", "total bill", "消费金额", "消费总额", "总消费额", "消费额", "账单金额", "账单总额"}),
    frozenset({"tip", "小费", "小费金额", "小费总额"}),
    frozenset({"size", "party size", "party_size", "用餐人数", "就餐人数", "人数"}),
)


def resolve_order_columns(names, available):
    resolved = []
    for name in names:
        key = column_key(name)
        exact = [c for c in available if column_key(str(c)) == key]
        if exact:
            candidates = exact
        else:
            # Explicit physical headers in parentheses are evidence, not an
            # arbitrary alias supplied by the model: 消费金额（total_bill）.
            mentions = re.findall(r"[（(]([^（）()]+)[）)]", name)
            if mentions:
                mentions.append(re.sub(r"[（(][^（）()]+[）)]", "", name).strip())
            mentioned = {column_key(m) for m in mentions}
            candidates = [c for c in available if column_key(str(c)) in mentioned]
            if not candidates:
                group = next((group for group in COLUMN_ALIASES if key in group), frozenset())
                candidates = [c for c in available if column_key(str(c)) in group]
        if len(candidates) != 1:
            return None
        resolved.append(candidates[0])
    return resolved


def preserves_original_columns(goal):
    pattern = r"保留(?:所有|全部)?(?:的)?原始列|\b(?:keep|preserve|retain)\s+(?:all\s+)?(?:the\s+)?original\s+columns\b"
    return any(not re.search(r"(?:不|不要|无需|不用|不必|不需要|not)\s*$", goal[:m.start()], re.I)
               for m in re.finditer(pattern, goal, re.I))


def original_columns(manifest):
    schemas = {tuple(m["columns"]) for m in manifest if m.get("columns")}
    return list(next(iter(schemas))) if len(schemas) == 1 else None


def plan_output_columns(plan, manifest=()):
    """Infer output headers from table-tool configuration and trusted CSV headers."""
    by_id = {s.step_id: s for s in plan.steps}
    inputs = {m["path"]: m["columns"] for m in manifest if m.get("columns")}
    cache = {}

    def infer(identifier):
        if identifier in cache:
            return cache[identifier]
        cache[identifier] = None
        step = by_id.get(identifier)
        if step is None:
            return None
        args, tool = step.arguments, step.tool
        def parent(key="dataset_id"):
            ref = args.get(key)
            return infer(ref["ref"]) if isinstance(ref, dict) and "ref" in ref else None
        columns = None
        if tool == "read_table":
            if str(args.get("path", "")).lower().endswith(".csv") or args.get("sheet_name", 0) == 0:
                columns = inputs.get(args.get("path"))
            columns = columns or step.contract.columns or None
        elif tool == "aggregate_data":
            keys, metrics = args.get("group_by"), args.get("metrics")
            if isinstance(keys, list) and isinstance(metrics, list) and all(isinstance(m, dict) and "output" in m for m in metrics):
                columns = keys + [m["output"] for m in metrics]
        elif tool == "transform_data":
            source = parent()
            rename = args.get("rename", {})
            columns = args.get("columns") or ([rename.get(c, c) for c in source] if source is not None and isinstance(rename, dict) else None)
        elif tool in {"write_excel", "write_markdown", "clean_data"}:
            columns = parent()
        elif tool == "merge_datasets":
            schemas = [infer(r["ref"]) if isinstance(r, dict) and "ref" in r else None for r in args["dataset_ids"]]
            columns = schemas[0] if schemas and all(s is not None and s == schemas[0] for s in schemas) else None
        elif tool == "join_data":
            left, right = parent("left_id"), parent("right_id")
            if left is not None and right is not None:
                columns = left + [c + "_right" if c in left else c for c in right if c not in args["on"]]
        cache[identifier] = list(columns) if columns is not None else None
        return cache[identifier]

    return {s.arguments["name"]: infer(s.step_id) for s in plan.steps
            if s.tool in {"write_excel", "write_markdown"} and isinstance(s.arguments.get("name"), str)}


def requested_order(goal):
    """Conservative extraction from the original USER goal, never uploaded documents.

    Recognizes explicit named-column Chinese and English directions. It is not a
    general natural-language constraint extractor; unsupported wording stays unverified.
    """
    patterns = [
        r"(?:按照|根据|按)\s*(?P<column>[^，,。;；\n]{1,64}?)\s*(?P<direction>降序|升序|从高到低|由高到低|从大到小|由大到小|从低到高|由低到高|从小到大|由小到大)",
        r"(?:sort(?:ed)?\s+by|order(?:ed)?\s+by|then\s+by)\s+(?P<column>[^,;.\n]{1,64}?)\s+(?:in\s+)?(?P<direction>descending|ascending|desc\b|asc\b|from\s+high\s+to\s+low|from\s+low\s+to\s+high)",
    ]
    matches = sorted([m for p in patterns for m in re.finditer(p, goal, re.I)], key=lambda m: m.start())
    result = []
    for match in matches:
        column = column_key(match["column"])
        direction = match["direction"].lower()
        ascending = direction in {"升序", "从低到高", "由低到高", "从小到大", "由小到大", "ascending", "asc", "from low to high"}
        prior = next((d for c, d in result if c == column), None)
        if prior is not None:
            if prior != ascending:
                raise ValueError("Conflicting explicit user sort directions")
        else:
            result.append((column, ascending))
    return result


def ordered_rows(frame, columns, ascending=True, na_position="last"):
    """Check lexicographic row order without sorting or calling the transform tool."""
    try:
        directions = sort_directions(columns, ascending)
        if not columns or na_position not in {"first", "last"} or not set(columns) <= set(frame.columns):
            return False
        previous = None
        for current in frame[columns].itertuples(index=False, name=None):
            if previous is not None:
                for left, right, up in zip(previous, current, directions):
                    left_null, right_null = bool(pd.isna(left)), bool(pd.isna(right))
                    if left_null and right_null:
                        continue
                    if left_null or right_null:
                        if left_null != (na_position == "first"):
                            return False
                        break
                    if left == right:
                        continue
                    if not bool(left < right if up else left > right):
                        return False
                    break
            previous = current
        return True
    except (TypeError, ValueError, KeyError):
        return False


def requested_columns(frame, requests):
    return resolve_order_columns([c for c, _ in requests], frame.columns)
