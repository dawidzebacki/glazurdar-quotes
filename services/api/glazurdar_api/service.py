"""Order workflow: store + graph + renderers. The routes call only this."""

from __future__ import annotations

import json
import threading
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from core.catalog import Catalog
from core.domain import JobSpec, Quote
from core.domain.jobtype import job_label
from core.graph import QuoteFlow, ReviewDecision
from core.llm.provider import LLMProvider
from core.privacy import NameSources
from core.privacy.names import guess_client_name
from core.render import (
    ClientInfo,
    DocumentOptions,
    FixlyMessage,
    RenderConfig,
    build_document,
    html_to_pdf,
    render_fixly,
    render_html,
)
from core.render.config import STAGES, stage_of, stage_title
from core.render.format import money
from core.render.guard import foreign_amounts

from glazurdar_api import feedback as fb
from glazurdar_api.db import open_db, pg_checkpointer
from glazurdar_api.schemas import (
    DocumentFields,
    GroupView,
    MessageOut,
    NewOrder,
    OrderSummary,
    OrderView,
    VersionInfo,
)
from glazurdar_api.store import OrderRow, OrderStore


class NotFound(LookupError):
    pass


class Conflict(RuntimeError):
    pass


def _pl(v: str | Decimal) -> str:
    return money(Decimal(v))  # one formatter for the PDF, the message and the panel


def describe_change(prev: dict[str, Any], cur: dict[str, Any]) -> list[str]:
    """What changed between two priced versions, as short Polish lines for the history."""
    d = fb.diff_quotes(prev, cur)
    out = [f"Dodano: {x['name']}" for x in d["lines_added"]]
    out += [f"Usunięto: {x['name']}" for x in d["lines_removed"]]
    for c in d["lines_changed"]:
        if "qty" in c:
            out.append(f"Ilość: {c['name']} ({_pl(c['qty']['from'])} → {_pl(c['qty']['to'])})")
        if "unit_rate" in c:
            tag = "cena ręczna" if c.get("price_override") else "cena"
            out.append(
                f"{tag.capitalize()}: {c['name']} ({_pl(c['unit_rate']['from'])} → "
                f"{_pl(c['unit_rate']['to'])} zł)"
            )
    out += [
        f"{'Włączono' if c['included'] else 'Wyłączono'} pozycję warunkową: {c['code']}"
        for c in d["conditional_changed"]
    ]
    out += [f"Wyłączono założenie: {c}" for c in d["assumptions_off"]]
    out += [f"Włączono założenie: {c}" for c in d["assumptions_added"]]
    if d["profile"]:
        out.append("Zmieniono profil wyceny")
    return out


