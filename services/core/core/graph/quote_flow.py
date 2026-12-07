"""Quote flow (PLAN section 3) as a LangGraph graph with a human review interrupt.

ingest/redact happen before the graph starts (`QuoteFlow.start`), so the checkpoint never holds
raw client text. State holds JSON only. Each pass through `price` is a new quote version.

extract -> assume -> profile -> price -> materials -> draft -> review (interrupt)
review: approve -> end, edit -> price again (version + 1)

Nothing here sends anything to a client (hard rule 6). The output is a draft for Dariusz.
"""

from __future__ import annotations

import re
import sqlite3
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel, ConfigDict, Field

from core.assumptions import apply_rules
from core.catalog import Catalog
from core.domain import JobSpec, Profile, Quote, ScopeItem
from core.domain.models import Unit
from core.llm.extraction import ExtractionError, extract_jobspec, load_prompt
from core.llm.provider import LLMOutputError, LLMProvider
from core.materials import estimate_materials
from core.pricing import CustomLine, LineEdit, price_job
from core.privacy import NameSources, redact
from core.quantity import BASES

PROFILE_PROMPT = "profile.v1"
DRAFT_PROMPT = "draft.v1"


class ProfileProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile: Literal["standard", "premium"] = "standard"
    signals: list[str] = Field(default_factory=list)
    reason: str = ""


class DraftText(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intro: str
    closing: str


class CustomLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    qty: Decimal = Field(gt=0)
    unit_rate: Decimal = Field(ge=0)
    unit: Unit | None = None


class LineEditIn(BaseModel):
    """Manual change of a priced line. Both None clears an earlier edit of that code."""

    model_config = ConfigDict(extra="forbid")
    code: str
    qty: Decimal | None = Field(default=None, gt=0)
    unit_rate: Decimal | None = Field(default=None, ge=0)


class AddItemIn(BaseModel):
    """A catalog item added in review, with a quantity chosen by Dariusz."""

    model_config = ConfigDict(extra="forbid")
    code: str
    qty: Decimal = Field(gt=0)
    room: str | None = None


class UnmappedResolution(BaseModel):
    """How Dariusz settles one `unmapped_items` entry: assign to a code, custom line, or reject."""

    model_config = ConfigDict(extra="forbid")
    entry: str  # exactly as listed in the interrupt payload
    action: Literal["assign", "custom", "reject"]
    code: str | None = None  # assign
    qty: Decimal | None = None  # assign (or basis), custom
    basis: str | None = None  # assign
    room: str | None = None  # assign
    name: str | None = None  # custom
    unit_rate: Decimal | None = None  # custom


class ReviewDecision(BaseModel):
    """What Dariusz sends back at the interrupt."""

    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "edit"]
    profile: Literal["standard", "premium"] | None = None
    include_conditional: bool | None = None
    drop_codes: list[str] = Field(default_factory=list)  # remove scope lines by code
    custom_lines: list[CustomLineIn] = Field(default_factory=list)
    line_edits: list[LineEditIn] = Field(default_factory=list)
    add_items: list[AddItemIn] = Field(default_factory=list)
    dropped_assumptions: list[str] | None = None  # full set of switched-off codes, None = keep
    unmapped: list[UnmappedResolution] = Field(default_factory=list)
    negotiated_discount_pln: Decimal | None = None
    negotiated_note: str | None = None
    intro: str | None = None
    closing: str | None = None
    # Document fields Dariusz edits in review. The graph does not keep them: the greeting can hold
    # the client name, so the API stores both next to the client data and uses them at render time.
    greeting: str | None = None
    timeline: str | None = None


def _dec(v: str | None) -> Decimal | None:
    return Decimal(v) if v else None


_CUSTOM = re.compile(r"wlasna_\d+")
_DIGIT = re.compile(r"\d")
_INTERNAL = re.compile(r"\b(premium|standard\w*|profil\w*)\b", re.IGNORECASE)
FALLBACK = DraftText(
    intro=(
        "Dziękujemy za zapytanie. Poniżej znajdą Państwo pozycje wyceny oraz przyjęte założenia."
    ),
    closing="Jeśli któreś założenie się nie zgadza, prosimy o informację. Wycenę poprawimy.",
)


def draft_text_violations(d: DraftText) -> list[str]:
    """Prose must hold no digits and no mention of the internal profile (hard rules 1 and 8)."""
    bad: list[str] = []
    for label, text in (("intro", d.intro), ("closing", d.closing)):
        if _DIGIT.search(text):
            bad.append(f"{label}: contains a digit")
        if _INTERNAL.search(text):
            bad.append(f"{label}: mentions the internal profile")
    return bad


