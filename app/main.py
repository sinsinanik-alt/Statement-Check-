from decimal import Decimal
import html
import os
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from app.exporter import export_csv
from app.models import ExportPreset, RowOrder, StatementResult, TransactionRow
from app.parser import StatementParseError, parse_statement_pdf
from app.validator import parse_amount, validate_statement

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
TEMPLATE_PATH = Path(__file__).parent / "templates" / "index.html"


def _serialize_result(result: StatementResult) -> dict[str, Any]:
    return {
        "order": result.order.value,
        "opening_balance": f"{result.opening_balance:.2f}" if result.opening_balance is not None else None,
        "closing_balance": f"{result.closing_balance:.2f}" if result.closing_balance is not None else None,
        "mismatch_count": result.mismatch_count,
        "warnings": result.warnings,
        "rows": [
            {
                "row_index": r.row_index,
                "date": r.date,
                "description": r.description,
                "debit": f"{r.debit:.2f}",
                "credit": f"{r.credit:.2f}",
                "balance": f"{r.balance:.2f}" if r.balance is not None else "",
                "page": r.page,
                "mismatch": r.mismatch,
                "mismatch_delta": f"{r.mismatch_delta:+.2f}" if r.mismatch_delta is not None else None,
                "mismatch_reason": r.mismatch_reason,
            }
            for r in result.rows
        ],
    }


def _parse_payload(data: dict[str, Any]) -> tuple[StatementResult, ExportPreset]:
    if not isinstance(data, dict):
        raise ValueError("Request body must be a JSON object.")
    raw_rows = data.get("rows", [])
    if not isinstance(raw_rows, list):
        raise ValueError("'rows' must be a list.")

    rows: list[TransactionRow] = []
    for idx, item in enumerate(raw_rows):
        if not isinstance(item, dict):
            raise ValueError("Each row must be a JSON object.")
        debit = parse_amount(item.get("debit"))
        credit = parse_amount(item.get("credit"))
        bal = parse_amount(item.get("balance"))
        rows.append(
            TransactionRow(
                row_index=int(item.get("row_index", idx)),
                date=str(item.get("date", "")).strip(),
                description=str(item.get("description", "")).strip(),
                debit=abs(debit) if debit is not None else Decimal("0.00"),
                credit=abs(credit) if credit is not None else Decimal("0.00"),
                balance=bal,
                page=int(item.get("page", 1)),
            )
        )

    order_raw = str(data.get("order", RowOrder.UNKNOWN.value))
    try:
        order = RowOrder(order_raw)
    except ValueError:
        order = RowOrder.UNKNOWN

    preset_raw = str(data.get("preset", ExportPreset.STANDARD.value))
    try:
        preset = ExportPreset(preset_raw)
    except ValueError:
        preset = ExportPreset.STANDARD

    result = validate_statement(
        rows,
        opening_balance=parse_amount(data.get("opening_balance")),
        closing_balance=parse_amount(data.get("closing_balance")),
        order=order,
    )
    return result, preset


def _safe_checkout_url(env_var: str) -> str:
    raw = os.getenv(env_var, "").strip()
    if raw.startswith("https://") or raw.startswith("http://"):
        return raw
    return ""


def _render_cta(url: str, label: str, primary: bool = False) -> str:
    base_cls = (
        "mt-6 block w-full text-center px-4 py-2.5 rounded-lg text-sm font-semibold transition"
    )
    if primary:
        color_cls = "bg-indigo-600 text-white hover:bg-indigo-500"
    else:
        color_cls = "bg-slate-900 text-white hover:bg-slate-700"

    safe_label = html.escape(label)
    if url:
        safe_url = html.escape(url, quote=True)
        return (
            f'<a href="{safe_url}" target="_blank" rel="noopener noreferrer" '
            f'class="{base_cls} {color_cls}">{safe_label}</a>'
        )
    return (
        f'<span aria-disabled="true" title="Set checkout URL env var to enable" '
        f'class="{base_cls} bg-slate-200 text-slate-500 cursor-not-allowed">'
        f'{safe_label} (Link Pending)</span>'
    )


async def health(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


async def index(request: Request) -> HTMLResponse:
    page = TEMPLATE_PATH.read_text(encoding="utf-8")
    pack_cta = _render_cta(_safe_checkout_url("PACK_CHECKOUT_URL"), "Get Priority Support", primary=True)
    pro_cta = _render_cta(_safe_checkout_url("PRO_CHECKOUT_URL"), "Become Early Backer", primary=False)
    page = page.replace("{{PACK_CTA}}", pack_cta).replace("{{PRO_CTA}}", pro_cta)
    return HTMLResponse(page)


async def api_parse(request: Request) -> JSONResponse:
    form = await request.form()
    upload = form.get("file")
    if upload is None or not getattr(upload, "filename", ""):
        return JSONResponse({"detail": "Please upload a .pdf file."}, status_code=400)
    try:
        if not upload.filename.lower().endswith(".pdf"):
            return JSONResponse({"detail": "Please upload a .pdf file."}, status_code=400)

        pdf_bytes = await upload.read()
        if len(pdf_bytes) > MAX_UPLOAD_BYTES:
            return JSONResponse({"detail": "PDF exceeds 10 MB limit."}, status_code=413)

        try:
            result = parse_statement_pdf(pdf_bytes)
        except StatementParseError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=422)

        return JSONResponse(_serialize_result(result))
    finally:
        await upload.close()


async def _parse_json_request(request: Request) -> tuple[StatementResult, ExportPreset]:
    data = await request.json()
    return _parse_payload(data)


async def api_revalidate(request: Request) -> JSONResponse:
    try:
        result, _ = await _parse_json_request(request)
    except (ValueError, TypeError, AttributeError) as exc:
        return JSONResponse({"detail": f"Invalid JSON payload: {exc}"}, status_code=400)
    return JSONResponse(_serialize_result(result))


async def api_export(request: Request) -> Response:
    try:
        result, preset = await _parse_json_request(request)
    except (ValueError, TypeError, AttributeError) as exc:
        return JSONResponse({"detail": f"Invalid JSON payload: {exc}"}, status_code=400)
    csv_text = export_csv(result, preset=preset)
    filename = f"statement-{preset.value}.csv"
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


app = Starlette(
    routes=[
        Route("/", index, methods=["GET"]),
        Route("/health", health, methods=["GET"]),
        Route("/api/parse", api_parse, methods=["POST"]),
        Route("/api/revalidate", api_revalidate, methods=["POST"]),
        Route("/api/export", api_export, methods=["POST"]),
    ]
)
