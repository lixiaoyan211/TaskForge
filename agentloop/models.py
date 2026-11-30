from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from .ordering import sort_directions


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    INTERRUPTED = "interrupted"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class OutputRef(Model):
    """An exact object, never an interpolated expression or executable string."""

    ref: str
    field: Literal["dataset_id", "artifact_id", "text"] = "dataset_id"


class Contract(Model):
    columns: list[str] = Field(default_factory=list)
    dtypes: dict[str, str] = Field(default_factory=dict, description=(
        "Expected canonical Arrow types, e.g. string, int64, double, timestamp[ns]. "
        "Never use Pandas object, Int64 or Float64. Omit unknown types."))
    min_rows: int = Field(default=0, ge=0)


class TaskStep(Model):
    step_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    description: str
    tool: str
    arguments: dict[str, Any]
    depends_on: list[str] = Field(default_factory=list)
    contract: Contract = Field(default_factory=Contract)


class SortOrder(Model):
    columns: list[str] = Field(min_length=1, description="Sort keys in priority order, using actual output column names.")
    ascending: StrictBool | list[StrictBool] = Field(default=True, description="false means descending; a list must match columns.")
    na_position: Literal["first", "last"] = "last"

    @model_validator(mode="after")
    def valid_directions(self):
        sort_directions(self.columns, self.ascending)
        return self


class VerificationSpec(Model):
    required_outputs: list[str] = Field(default_factory=list)
    report_contains: list[str] = Field(default_factory=list, description=(
        "Literal text required in Markdown reports only. Must be empty when no Markdown "
        "report is requested. Excel columns belong in expected_columns, not here."))
    expected_columns: dict[str, list[str]] = Field(default_factory=dict, description=(
        "Output basename -> exact ordered column names, only when explicitly required."))
    expected_sheets: dict[str, str] = Field(default_factory=dict, description=(
        "Excel output basename -> required single worksheet name."))
    expected_order: dict[str, SortOrder] = Field(default_factory=dict, description=(
        "Output basename -> explicit row sort contract (columns, ascending, na_position). "
        "For requested descending sorting set ascending=false. Include every affected Excel/Markdown output; "
        "supported sort requirements belong here, not only in semantic_requirements."))
    semantic_requirements: list[str] = Field(default_factory=list)


class TaskPlan(Model):
    goal: str
    version: int = Field(default=1, ge=1)
    steps: list[TaskStep] = Field(min_length=1, max_length=20)
    verification: VerificationSpec = Field(default_factory=VerificationSpec)


class DatasetRef(Model):
    dataset_id: str
    task_id: str
    storage_path: str
    metadata_path: str
    column_schema: dict[str, str] = Field(alias="schema")
    row_count: int
    checksum: str
    metadata_checksum: str
    execution_id: str
    parents: list[str] = Field(default_factory=list)


class Artifact(Model):
    artifact_id: str
    task_id: str
    storage_path: str
    display_name: str
    checksum: str
    execution_id: str
    verified: bool = False


class ToolResult(Model):
    success: bool
    data: dict[str, Any] = Field(default_factory=dict)
    error_type: str | None = None
    error_message: str | None = None
    elapsed: float = 0


class EvaluationResult(Model):
    passed: bool
    checks: dict[str, bool] = Field(default_factory=dict)
    failed: list[str] = Field(default_factory=list)
    unverified: list[str] = Field(default_factory=list)


class Limits(Model):
    max_steps: int = 20
    max_attempts: int = 40
    max_requests: int = 25
    max_retries: int = 2
    max_repairs: int = 2
    max_replans: int = 2
    max_files: int = 10
    max_file_bytes: int = 20 * 1024 * 1024
    max_rows: int = 100_000
    context_tokens: int = 8000
    tool_seconds: int = 30
    model_seconds: int = 60
    task_seconds: int = 600


class RunOptions(Model):
    variant: Literal["B0", "H", "no_context", "no_recovery"] = "H"
    fault: dict[str, Any] = Field(default_factory=dict)
    limits: Limits = Field(default_factory=Limits)
