from __future__ import annotations

import logging
import re
from pathlib import PurePath

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import get_db
from app.extraction.client import AnthropicExtractionClient, ExtractionClient, ExtractionError
from app.extraction.pdf import PdfRejected, looks_like_pdf, preflight
from app.extraction.service import build_values, parse_raw
from app.extraction.validators import ORDER_FIELDS
from app.models import Order, User
from app.orders_service import FieldValidationError, apply_fields
from app.schemas import OrderCreate, OrderOut, OrderUpdate
from app.security import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/orders", tags=["orders"])


def _invalid(exc: FieldValidationError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail={"message": "Some fields are invalid", "issues": exc.issues},
    )


def _get_order_or_404(db: Session, order_id: int, user: User) -> Order:
    # Scoped by owner: another user's order is indistinguishable from a missing one.
    order = db.scalar(select(Order).where(Order.id == order_id, Order.owner_id == user.id))
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    return order


@router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def create_order(
    payload: OrderCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Order:
    order = Order(owner_id=user.id, issues=[])
    values = payload.model_dump()
    try:
        apply_fields(order, {f: values.get(f) for f in ORDER_FIELDS}, source="human")
    except FieldValidationError as exc:
        raise _invalid(exc) from None
    db.add(order)
    db.commit()
    logger.info("order created id=%s status=%s", order.id, order.status)
    return order


def get_extraction_client(request: Request) -> ExtractionClient:
    """The configured extraction client. Without an API key only upload is unavailable."""
    client = getattr(request.app.state, "extraction_client", None)
    if client is not None:
        return client
    settings: Settings = request.app.state.settings
    if not settings.anthropic_api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PDF extraction is unavailable: ANTHROPIC_API_KEY is not configured on the server. "
            "All other endpoints work.",
        )
    client = AnthropicExtractionClient(
        api_key=settings.anthropic_api_key,
        model=settings.anthropic_model,
        timeout_seconds=settings.anthropic_timeout_seconds,
    )
    request.app.state.extraction_client = client
    return client


def _safe_filename(name: str | None) -> str | None:
    if not name:
        return None
    base = PurePath(name.replace("\\", "/")).name
    base = re.sub(r"[\x00-\x1f\x7f]", "", base).strip()
    return base[:255] or None


def _field_summary(order: Order) -> str:
    """Per-field status for logs, without values (no PHI)."""
    parts = []
    for field in ORDER_FIELDS:
        codes = [i["code"] for i in order.issues if i["field"] == field]
        parts.append(f"{field}={'+'.join(codes) or 'ok'}")
    return " ".join(parts)


@router.post("/upload", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def upload_order(
    request: Request,
    file: UploadFile = File(..., description="The order PDF"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    client: ExtractionClient = Depends(get_extraction_client),
) -> Order:
    """Upload an order PDF; extract, validate and save the fields as a new order."""
    settings: Settings = request.app.state.settings
    max_bytes = settings.max_upload_mb * 1024 * 1024
    data = file.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File is larger than {settings.max_upload_mb} MB",
        )
    if not looks_like_pdf(data):
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="File is not a PDF")
    try:
        pdf_info = preflight(data, max_pages=settings.max_pages)
    except PdfRejected as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=exc.reason) from None

    try:
        raw = parse_raw(client.extract(data))
    except ExtractionError as exc:
        logger.warning("extraction failed reason=%s pages=%s", exc.reason, pdf_info.page_count)
        raise HTTPException(status_code=exc.status_code, detail=f"Extraction failed: {exc.reason}") from None
    except Exception as exc:  # never let an unexpected client error leak details
        logger.error("extraction failed unexpectedly error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Extraction failed") from None

    values, extraction_issues = build_values(raw, pdf_info)
    order = Order(
        owner_id=user.id,
        issues=[],
        source_filename=_safe_filename(file.filename),
        page_count=pdf_info.page_count,
        extraction_notes=raw.notes,
    )
    apply_fields(order, values, source="extraction", extra_issues=extraction_issues)
    db.add(order)
    db.commit()
    logger.info(
        "order extracted id=%s pages=%s text_layer=%s status=%s %s",
        order.id,
        pdf_info.page_count,
        pdf_info.has_text_layer,
        order.status,
        _field_summary(order),
    )
    return order


@router.get("", response_model=list[OrderOut])
def list_orders(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[Order]:
    stmt = (
        select(Order)
        .where(Order.owner_id == user.id)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(db.scalars(stmt))


@router.get("/{order_id}", response_model=OrderOut)
def get_order(
    order_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Order:
    return _get_order_or_404(db, order_id, user)


@router.patch("/{order_id}", response_model=OrderOut)
def update_order(
    order_id: int,
    payload: OrderUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Order:
    order = _get_order_or_404(db, order_id, user)
    values = payload.model_dump(exclude_unset=True, exclude={"confirm_warnings"})
    try:
        apply_fields(order, values, source="human", confirm=payload.confirm_warnings)
    except FieldValidationError as exc:
        raise _invalid(exc) from None
    db.commit()
    logger.info("order updated id=%s status=%s", order.id, order.status)
    return order


@router.delete("/{order_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_order(
    order_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    order = _get_order_or_404(db, order_id, user)
    db.delete(order)
    db.commit()
    logger.info("order deleted id=%s", order_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
