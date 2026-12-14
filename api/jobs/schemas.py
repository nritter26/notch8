from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    SUBMITTING = "SUBMITTING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"



class FakeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["fake"]
    steps: int = Field(default=100, ge=1, le=10_000)
    delay_s: float = Field(default=0.1, ge=0, le=5)


JobConfig = Annotated[
    FakeConfig,
    Field(discriminator="type"),
]


class ExecutionTarget(StrEnum):
    WORKER = "worker"
    KUBERNETES = "kubernetes"


class JobRequirements(BaseModel):
    model_config = ConfigDict(extra="forbid")

    platforms: list[str] | None = None
    architectures: list[str] | None = None
    accelerator: Literal["cpu", "cuda"] | None = None
    min_memory_mb: int = Field(default=0, ge=0)
    min_vram_mb: int = Field(default=0, ge=0)


class JobCreate(BaseModel):
    config: JobConfig
    execution_target: ExecutionTarget | None = None
    requirements: JobRequirements = Field(default_factory=JobRequirements)

class JobResponse(BaseModel):
    job_id: int
    job_status: JobStatus
    config: dict
    error: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    updated_at: datetime | None = None
    finished_at: datetime | None = None
    execution_target: ExecutionTarget = ExecutionTarget.WORKER
    requirements: dict = Field(default_factory=dict)


class MetricResponse(BaseModel):
    metric_id: int
    key: str
    step: int
    ts: datetime
    value: float
