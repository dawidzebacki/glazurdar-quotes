from __future__ import annotations

import hmac
import tempfile
from pathlib import Path
from typing import Annotated, Any

from core.catalog import Catalog, load_catalog
from core.graph import ReviewDecision
from core.llm import provider_from_env
from core.llm.provider import LLMProvider
from fastapi import Depends, FastAPI, Header, HTTPException, Response
from fastapi.responses import JSONResponse

from glazurdar_api.config import Settings
from glazurdar_api.schemas import (
    CheckOut,
    DetectIn,
    DetectOut,
    DocumentFields,
    MessageIn,
    MessageOut,
    NewOrder,
    OrderSummary,
    OrderView,
)
from glazurdar_api.service import Conflict, NotFound, OrderService


def create_app(
    settings: Settings,
    catalog: Catalog | None = None,
    provider: LLMProvider | None = None,
    service: OrderService | None = None,
) -> FastAPI:
    svc = service or OrderService(
        catalog or load_catalog(settings.rates_path),
        provider or provider_from_env("tool"),
        settings.data_dir,
        client_data_key=settings.client_data_key,
        eval_dir=settings.eval_dir,
        database_url=settings.database_url,
    )
    app = FastAPI(title="GlazurDar quotes API", docs_url=None, redoc_url=None)
    app.state.service = svc

    def auth(authorization: Annotated[str | None, Header()] = None) -> None:
        sent = (authorization or "").removeprefix("Bearer ").strip()
        if not hmac.compare_digest(sent.encode(), settings.api_token.encode()):
            raise HTTPException(status_code=401, detail="unauthorized")

    guard = [Depends(auth)]

    @app.exception_handler(NotFound)
    def _nf(_: Any, exc: NotFound) -> JSONResponse:
        return JSONResponse({"detail": "order not found"}, status_code=404)

    @app.exception_handler(Conflict)
    def _conflict(_: Any, exc: Conflict) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.get("/health")
    def health() -> JSONResponse:
        """Open, no data: the process is up and the database answers."""
        try:
            ok = svc.ready()
        except Exception:  # a dead database must show as unhealthy, whatever the driver raises
            ok = False
        return JSONResponse({"status": "ok" if ok else "degraded"}, status_code=200 if ok else 503)

    @app.post("/orders", status_code=201, dependencies=guard)
    def create_order(new: NewOrder) -> OrderView:
        return svc.create(new)

    @app.get("/orders", dependencies=guard)
    def list_orders() -> list[OrderSummary]:
        return svc.list_orders()

    @app.get("/orders/{order_id}", dependencies=guard)
    def get_order(order_id: str) -> OrderView:
        return svc.view(order_id)

    @app.get("/orders/{order_id}/original", dependencies=guard)
    def original(order_id: str) -> dict[str, str | None]:
        return {"text": svc.original_text(order_id)}

    @app.get("/catalog", dependencies=guard)
    def catalog_items() -> dict[str, Any]:
        from core.quantity import BASES

        return {"items": svc.catalog_items(), "bases": sorted(BASES)}

    @app.post("/orders/{order_id}/decision", dependencies=guard)
    def decide(order_id: str, decision: ReviewDecision) -> OrderView:
        return svc.decide(order_id, decision)

    @app.put("/orders/{order_id}/document", dependencies=guard)
    def put_document(order_id: str, fields: DocumentFields) -> DocumentFields:
        return svc.put_document(order_id, fields)

    @app.get("/orders/{order_id}/message", dependencies=guard)
    def message(order_id: str) -> MessageOut:
        return svc.message(order_id)

    @app.put("/orders/{order_id}/message", dependencies=guard)
    def save_message(order_id: str, body: MessageIn) -> MessageOut:
        return svc.save_message(order_id, body.text)

    @app.post("/orders/{order_id}/message/check", dependencies=guard)
    def check_message(order_id: str, body: MessageIn) -> CheckOut:
        bad = svc.check_message(order_id, body.text or "")
        return CheckOut(amount_errors=bad, blocked=bool(bad))

    @app.get("/orders/{order_id}/message.txt", dependencies=guard)
    def message_txt(order_id: str) -> Response:
        return Response(
            content=svc.message(order_id).text,
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="wiadomosc-{order_id}.txt"'},
        )

    @app.post("/detect-client", dependencies=guard)
    def detect_client(body: DetectIn) -> DetectOut:
        first, last = svc.detect_client(body.text)
        return DetectOut(first_name=first, last_name=last)

    @app.get("/orders/{order_id}/pdf", dependencies=guard)
    def pdf(order_id: str, inline: bool = False) -> Response:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "oferta.pdf"
            try:
                svc.pdf(order_id, out)
            except (ImportError, OSError) as exc:  # Chromium not installed
                raise HTTPException(status_code=503, detail="PDF engine unavailable") from exc
            data = out.read_bytes()
        return Response(
            content=data,
            media_type="application/pdf",
            headers={
                "Content-Disposition": (
                    f'{"inline" if inline else "attachment"}; filename="oferta-{order_id}.pdf"'
                )
            },
        )

    return app


def factory() -> FastAPI:
    """`uvicorn glazurdar_api.app:factory --factory`"""
    return create_app(Settings.from_env())
