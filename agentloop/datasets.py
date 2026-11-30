import json

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .models import DatasetRef
from .storage import atomic_json, digest, safe_path


def stage_dataset(store, task_id, execution_id, frame, parents, max_rows):
    if len(frame) > max_rows:
        raise ValueError("Dataset exceeds row limit")
    if not frame.columns.is_unique or not all(isinstance(c, str) for c in frame.columns):
        raise ValueError("Dataset requires unique string column names")
    # Arrow safe conversion rejects ambiguous mixed types instead of coercing silently.
    table = pa.Table.from_pandas(frame, preserve_index=False, safe=True)
    root = store.task_dir(task_id)
    identifier = execution_id + "d"
    target = f"datasets/{identifier}.parquet"
    meta_target = f"datasets/{identifier}.json"
    temporary = safe_path(root, f"temp/{execution_id}/data.parquet")
    temporary.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, temporary)
    metadata = {
        "dataset_id": identifier, "task_id": task_id,
        "schema": {f.name: str(f.type) for f in table.schema},
        "row_count": table.num_rows,
        "null_counts": {name: table[name].null_count for name in table.column_names},
        "checksum": digest(temporary), "execution_id": execution_id, "parents": parents,
    }
    meta_temp = temporary.with_suffix(".json")
    atomic_json(meta_temp, metadata)
    ref = DatasetRef(**{k: v for k, v in metadata.items() if k != "null_counts"},
                     storage_path=target, metadata_path=meta_target,
                     metadata_checksum=digest(meta_temp))
    files = [
        {"source": str(temporary.relative_to(root)), "target": target,
         "checksum": ref.checksum},
        {"source": str(meta_temp.relative_to(root)), "target": meta_target,
         "checksum": ref.metadata_checksum},
    ]
    return ref.model_dump(by_alias=True), files


def load_dataset(store, task_id, dataset_id):
    ref = DatasetRef.model_validate(store.get("dataset", dataset_id))
    if ref.task_id != task_id:
        raise PermissionError("Dataset belongs to another task")
    root = store.task_dir(task_id)
    path = safe_path(root, ref.storage_path)
    meta = safe_path(root, ref.metadata_path)
    if digest(path) != ref.checksum or digest(meta) != ref.metadata_checksum:
        raise ValueError("Dataset checksum mismatch")
    metadata = json.loads(meta.read_text(encoding="utf-8"))
    table = pq.read_table(path)
    schema = {f.name: str(f.type) for f in table.schema}
    if schema != ref.column_schema or table.num_rows != ref.row_count:
        raise ValueError("Dataset schema/row count mismatch")
    if metadata["schema"] != schema or metadata["checksum"] != ref.checksum:
        raise ValueError("Dataset metadata mismatch")
    return table.to_pandas()


def read_table(path, sheet_name=0):
    if path.suffix.lower() == ".csv":
        return pd.read_csv(path)
    if path.suffix.lower() == ".xlsx":
        return pd.read_excel(path, sheet_name=sheet_name)
    raise ValueError("Only CSV and XLSX tables are supported")
