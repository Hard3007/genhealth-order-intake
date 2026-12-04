from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Order, User
from app.extraction.validators import ORDER_FIELDS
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
