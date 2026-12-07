from datetime import datetime
from typing import Optional
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from dependencies import STAFF_ROLES, db_dependency, paginate, user_dependency
from models import CustomOrders, Users

router = APIRouter(prefix="/custom-orders", tags=["Custom Orders"])


class CreateCustomOrderRequest(BaseModel):
    flavor: str
    weight_kg: float = Field(gt=0)
    servings: Optional[int] = Field(default=None, gt=0)
    message_on_cake: Optional[str] = None
    theme_notes: Optional[str] = None
    delivery_address: str
    delivery_date: datetime
    customer_phone: Optional[str] = None


def serialize_custom_order(order: CustomOrders) -> dict:
    """Serialize a CustomOrders model instance to a JSON-friendly dict."""
    return {
        "id": order.id,
        "customer_id": order.customer_id,
        "customer_phone": order.customer_phone,
        "flavor": order.flavor,
        "weight_kg": order.weight_kg,
        "servings": order.servings,
        "message_on_cake": order.message_on_cake,
        "theme_notes": order.theme_notes,
        "delivery_address": order.delivery_address,
        "delivery_date": order.delivery_date.isoformat() if order.delivery_date else None,
        "quoted_price": order.quoted_price,
        "status": order.status,
        "created_at": order.created_at.isoformat() if order.created_at else None,
    }


@router.post("", status_code=201)
def create_custom_order(
    db: db_dependency,
    user: user_dependency,
    payload: CreateCustomOrderRequest,
):
    """Submit a bespoke/custom cake order request."""
    delivery_dt = payload.delivery_date.replace(tzinfo=None)
    if delivery_dt <= datetime.now():
        raise HTTPException(status_code=400, detail="Delivery date must be in the future")

    phone = payload.customer_phone.strip() if payload.customer_phone else None
    if not phone:
        user_record = db.query(Users).filter(Users.id == user["id"]).first()
        phone = user_record.phone_number if user_record else None
    if not phone:
        raise HTTPException(status_code=400, detail="Customer phone number is required")

    custom_order = CustomOrders(
        customer_id=user["id"],
        customer_phone=phone,
        flavor=payload.flavor,
        weight_kg=payload.weight_kg,
        servings=payload.servings,
        message_on_cake=payload.message_on_cake,
        theme_notes=payload.theme_notes,
        delivery_address=payload.delivery_address,
        delivery_date=delivery_dt,
        status="pending",
    )
    db.add(custom_order)
    db.commit()
    db.refresh(custom_order)
    return {
        "message": "Custom cake order submitted successfully",
        "custom_order": serialize_custom_order(custom_order),
    }


@router.get("/my")
def get_my_custom_orders(
    db: db_dependency,
    user: user_dependency,
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=100),
):
    """List custom cake requests submitted by the authenticated customer."""
    query = (
        db.query(CustomOrders)
        .filter(CustomOrders.customer_id == user["id"])
        .order_by(CustomOrders.id.desc())
    )
    items, meta = paginate(query, page, limit)
    return {
        "page": meta["page"],
        "per_page": meta["per_page"],
        "total_page": meta["total_page"],
        "total_custom_orders": meta["total"],
        "custom_orders": [serialize_custom_order(item) for item in items],
    }


@router.get("/{custom_order_id}")
def get_custom_order(
    db: db_dependency,
    user: user_dependency,
    custom_order_id: int,
):
    """Retrieve details of a custom cake order (owner or staff only)."""
    order = db.query(CustomOrders).filter(CustomOrders.id == custom_order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Custom order not found")
    if order.customer_id != user["id"] and user.get("role") not in STAFF_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to view this custom order")
    return serialize_custom_order(order)


@router.put("/{custom_order_id}/cancel")
def cancel_custom_order(
    db: db_dependency,
    user: user_dependency,
    custom_order_id: int,
):
    """Cancel a custom cake request while it is still pending or quoted."""
    order = db.query(CustomOrders).filter(CustomOrders.id == custom_order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Custom order not found")
    if order.customer_id != user["id"] and user.get("role") not in STAFF_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to cancel this custom order")
    if order.status not in ("pending", "quoted"):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot cancel custom order with status '{order.status}'",
        )

    order.status = "cancelled"
    db.commit()
    return {"message": "Custom order cancelled successfully"}
