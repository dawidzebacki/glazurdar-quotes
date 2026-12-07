from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ClientIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    first_name: str | None = Field(default=None, max_length=80)
    last_name: str | None = Field(default=None, max_length=80)
    city: str | None = Field(default=None, max_length=80)
    district: str | None = Field(default=None, max_length=80)


class NewOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=10, max_length=20000)  # the raw inquiry, redacted on arrival
    source: Literal["fixly", "email", "phone", "other"] = "fixly"
    client: ClientIn = Field(default_factory=ClientIn)


class DocumentFields(BaseModel):
    """What Dariusz fills in at review. Stored with the client data, not in the graph."""

    model_config = ConfigDict(extra="forbid")
    greeting: str | None = Field(default=None, max_length=200)
    timeline: str | None = Field(default=None, max_length=400)
    show_why_us: bool = True
    intro_text: str | None = Field(default=None, max_length=1500)


class OrderSummary(BaseModel):
    id: str
    created_at: str
    source: str
    status: str
    version: int | None = None
    total: str | None = None
    title: str = ""
    job_type: str | None = None  # Polish label, for example "Łazienka"
    client_first_name: str | None = None
    place: str | None = None  # town and district


class GroupView(BaseModel):
    """Lines grouped like the PDF, with the group subtotal."""

    title: str
    subtotal: str
    lines: list[dict[str, Any]]


class VersionInfo(BaseModel):
    version: int
    total: str
    delta: str | None = None  # change of the total against the previous version
    summary: list[str] = Field(default_factory=list)  # what changed, in Polish


class OrderView(OrderSummary):
    quote: dict[str, Any] | None = None
    groups: list[GroupView] = Field(default_factory=list)
    extra_lines: list[dict[str, Any]] = Field(
        default_factory=list
    )  # logistics, discounts, rounding
    previous_total: str | None = None
    versions: list[VersionInfo] = Field(default_factory=list)
    dropped_assumptions: list[str] = Field(default_factory=list)
    feedback: dict[str, Any] | None = None
    message_amount_errors: list[str] = Field(default_factory=list)
    message_blocked: bool = False
    materials: dict[str, str] = Field(default_factory=dict)
    profile_proposal: dict[str, Any] | None = None
    unmapped_items: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    extraction_issues: list[str] = Field(default_factory=list)
    document: DocumentFields = Field(default_factory=DocumentFields)


class MessageOut(BaseModel):
    text: str  # what the panel shows: Dariusz's edit if there is one, else the generated text
    generated: str
    edited: bool
    body_chars: int
    warnings: list[str]
    amount_errors: list[str] = Field(default_factory=list)  # amounts the quote did not produce
    blocked: bool = False  # copy and approval wait until the amounts match the quote


class MessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str | None = Field(default=None, max_length=6000)  # None clears the edit


class CheckOut(BaseModel):
    amount_errors: list[str]
    blocked: bool


class DetectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(max_length=20000)


class DetectOut(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