class State(TypedDict, total=False):
    inquiry_id: str
    redacted_text: str
    spec: dict[str, Any]
    extraction_error: list[str]
    profile_proposal: dict[str, Any]
    profile: str
    include_conditional: bool
    negotiated_discount_pln: str | None
    negotiated_note: str | None
    custom_lines: list[dict[str, Any]]
    dropped: list[str]
    dropped_assumptions: list[str]
    line_edits: dict[str, dict[str, str | None]]
    version: int
    quote: dict[str, Any]
    materials: dict[str, str]
    draft: dict[str, Any]
    draft_fallback: bool
    versions: list[dict[str, Any]]  # every priced version, newest last
    status: str


class QuoteFlow:
    def __init__(
        self,
        catalog: Catalog,
        provider: LLMProvider,
        db_path: str | Path = ":memory:",
        validator: str = "v2",
        checkpointer: BaseCheckpointSaver[Any] | None = None,
    ) -> None:
        self.catalog = catalog
        self.provider = provider
        self.validator = validator
        # SQLite by default. Production passes a Postgres saver (the API does, see its db module).
        self._conn: sqlite3.Connection | None = None
        if checkpointer is None:
            self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
            checkpointer = SqliteSaver(self._conn)
        self.checkpointer = checkpointer
        self.graph = self._build().compile(checkpointer=self.checkpointer)

    # --- nodes ----------------------------------------------------------------------------

    def _extract(self, s: State) -> dict[str, Any]:
        try:
            spec, _ = extract_jobspec(
                s["redacted_text"],
                self.catalog,
                self.provider,
                s["inquiry_id"],
                self.validator,
            )
        except (ExtractionError, LLMOutputError) as exc:
            msgs = exc.issues if isinstance(exc, ExtractionError) else [str(exc)]
            return {"extraction_error": list(msgs), "status": "extraction_failed"}
        return {"spec": spec.model_dump(mode="json"), "status": "extracted"}

    def _assume(self, s: State) -> dict[str, Any]:
        spec = apply_rules(JobSpec.model_validate(s["spec"]))
        return {"spec": spec.model_dump(mode="json")}

    def _profile(self, s: State) -> dict[str, Any]:
        try:
            prop = self.provider.structured(
                load_prompt(PROFILE_PROMPT), s["redacted_text"], ProfileProposal
            )
        except LLMOutputError:
            prop = ProfileProposal(reason="model unavailable, default profile")
        return {"profile_proposal": prop.model_dump(), "profile": prop.profile}

    def _price(self, s: State) -> dict[str, Any]:
        spec = JobSpec.model_validate(s["spec"])
        drop = set(s.get("dropped", []))
        off = set(s.get("dropped_assumptions", []))
        spec = spec.model_copy(
            update={
                "scope": tuple(i for i in spec.scope if i.code not in drop),
                "assumptions": tuple(a for a in spec.assumptions if a.code not in off),
            }
        )
        in_scope = {i.code for i in spec.scope}
        edits = {
            code: LineEdit(_dec(e.get("qty")), _dec(e.get("unit_rate")))
            for code, e in s.get("line_edits", {}).items()
            if code in in_scope  # an edit of a dropped line waits, it is not an error
        }
        disc = s.get("negotiated_discount_pln")
        quote = price_job(
            spec,
            self.catalog,
            Profile(s["profile"]),
            quote_id=s["inquiry_id"],
            version=s.get("version", 0) + 1,
            include_conditional=s.get("include_conditional", True),
            negotiated_discount_pln=Decimal(disc) if disc else None,
            negotiated_note=s.get("negotiated_note"),
            custom_lines=[
                CustomLine(
                    c["name"],
                    Decimal(c["qty"]),
                    Decimal(c["unit_rate"]),
                    Unit(c["unit"]) if c.get("unit") else None,
                )
                for c in s.get("custom_lines", [])
            ],
            line_edits=edits,
        )
        snap = quote.model_dump(mode="json")
        return {
            "quote": snap,
            "version": quote.version,
            "versions": [*s.get("versions", []), snap],
            "materials": {
                k: str(v) for k, v in vars(estimate_materials(spec, self.catalog)).items()
            },
        }

    def _draft(self, s: State) -> dict[str, Any]:
        if s.get("draft", {}).get("edited"):  # Dariusz's own wording stays
            return {}
        # The model sees the redacted inquiry only, never prices (it has none to compute).
        try:
            d = self.provider.structured(load_prompt(DRAFT_PROMPT), s["redacted_text"], DraftText)
            bad = draft_text_violations(d)
        except LLMOutputError:
            d, bad = FALLBACK, ["model unavailable"]
        if bad:
            return {"draft": {**FALLBACK.model_dump(), "edited": False}, "draft_fallback": True}
        return {"draft": {**d.model_dump(), "edited": False}, "draft_fallback": False}

    def _review(self, s: State) -> Command[Any]:
        raw = interrupt(
            {
                "quote": s["quote"],
                "materials": s["materials"],
                "profile_proposal": s.get("profile_proposal"),
                "draft": s["draft"],
                "unmapped_items": JobSpec.model_validate(s["spec"]).unmapped_items,
                "version": s["version"],
            }
        )
        dec = ReviewDecision.model_validate(raw)
        if dec.action == "approve":
            return Command(update={"status": "approved"}, goto=END)
        spec, extra_custom = self._resolve_unmapped(JobSpec.model_validate(s["spec"]), dec.unmapped)
        spec = self._add_items(spec, dec.add_items)
        added = {a.code for a in dec.add_items}
        # Custom lines are numbered by position (wlasna_1, ...): dropping one removes it for good.
        custom = list(s.get("custom_lines", []))
        gone = {int(c.removeprefix("wlasna_")) for c in dec.drop_codes if _CUSTOM.fullmatch(c)}
        custom = [c for n, c in enumerate(custom, start=1) if n not in gone]
        edits = {k: dict(v) for k, v in s.get("line_edits", {}).items()}
        for e in dec.line_edits:
            m = _CUSTOM.fullmatch(e.code)
            if m:  # a custom line holds its own numbers
                i = int(e.code.removeprefix("wlasna_")) - 1
                if not 0 <= i < len(custom):
                    raise ValueError(f"unknown custom line {e.code!r}")
                custom[i] = {
                    **custom[i],
                    **({"qty": str(e.qty)} if e.qty is not None else {}),
                    **({"unit_rate": str(e.unit_rate)} if e.unit_rate is not None else {}),
                }
            elif e.qty is None and e.unit_rate is None:
                edits.pop(e.code, None)
            else:
                edits[e.code] = {
                    "qty": None if e.qty is None else str(e.qty),
                    "unit_rate": None if e.unit_rate is None else str(e.unit_rate),
                }
        upd: dict[str, Any] = {
            "spec": spec.model_dump(mode="json"),
            "status": "edited",
            "dropped": sorted(
                ({*s.get("dropped", []), *dec.drop_codes} - added)
                - {c for c in dec.drop_codes if _CUSTOM.fullmatch(c)}
            ),
            "line_edits": edits,
            "custom_lines": [
                *custom,
                *[c.model_dump(mode="json") for c in dec.custom_lines],
                *extra_custom,
            ],
        }
        if dec.dropped_assumptions is not None:
            upd["dropped_assumptions"] = sorted(set(dec.dropped_assumptions))
        if dec.profile:
            upd["profile"] = dec.profile
        if dec.include_conditional is not None:
            upd["include_conditional"] = dec.include_conditional
        if dec.negotiated_discount_pln is not None:
            upd["negotiated_discount_pln"] = str(dec.negotiated_discount_pln)
            upd["negotiated_note"] = dec.negotiated_note
        if dec.intro or dec.closing:
            cur = s["draft"]
            upd["draft"] = {
                "intro": dec.intro or cur["intro"],
                "closing": dec.closing or cur["closing"],
                "edited": True,
            }
        return Command(update=upd, goto="price")

    def _add_items(self, spec: JobSpec, items: list[AddItemIn]) -> JobSpec:
        if not items:
            return spec
        codes = {i.code for i in self.catalog.items}
        rooms = {r.name for r in spec.rooms}
        for a in items:
            if a.code not in codes:
                raise ValueError(f"unknown catalog code {a.code!r}")
            if a.room is not None and a.room not in rooms:
                raise ValueError(f"unknown room {a.room!r}")
        scope = (*spec.scope, *(ScopeItem(code=a.code, room=a.room, qty=a.qty) for a in items))
        return apply_rules(spec.model_copy(update={"scope": scope}))

    def _check_unmapped(self, spec: JobSpec, items: list[UnmappedResolution]) -> None:
        codes = {i.code for i in self.catalog.items}
        for r in items:
            if r.entry not in spec.unmapped_items:
                raise ValueError(f"unknown unmapped entry {r.entry!r}")
            if r.action == "assign":
                if r.code not in codes:
                    raise ValueError(f"assign needs a catalog code, got {r.code!r}")
                if (r.qty is None) == (r.basis is None):
                    raise ValueError("assign needs exactly one of qty or basis")
                if r.basis is not None and r.basis not in BASES:
                    raise ValueError(f"unknown basis {r.basis!r}")
                if r.room is not None and r.room not in {x.name for x in spec.rooms}:
                    raise ValueError(f"unknown room {r.room!r}")
            if r.action == "custom" and (not r.name or r.qty is None or r.unit_rate is None):
                raise ValueError("custom needs name, qty and unit_rate")

    def _resolve_unmapped(
        self, spec: JobSpec, items: list[UnmappedResolution]
    ) -> tuple[JobSpec, list[dict[str, Any]]]:
        """Apply the resolutions. Resolved entries leave `unmapped_items`."""
        self._check_unmapped(spec, items)
        scope = list(spec.scope)
        custom: list[dict[str, Any]] = []
        for r in items:
            if r.action == "assign":
                assert r.code is not None
                scope.append(
                    ScopeItem(
                        code=r.code,
                        room=r.room,
                        qty=r.qty,
                        basis=None if r.qty is not None else r.basis,
                    )
                )
            elif r.action == "custom":
                assert r.name and r.qty is not None and r.unit_rate is not None
                custom.append(
                    CustomLineIn(name=r.name, qty=r.qty, unit_rate=r.unit_rate).model_dump(
                        mode="json"
                    )
                )
        done = {r.entry for r in items}
        spec = spec.model_copy(
            update={
                "scope": tuple(scope),
                "unmapped_items": tuple(u for u in spec.unmapped_items if u not in done),
            }
        )
        return (apply_rules(spec) if any(r.action == "assign" for r in items) else spec), custom

    def _after_extract(self, s: State) -> str:
        return END if s.get("status") == "extraction_failed" else "assume"

    def _build(self) -> Any:
        g: Any = StateGraph(State)
        g.add_node("extract", self._extract)
        g.add_node("assume", self._assume)
        g.add_node("profile", self._profile)
        g.add_node("price", self._price)
        g.add_node("draft", self._draft)
        g.add_node("review", self._review)
        g.add_edge(START, "extract")
        g.add_conditional_edges("extract", self._after_extract, ["assume", END])
        g.add_edge("assume", "profile")
        g.add_edge("profile", "price")
        g.add_edge("price", "draft")
        g.add_edge("draft", "review")
        return g

    # --- API ------------------------------------------------------------------------------

    @staticmethod
    def _cfg(thread_id: str, callbacks: list[Any] | None = None) -> Any:
        cfg: dict[str, Any] = {"configurable": {"thread_id": thread_id}}
        if callbacks:
            cfg["callbacks"] = callbacks
        return cfg

    def start(
        self,
        thread_id: str,
        raw_text: str,
        names: NameSources | None = None,
        callbacks: list[Any] | None = None,
    ) -> dict[str, Any]:
        """Redact, then run until the review interrupt. Raw text is not stored anywhere."""
        known = names.all(raw_text) if names else ()
        red = redact(raw_text, known)
        out: dict[str, Any] = self.graph.invoke(
            {"inquiry_id": thread_id, "redacted_text": red.text}, self._cfg(thread_id, callbacks)
        )
        return out

    def resume(
        self, thread_id: str, decision: ReviewDecision, callbacks: list[Any] | None = None
    ) -> dict[str, Any]:
        if decision.unmapped:  # fail before the graph moves: a bad resolution changes nothing
            st = self.graph.get_state(self._cfg(thread_id)).values
            self._check_unmapped(JobSpec.model_validate(st["spec"]), decision.unmapped)
        out: dict[str, Any] = self.graph.invoke(
            Command(resume=decision.model_dump(mode="json")), self._cfg(thread_id, callbacks)
        )
        return out

    def pending(self, thread_id: str) -> Any:
        """The interrupt payload if the thread waits for review, else None."""
        st = self.graph.get_state(self._cfg(thread_id))
        for t in st.tasks:
            if t.interrupts:
                return t.interrupts[0].value
        return None

    def quote_of(self, thread_id: str) -> Quote:
        return Quote.model_validate(self.graph.get_state(self._cfg(thread_id)).values["quote"])

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
