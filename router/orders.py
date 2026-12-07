from typing import Optional
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from dependencies import STAFF_ROLES, db_dependency, get_product_or_404, paginate, user_dependency
from models import CartItems, Orders, Products, Users

router = APIRouter(prefix="/orders", tags=["Orders"])


class PlaceOrderRequest(BaseModel):
    product_id: int
    quantity: int = Field(default=1, gt=0)
    customer_phone: Optional[str] = None


class CheckoutRequest(BaseModel):
    customer_phone: Optional[str] = None


def _resolve_customer_phone(db, user_id: int, provided_phone: Optional[str]) -> str:
    """Use the provided phone number or fall back to the user's saved phone number."""
    if provided_phone and provided_phone.strip():
        return provided_phone.strip()
    user_record = db.query(Users).filter(Users.id == user_id).first()
    if user_record and user_record.phone_number:
        return user_record.phone_number
    raise HTTPException(status_code=400, detail="Customer phone number is required")


def _create_order_for_product(
    db,
    customer_id: int,
    product: Products,
    quantity: int,
    customer_phone: str,
) -> Orders:
    """Validate stock, update product inventory counters, and create an order row."""
    if product.total_available < quantity:
        raise HTTPException(
            status_code=400,
            detail=f"Insufficient stock for '{product.title}'. Available: {product.total_available}",
        )

    product.total_available -= quantity
    product.Total_Sold = (product.Total_Sold or 0) + quantity

    order = Orders(
        product_id=product.id,
        customer_id=customer_id,
        customer_phone=customer_phone,
        quantity=quantity,
        unit_price=product.price,
        bill=product.price * quantity,
        status="pending",
        is_completed=False,
    )
    db.add(order)
    return order


def _serialize_order(order: Orders, product: Optional[Products] = None) -> dict:
    """Format an order record with optional product summary fields."""
    return {
        "id": order.id,
        "product_id": order.product_id,
        "product_title": product.title if product else None,
        "product_img_url": product.img_url if product else None,
        "customer_id": order.customer_id,
        "customer_phone": order.customer_phone,
        "quantity": order.quantity,
        "unit_price": order.unit_price,
        "bill": order.bill,
        "status": order.status,
        "is_completed": order.is_completed,
        "order_at": order.order_at.isoformat() if order.order_at else None,
    }


@router.post("", status_code=201)
def place_order(db: db_dependency, user: user_dependency, payload: PlaceOrderRequest):
    """Place an immediate order for a single cake."""
    phone = _resolve_customer_phone(db, user["id"], payload.customer_phone)
    product = get_product_or_404(db, payload.product_id)
    order = _create_order_for_product(db, user["id"], product, payload.quantity, phone)

    db.commit()
    db.refresh(order)
    return {
        "message": "Order placed successfully",
        "order": _serialize_order(order, product),
    }


@router.post("/checkout", status_code=201)
def checkout_cart(
    db: db_dependency,
    user: user_dependency,
    payload: Optional[CheckoutRequest] = None,
):
    """Convert all items in the authenticated user's cart into orders."""
    cart_rows = (
        db.query(CartItems, Products)
        .join(Products, CartItems.product_id == Products.id)
        .filter(CartItems.user_id == user["id"])
        .all()
    )
    if not cart_rows:
        raise HTTPException(status_code=400, detail="Your cart is empty")

    phone = _resolve_customer_phone(
        db, user["id"], payload.customer_phone if payload else None
    )

    created_orders = []
    total_bill = 0
    for cart_item, product in cart_rows:
        order = _create_order_for_product(
            db, user["id"], product, cart_item.quantity, phone
        )
        created_orders.append((order, product))
        total_bill += order.bill

    db.query(CartItems).filter(CartItems.user_id == user["id"]).delete()
    db.commit()

    serialized = []
    for order, product in created_orders:
        db.refresh(order)
        serialized.append(_serialize_order(order, product))

    return {
        "message": "Checkout completed successfully",
        "total_bill": total_bill,
        "orders": serialized,
    }


@router.get("/my")
def get_my_orders(
    db: db_dependency,
    user: user_dependency,
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=100),
    status: Optional[str] = None,
):
    """List the authenticated customer's own orders."""
    query = (
        db.query(Orders, Products)
        .join(Products, Orders.product_id == Products.id)
        .filter(Orders.customer_id == user["id"])
    )
    if status:
        query = query.filter(Orders.status == status)

    query = query.order_by(Orders.id.desc())
    rows, meta = paginate(query, page, limit)

    return {
        "page": meta["page"],
        "per_page": meta["per_page"],
        "total_page": meta["total_page"],
        "total_orders": meta["total"],
        "orders": [_serialize_order(order, product) for order, product in rows],
    }


@router.get("/{order_id}")
def get_order_detail(db: db_dependency, user: user_dependency, order_id: int):
    """Fetch a single order if owned by the caller or if the caller is staff."""
    row = (
        db.query(Orders, Products)
        .join(Products, Orders.product_id == Products.id)
        .filter(Orders.id == order_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Order not found")

    order, product = row
    if order.customer_id != user["id"] and user.get("role") not in STAFF_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to view this order")

    return _serialize_order(order, product)


@router.put("/{order_id}/cancel")
def cancel_order(db: db_dependency, user: user_dependency, order_id: int):
    """Cancel a pending customer order and restore product stock."""
    order = db.query(Orders).filter(Orders.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.customer_id != user["id"] and user.get("role") not in STAFF_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to cancel this order")

    if order.status != "pending":
        raise HTTPException(
            status_code=400,
            detail=f"Only pending orders can be cancelled (current status: {order.status})",
        )

    product = db.query(Products).filter(Products.id == order.product_id).first()
    if product:
        product.total_available += order.quantity
        product.Total_Sold = max(0, (product.Total_Sold or 0) - order.quantity)

    order.status = "cancelled"
    order.is_completed = False
    db.commit()
    return {"message": "Order cancelled successfully", "order_id": order.id}
