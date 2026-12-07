"""Domain models. Pure data, no I/O, no LLM.

Money is `Decimal` in PLN. Quantities are `Decimal` too, so sums stay exact.
Free-text fields that reach the client are Polish. Codes and field names are English.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Money = Annotated[Decimal, Field(decimal_places=2)]
NonNegative = Annotated[Decimal, Field(ge=0)]


class Unit(StrEnum):
    M2 = "m2"
    MB = "mb"
    SZT = "szt"
    KPL = "kpl"
    PKT = "pkt"


class Profile(StrEnum):
    """Internal label. Never shown to the client (the rules rule 8)."""

    STANDARD = "standard"
    PREMIUM = "premium"


class DocumentType(StrEnum):
    OFFER = "offer"
    CORRECTION = "correction"  # later
    ANNEX = "annex"  # later


class InquirySource(StrEnum):
    FIXLY = "fixly"
    EMAIL = "email"
    OTHER = "other"


class Confidence(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class LineKind(StrEnum):
    ITEM = "item"
    LOGISTICS = "logistics"  # one flat line
    DISCOUNT = "discount"  # volume or negotiated, never a change of unit rates
    ROUNDING = "rounding"  # explicit line that brings the total to a multiple of 50 zł


class SurfaceKind(StrEnum):
    FLOOR = "floor"
    WALL = "wall"
    CEILING = "ceiling"


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Inquiry(_Model):
    """Raw client request after redaction. `text` must never hold PII."""

    id: str
    source: InquirySource
    text: str
    received_at: datetime | None = None


class Surface(_Model):
    kind: SurfaceKind
    area_m2: NonNegative
    # True if derived by a rule (for example walls from floor m2) and not given by the client.
    estimated: bool = False


class Room(_Model):
    name: str
    length_m: NonNegative | None = None
    width_m: NonNegative | None = None
    height_m: NonNegative | None = None
    floor_area_m2: NonNegative | None = None
    surfaces: tuple[Surface, ...] = ()
    # Lengths (m) of the walls the client marked for tiles, tiled full height.
    # When given, wet/tiled wall area is computed from them and not from the default share.
    tiled_walls_m: tuple[NonNegative, ...] = ()
    notes: tuple[str, ...] = ()


class ScopeItem(_Model):
    """One catalog item the job needs. `qty` may be filled by core/geometry, not by the LLM."""

    code: str
    room: str | None = None
    qty: NonNegative | None = None
    # How core/quantity derives `qty` when it is None: floor_m2, ceiling_m2, walls_m2, wet_walls_m2,
    # dry_walls_m2, perimeter_m or each. The LLM never fills `qty` with computed numbers.
    basis: str | None = None
    # Modifier signals as seen in the inquiry, for example "herringbone", "long_side_cm>=100".
    flags: tuple[str, ...] = ()
    conditional: bool = False  # "to verify on site"
    note: str | None = None  # INTERNAL: reviewed by Dariusz, never rendered to the client
    tile_format: str | None = None  # client-facing, for example "60x120"


class Assumption(_Model):
    code: str
    text: str  # Polish, client-facing, plural voice ("zakładamy"): the PDF
    text_fixly: str | None = None  # first person singular, for the Fixly message
    reason: str  # internal
    confidence: Confidence


class Variant(_Model):
    """A recommended line and a cheaper alternative. Only the recommended one is in the total."""

    recommended: str
    cheaper: str


class OptionalItem(_Model):
    """Work offered as an option. Priced beside the quote, never in the total."""

    code: str
    qty: Decimal
    qty_max: Decimal | None = None  # a range (from qty to qty_max) when the size is not known
    note: str | None = None  # client-facing
    internal_note: str | None = None


JobType = Literal["lazienka", "mieszkanie", "kuchnia", "podlogi", "balkon", "inne"]


class JobSpec(_Model):
    inquiry_id: str
    rooms: tuple[Room, ...] = ()
    scope: tuple[ScopeItem, ...] = ()
    assumptions: tuple[Assumption, ...] = ()
    # Context signals: building type, developer state, urgency, rental vs own use, and so on.
    signals: tuple[str, ...] = ()
    # Catalog codes the client only asked a unit price for ("how much per m2 for ...").
    # They are not part of the quoted scope.
    rate_queries: tuple[str, ...] = ()
    rate_contexts: dict[str, str] = Field(default_factory=dict)  # code -> "w pozostałej części..."
    # Things the extractor could not map (invented codes, bases, flags, rooms, signals, or work
    # outside the contractor's scope). Dariusz reviews them in the panel.
    unmapped_items: tuple[str, ...] = ()
    # Questions for the client. Only what the text, the building context and described
    # attachments do not answer.
    open_questions: tuple[str, ...] = ()
    variants: tuple[Variant, ...] = ()
    optional: tuple[OptionalItem, ...] = ()
    job_type: JobType | None = None  # None: inferred from the rooms and scope
    # Numbers the model gave that core recomputed from numbers in the text (guard v2). Trace only.
    derived: tuple[str, ...] = ()


class QuoteLine(_Model):
    code: str
    name: str
    kind: LineKind = LineKind.ITEM
    unit: Unit | None = None
    qty: NonNegative = Decimal(1)
    unit_rate: Money | None = None
    amount: Money  # exact, never rounded to 50
    conditional: bool = False  # "to verify on site"
    included: bool = True  # Dariusz's choice for conditional lines
    note: str | None = None  # client_note: the only note a document or message may show
    internal_note: str | None = None  # review only, never rendered
    section: str | None = None  # document section for custom lines (otherwise from the code)
    tile_format: str | None = None  # for tile lines, for example "60x120"
    modifiers: tuple[str, ...] = ()  # modifier flags that priced this line
    # Set when Dariusz changed the rate or quantity by hand in review. `catalog_rate` keeps the
    # rate the catalog would have given, so the feedback diff can show the manual change.
    price_override: bool = False
    qty_override: bool = False
    catalog_rate: Money | None = None

    @model_validator(mode="after")
    def _sign_matches_kind(self) -> QuoteLine:
        if self.amount < 0 and self.kind not in (LineKind.DISCOUNT, LineKind.ROUNDING):
            raise ValueError("only discount and rounding lines may be negative")
        return self


class QuoteVariant(_Model):
    """The cheaper alternative of a line, shown next to the recommended one. Not in the total."""

    recommended: str
    cheaper: str
    recommended_amount: Money
    cheaper_amount: Money
    saving: Money
    cheaper_total: Money  # the whole quote total if the cheaper line replaces the recommended one


class QuoteOption(_Model):
    """An optional line outside the total. `amount_max` is set when the size is a range."""

    code: str
    name: str
    unit: Unit
    qty: Decimal
    qty_max: Decimal | None = None
    unit_rate: Money
    amount: Money
    amount_max: Money | None = None
    note: str | None = None  # client_note
    internal_note: str | None = None


class Quote(_Model):
    """A priced draft. Versioned from day one: every save is a new `version`."""

    id: str
    version: int = Field(ge=1)
    document_type: DocumentType = DocumentType.OFFER
    profile: Profile
    lines: tuple[QuoteLine, ...]
    total: Money
    assumptions: tuple[Assumption, ...] = ()
    terms: tuple[str, ...] = ()
    variants: tuple[QuoteVariant, ...] = ()
    optional_lines: tuple[QuoteOption, ...] = ()

    @model_validator(mode="after")
    def _total_is_sum_of_lines(self) -> Quote:
        # Hard rule 2. Rounding to 50 zł is an explicit line, so this always holds.
        included = sum((ln.amount for ln in self.lines if ln.included), Decimal(0))
        if self.total != included:
            raise ValueError(f"total {self.total} != sum of lines {included}")
        return self
