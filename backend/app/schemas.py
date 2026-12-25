from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .transforms import Transformation

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Severity = Literal["low", "medium", "high"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FieldMapping(Strict):
    target_field: str
    source_field: str | None = None
    transformations: list[Transformation] = Field(min_length=1, max_length=8)
    confidence: float | None = Field(default=None, ge=0, le=1)
    rationale: str = Field(default="", max_length=1000)


class Risk(Strict):
    severity: Severity
    target_field: str | None = None
    message: str = Field(min_length=1, max_length=1000)


class Clarification(Strict):
    question: str = Field(min_length=1, max_length=1000)
    target_field: str | None = None


class PlanContent(Strict):
    summary: str = Field(default="", max_length=3000)
    mappings: list[FieldMapping] = Field(max_length=50)
    risks: list[Risk] = Field(default_factory=list, max_length=50)
    clarification_questions: list[Clarification] = Field(default_factory=list, max_length=20)


class CreateMigration(Strict):
    name: Name
    actor: Name


class SelectSource(Strict):
    actor: Name
    dataset_id: int | None


class ProposePlan(Strict):
    actor: Name
    planner: Literal["openai", "gemini", "rules"]


class EditPlan(Strict):
    actor: Name
    base_version: int
    mappings: list[FieldMapping] = Field(max_length=50)
    change_note: str = Field(default="", max_length=500)


class ValidateMappings(Strict):
    mappings: list[FieldMapping] = Field(max_length=50)


class Decision(Strict):
    version: int
    plan_hash: str
    decision: Literal["approved", "rejected"]
    reviewer: Name
    comment: str = Field(default="", max_length=1000)


class Answer(Strict):
    question: str = Field(min_length=1, max_length=1000)
    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    actor: Name


class ActorOnly(Strict):
    actor: Name


class ActorVersion(ActorOnly):
    version: int


class Execute(ActorVersion):
    simulate_failure_after_batches: int | None = Field(default=None, ge=0, le=100)


class Rollback(Strict):
    actor: Name
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