class OrderService:
    def __init__(
        self,
        catalog: Catalog,
        provider: LLMProvider,
        data_dir: Path | None = None,
        config: RenderConfig | None = None,
        client_data_key: str | None = None,
        eval_dir: Path | None = None,
        database_url: str | None = None,
    ) -> None:
        if data_dir is not None:
            data_dir.mkdir(parents=True, exist_ok=True)
        graph_db = ":memory:" if data_dir is None else data_dir / "graph.db"
        orders_db = ":memory:" if data_dir is None else data_dir / "orders.db"
        self.catalog = catalog
        self.config = config or RenderConfig()
        self._pool: Any = None
        if database_url:  # production: the graph and the order tables both live in Postgres
            saver, self._pool = pg_checkpointer(database_url)
            self.flow = QuoteFlow(catalog, provider, checkpointer=saver)
        else:
            self.flow = QuoteFlow(catalog, provider, graph_db)
        self.store = OrderStore(orders_db, client_data_key, db=open_db(database_url, orders_db))
        self.eval_dir = eval_dir
        self._lock = threading.Lock()  # one graph call at a time: SQLite checkpointer

    # --- helpers ----------------------------------------------------------------------------

    def _values(self, order_id: str) -> dict[str, Any]:
        vals: dict[str, Any] = self.flow.graph.get_state(self.flow._cfg(order_id)).values
        return vals

    def _row(self, order_id: str) -> OrderRow:
        row = self.store.get(order_id)
        if row is None:
            raise NotFound(order_id)
        return row

    def _status(self, order_id: str) -> str:
        status = self._values(order_id).get("status")
        if status in ("extraction_failed", "approved"):
            return str(status)
        return "awaiting_review"

    def _title(self, job: str | None, client: ClientInfo) -> str:
        place = " ".join(p for p in (client.city, client.district) if p)
        return " · ".join(p for p in (job, place, client.first_name) if p)

    def _summary(self, row: OrderRow) -> OrderSummary:
        vals = self._values(row.id)
        client = self.store.client(row.id)
        quote = vals.get("quote")
        job = None
        if vals.get("spec"):
            job = job_label(JobSpec.model_validate(vals["spec"]))
        return OrderSummary(
            id=row.id,
            created_at=row.created_at,
            source=row.source,
            status=row.status,
            version=vals.get("version"),
            total=quote["total"] if quote else None,
            title=self._title(job, client) or row.id,
            job_type=job,
            client_first_name=client.first_name,
            place=" ".join(p for p in (client.city, client.district) if p) or None,
        )

    # --- orders -----------------------------------------------------------------------------

    def detect_client(self, text: str) -> tuple[str | None, str | None]:
        guess = guess_client_name(text)  # local, on the raw text, nothing goes to a model
        return (guess[0], guess[1]) if guess else (None, None)

    def create(self, new: NewOrder) -> OrderView:
        order_id = uuid.uuid4().hex[:12]
        c = new.client
        client = ClientInfo(
            first_name=c.first_name, last_name=c.last_name, city=c.city, district=c.district
        )
        self.store.create(order_id, new.source, client, new.text)
        names = [n for n in (c.first_name, c.last_name) if n]
        if len(names) == 2:
            names.append(" ".join(names))
        guess = guess_client_name(new.text)
        if guess:  # redact what we can see in the text even if the form fields stay empty
            names += [n for n in guess if n and n not in names]
        with self._lock:
            # The raw text goes into redaction and nowhere else.
            self.flow.start(order_id, new.text, NameSources(signature=tuple(names)))
        self.store.set_status(order_id, self._status(order_id))
        return self.view(order_id)

    def list_orders(self) -> list[OrderSummary]:
        return [self._summary(r) for r in self.store.all()]

    def _groups(self, quote: dict[str, Any]) -> tuple[list[GroupView], list[dict[str, Any]]]:
        items = [ln for ln in quote["lines"] if ln["kind"] == "item"]
        codes = {ln["code"] for ln in items}
        by: dict[str, list[dict[str, Any]]] = {}
        for ln in items:
            by.setdefault(stage_of(ln["code"], ln.get("section")), []).append(ln)
        order = [s for s in STAGES if s in by] + sorted(s for s in by if s not in STAGES)
        groups = [
            GroupView(
                title=stage_title(s, codes),
                subtotal=str(
                    sum((Decimal(x["amount"]) for x in by[s] if x["included"]), Decimal(0))
                ),
                lines=by[s],
            )
            for s in order
        ]
        return groups, [ln for ln in quote["lines"] if ln["kind"] != "item"]

    def view(self, order_id: str) -> OrderView:
        row = self._row(order_id)
        vals = self._values(order_id)
        base = self._summary(row)
        quote = vals.get("quote")
        if not quote:
            return OrderView(
                **base.model_dump(), extraction_issues=list(vals.get("extraction_error", []))
            )
        spec = JobSpec.model_validate(vals["spec"])
        snaps = vals.get("versions", [])
        history = [
            VersionInfo(
                version=s["version"],
                total=s["total"],
                delta=str(Decimal(s["total"]) - Decimal(snaps[i - 1]["total"])) if i else None,
                summary=describe_change(snaps[i - 1], s) if i else [],
            )
            for i, s in enumerate(snaps)
        ]
        groups, extra = self._groups(quote)
        return OrderView(
            **base.model_dump(),
            quote=quote,
            groups=groups,
            extra_lines=extra,
            previous_total=snaps[-2]["total"] if len(snaps) > 1 else None,
            versions=history,
            materials=vals.get("materials", {}),
            profile_proposal=vals.get("profile_proposal"),
            unmapped_items=list(spec.unmapped_items),
            open_questions=list(spec.open_questions),
            dropped_assumptions=list(vals.get("dropped_assumptions", [])),
            document=DocumentFields(
                greeting=row.greeting,
                timeline=row.timeline,
                show_why_us=row.show_why_us,
                intro_text=row.intro_text,
            ),
            feedback=self.store.feedback(order_id),
            message_amount_errors=self._message_errors(order_id, row.status),
            message_blocked=bool(self._message_errors(order_id, row.status)),
        )

    def _message_errors(self, order_id: str, status: str) -> list[str]:
        saved = self.store.message(order_id)
        if not saved or status == "approved":
            return []
        return self.check_message(order_id, saved)

    def decide(self, order_id: str, decision: ReviewDecision) -> OrderView:
        row = self._row(order_id)
        if row.status != "awaiting_review":
            raise Conflict(f"order is {row.status}, it takes no review decision")
        if decision.action == "approve":
            return self.approve(order_id)
        # The greeting can hold the client name: it is kept in the order record, not in the graph.
        if decision.greeting is not None:
            self.set_document(order_id, greeting=decision.greeting or None)
            decision = decision.model_copy(update={"greeting": None})
        if decision.timeline is not None:
            self.set_document(order_id, timeline=decision.timeline or None)
            decision = decision.model_copy(update={"timeline": None})
        try:
            with self._lock:
                self.flow.resume(order_id, decision)
        except ValueError as exc:  # a bad resolution or edit changes nothing
            raise Conflict(str(exc)) from exc
        self.store.set_status(order_id, self._status(order_id))
        return self.view(order_id)

    def approve(self, order_id: str) -> OrderView:
        row = self._row(order_id)
        if row.status != "awaiting_review":
            raise Conflict(f"order is {row.status}, it cannot be approved")
        bad = self._message_errors(order_id, row.status)
        if bad:
            raise Conflict(f"Kwoty w wiadomości nie zgadzają się z wyceną: {', '.join(bad)}")
        vals = self._values(order_id)
        snaps = vals["versions"]
        generated = self.message(order_id).generated
        final_text = self.store.message(order_id) or generated
        diff = fb.diff_quotes(snaps[0], snaps[-1])
        diff["versions"] = len(snaps)
        diff["message"] = fb.message_edit(generated, final_text)
        diff["document"] = {
            "greeting_set": bool(row.greeting),
            "timeline_set": bool(row.timeline),
            "intro_edited": bool(row.intro_text),
            "why_us_shown": row.show_why_us,
        }
        with self._lock:
            self.flow.resume(order_id, ReviewDecision(action="approve"))
        self.store.set_status(order_id, "approved")
        if final_text != generated:
            self.store.set_message(order_id, final_text)
        self.store.save_feedback(order_id, diff)
        self._write_eval_case(order_id, row.source, diff)
        return self.view(order_id)

    def _write_eval_case(self, order_id: str, source: str, diff: dict[str, Any]) -> None:
        if self.eval_dir is None:
            return
        vals = self._values(order_id)
        case = fb.eval_case(
            order_id,
            vals,
            vals["quote"],
            diff,
            source,
            self.store.approved_at(order_id) or datetime.now(UTC).isoformat(timespec="seconds"),
        )
        self.eval_dir.mkdir(parents=True, exist_ok=True)
        (self.eval_dir / f"{case['case_id']}.json").write_text(
            json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n"
        )

    def set_document(self, order_id: str, **changes: Any) -> DocumentFields:
        row = self._row(order_id)
        cur = DocumentFields(
            greeting=row.greeting,
            timeline=row.timeline,
            show_why_us=row.show_why_us,
            intro_text=row.intro_text,
        )
        new = cur.model_copy(update=changes)
        self.store.update_document(
            order_id,
            greeting=new.greeting,
            timeline=new.timeline,
            show_why_us=new.show_why_us,
            intro_text=new.intro_text,
        )
        return new

    def put_document(self, order_id: str, fields: DocumentFields) -> DocumentFields:
        row = self._row(order_id)
        if row.status == "approved":
            raise Conflict("the order is approved")
        return self.set_document(order_id, **fields.model_dump())

    # --- documents --------------------------------------------------------------------------

    def _quote_and_spec(self, order_id: str) -> tuple[Quote, JobSpec]:
        self._row(order_id)
        vals = self._values(order_id)
        if not vals.get("quote"):
            raise Conflict("no quote yet")
        return Quote.model_validate(vals["quote"]), JobSpec.model_validate(vals["spec"])

    def _render_message(self, order_id: str) -> FixlyMessage:
        row = self._row(order_id)
        quote, spec = self._quote_and_spec(order_id)
        return render_fixly(
            quote,
            spec,
            self.catalog,
            self.store.client(order_id),
            self.config,
            deadline_sentence=row.timeline,
            greeting=row.greeting,
        )

    def check_message(self, order_id: str, text: str) -> list[str]:
        """Amounts in a hand-edited text that the current quote did not produce."""
        quote, _ = self._quote_and_spec(order_id)
        return foreign_amounts(text, quote, self._render_message(order_id).text)

    def message(self, order_id: str) -> MessageOut:
        m = self._render_message(order_id)
        saved = self.store.message(order_id)
        bad = self.check_message(order_id, saved) if saved else []
        return MessageOut(
            text=saved or m.text,
            generated=m.text,
            edited=bool(saved) and saved != m.text,
            body_chars=m.body_chars,
            warnings=m.warnings,
            amount_errors=bad,
            blocked=bool(bad),
        )

    def save_message(self, order_id: str, text: str | None) -> MessageOut:
        row = self._row(order_id)
        if row.status == "approved":
            raise Conflict("the order is approved")
        generated = self._render_message(order_id).text
        self.store.set_message(order_id, None if text in (None, "", generated) else text)
        return self.message(order_id)

    def pdf(self, order_id: str, out: Path) -> str:
        row = self._row(order_id)
        quote, spec = self._quote_and_spec(order_id)
        doc = build_document(
            quote,
            spec,
            self.catalog,
            self.config,
            self.store.client(order_id),
            DocumentOptions(
                show_intro=bool(row.intro_text),
                intro_text=row.intro_text,
                show_why_us=row.show_why_us,
                timeline=row.timeline,
            ),
        )
        return html_to_pdf(render_html(doc, self.config), out)

    def original_text(self, order_id: str) -> str | None:
        self._row(order_id)
        return self.store.original_text(order_id)

    def catalog_items(self) -> list[dict[str, str]]:
        """Codes, names and units for the review screen. Rates are not sent to the browser."""
        return [{"code": i.code, "name": i.name, "unit": i.unit.value} for i in self.catalog.items]

    def total(self, order_id: str) -> Decimal | None:
        q = self._values(order_id).get("quote")
        return Decimal(q["total"]) if q else None

    def ready(self) -> bool:
        return self.store.ping()

    def purge_client_data(self, months: int = 24) -> int:
        return self.store.purge_client_data(months=months)

    def close(self) -> None:
        self.flow.close()
        self.store.close()
        if self._pool is not None:
            self._pool.close()
