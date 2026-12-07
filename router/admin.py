from typing import Literal, Optional
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from dependencies import STAFF_ROLES, db_dependency, get_product_or_404, paginate, require_roles, user_dependency
from models import CartItems, CustomOrders, Orders, Products, Reviews, Users, Wishlist
from router.custom_orders import serialize_custom_order

router = APIRouter(tags=["Admin"])

ORDER_STATUSES = Literal[
    "pending",
    "confirmed",
    "baking",
    "ready",
    "out_for_delivery",
    "delivered",
    "cancelled",
]
CUSTOM_ORDER_STATUSES = Literal[
    "pending",
    "quoted",
    "confirmed",
    "baking",
    "ready",
    "delivered",
    "cancelled",
]


class AddProductSchema(BaseModel):
    img_url: Optional[str] = None
    title: str
    description: str
    price: int = Field(gt=0)
    total_available: int = Field(ge=0)


class UpdateProductSchema(BaseModel):
    img_url: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    price: Optional[int] = Field(default=None, gt=0)
    total_available: Optional[int] = Field(default=None, ge=0)


class UpdateStockSchema(BaseModel):
    total_available: int = Field(ge=0)


class UpdateOrderStatusSchema(BaseModel):
    status: ORDER_STATUSES


class UpdateCustomOrderSchema(BaseModel):
    status: CUSTOM_ORDER_STATUSES
    quoted_price: Optional[int] = Field(default=None, gt=0)


class UpdateUserRoleSchema(BaseModel):
    role: Literal["customer", "manager", "admin"]


class UpdateUserStatusSchema(BaseModel):
    is_active: bool


@router.post("/admin/add_product")
def add_product(db: db_dependency, user: user_dependency, new_product: AddProductSchema):
    """Add a new cake product (admin or manager)."""
    require_roles(user, *STAFF_ROLES)
    product_model = Products(**new_product.model_dump())
    db.add(product_model)
    db.commit()
    db.refresh(product_model)
    return JSONResponse(
        status_code=201,
        content={"message": "Product Added Successfully", "product_id": product_model.id},
    )


@router.put("/product/update/{product_id}")
def update_product(
    db: db_dependency,
    user: user_dependency,
    update_payload: UpdateProductSchema,
    product_id: int,
):
    """Update fields of an existing cake product (admin or manager)."""
    require_roles(user, *STAFF_ROLES)
    product = get_product_or_404(db, product_id)

    updated_fields = update_payload.model_dump(exclude_unset=True)
    for key, value in updated_fields.items():
        setattr(product, key, value)
    db.commit()
    return JSONResponse(status_code=200, content={"message": "Product updated successfully"})


@router.patch("/admin/product/{product_id}/stock")
def update_product_stock(
    db: db_dependency,
    user: user_dependency,
    product_id: int,
    payload: UpdateStockSchema,
):
    """Update available stock quantity for a cake (admin or manager)."""
    require_roles(user, *STAFF_ROLES)
    product = get_product_or_404(db, product_id)
    product.total_available = payload.total_available
    db.commit()
    return {"message": "Stock updated successfully", "total_available": product.total_available}


@router.delete("/admin/product/{product_id}")
def delete_product(db: db_dependency, user: user_dependency, product_id: int):
    """Delete a cake product if it has no existing orders (admin or manager)."""
    require_roles(user, *STAFF_ROLES)
    product = get_product_or_404(db, product_id)

    has_orders = db.query(Orders).filter(Orders.product_id == product_id).first()
    if has_orders:
        raise HTTPException(
            status_code=409,
            detail="Cannot delete product with existing orders; set stock to 0 instead",
        )

    db.query(CartItems).filter(CartItems.product_id == product_id).delete()
    db.query(Wishlist).filter(Wishlist.product_id == product_id).delete()
    db.query(Reviews).filter(Reviews.product_id == product_id).delete()
    db.delete(product)
    db.commit()
    return {"message": "Product deleted successfully"}


@router.get("/admin/all_order/{page}")
def all_order(db: db_dependency, user: user_dependency, page: int):
    """List pending/incomplete orders paginated (admin or manager)."""
    require_roles(user, *STAFF_ROLES)
    query = db.query(Orders).filter(Orders.is_completed == False).order_by(Orders.id.asc())
    orders, meta = paginate(query, page, limit=10)
    return {
        "page": meta["page"],
        "per_page": meta["per_page"],
        "total_page": meta["total_page"],
        "total_order": meta["total"],
        "orders": orders,
    }


@router.get("/admin/orders")
def list_admin_orders(
    db: db_dependency,
    user: user_dependency,
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=100),
    status: Optional[str] = None,
    is_completed: Optional[bool] = None,
    customer_id: Optional[int] = None,
):
    """List orders with status, completion, and customer filters (admin or manager)."""
    require_roles(user, *STAFF_ROLES)
    query = db.query(Orders)
    if status is not None:
        query = query.filter(Orders.status == status)
    if is_completed is not None:
        query = query.filter(Orders.is_completed == is_completed)
    if customer_id is not None:
        query = query.filter(Orders.customer_id == customer_id)

    query = query.order_by(Orders.id.desc())
    orders, meta = paginate(query, page, limit)
    return {
        "page": meta["page"],
        "per_page": meta["per_page"],
        "total_page": meta["total_page"],
        "total_orders": meta["total"],
        "orders": orders,
    }


@router.put("/admin/orders/{order_id}/status")
def update_order_status(
    db: db_dependency,
    user: user_dependency,
    order_id: int,
    payload: UpdateOrderStatusSchema,
):
    """Advance or cancel a customer order and sync completion/inventory state."""
    require_roles(user, *STAFF_ROLES)
    order = db.query(Orders).filter(Orders.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status in ("delivered", "cancelled"):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot change status of an order that is already '{order.status}'",
        )

    if payload.status == "cancelled":
        product = db.query(Products).filter(Products.id == order.product_id).first()
        if product:
            product.total_available += order.quantity
            product.Total_Sold = max(0, (product.Total_Sold or 0) - order.quantity)
        order.is_completed = False
    elif payload.status == "delivered":
        order.is_completed = True
    else:
        order.is_completed = False

    order.status = payload.status
    db.commit()
    return {
        "message": "Order status updated successfully",
        "order_id": order.id,
        "status": order.status,
        "is_completed": order.is_completed,
    }


@router.get("/admin/custom-orders")
def list_admin_custom_orders(
    db: db_dependency,
    user: user_dependency,
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=100),
    status: Optional[str] = None,
):
    """List custom cake requests for bakery staff (admin or manager)."""
    require_roles(user, *STAFF_ROLES)
    query = db.query(CustomOrders)
    if status:
        query = query.filter(CustomOrders.status == status)
    query = query.order_by(CustomOrders.id.desc())

    items, meta = paginate(query, page, limit)
    return {
        "page": meta["page"],
        "per_page": meta["per_page"],
        "total_page": meta["total_page"],
        "total_custom_orders": meta["total"],
        "custom_orders": [serialize_custom_order(item) for item in items],
    }


@router.put("/admin/custom-orders/{custom_order_id}")
def update_custom_order(
    db: db_dependency,
    user: user_dependency,
    custom_order_id: int,
    payload: UpdateCustomOrderSchema,
):
    """Update status and optional quoted price for a custom cake order (admin or manager)."""
    require_roles(user, *STAFF_ROLES)
    custom_order = db.query(CustomOrders).filter(CustomOrders.id == custom_order_id).first()
    if custom_order is None:
        raise HTTPException(status_code=404, detail="Custom order not found")

    custom_order.status = payload.status
    if payload.quoted_price is not None:
        custom_order.quoted_price = payload.quoted_price
    db.commit()
    db.refresh(custom_order)
    return {
        "message": "Custom order updated successfully",
        "custom_order": serialize_custom_order(custom_order),
    }


@router.put("/admin/add-manager")
def add_manager(db: db_dependency, user: user_dependency, id: int):
    """Promote a user to the manager role (admin only)."""
    require_roles(user, "admin")
    manager = db.query(Users).filter(Users.id == id).first()
    if manager is None:
        raise HTTPException(status_code=404, detail="user not found")
    manager.role = "manager"

    db.commit()
    return JSONResponse(status_code=200, content={"message": "User saved as manager"})


@router.get("/admin/users")
def list_users(
    db: db_dependency,
    user: user_dependency,
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=100),
    role: Optional[str] = None,
    search: Optional[str] = None,
):
    """List users with optional role and search filters (admin only)."""
    require_roles(user, "admin")
    query = db.query(Users)
    if role:
        query = query.filter(Users.role == role)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Users.username.ilike(pattern),
                Users.email.ilike(pattern),
                Users.firstname.ilike(pattern),
                Users.lastname.ilike(pattern),
            )
        )
    query = query.order_by(Users.id.asc())
    users, meta = paginate(query, page, limit)
    return {
        "page": meta["page"],
        "per_page": meta["per_page"],
        "total_page": meta["total_page"],
        "total_users": meta["total"],
        "users": [
            {
                "id": u.id,
                "username": u.username,
                "email": u.email,
                "firstname": u.firstname,
                "lastname": u.lastname,
                "phone_number": u.phone_number,
                "role": u.role,
                "is_active": u.is_active,
                "created_at": u.created_at.isoformat() if u.created_at else None,
            }
            for u in users
        ],
    }


@router.put("/admin/users/{user_id}/role")
def update_user_role(
    db: db_dependency,
    user: user_dependency,
    user_id: int,
    payload: UpdateUserRoleSchema,
):
    """Change a user's role (admin only)."""
    require_roles(user, "admin")
    target = db.query(Users).filter(Users.id == user_id).first()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    target.role = payload.role
    db.commit()
    return {"message": "User role updated successfully", "user_id": target.id, "role": target.role}


@router.put("/admin/users/{user_id}/status")
def update_user_status(
    db: db_dependency,
    user: user_dependency,
    user_id: int,
    payload: UpdateUserStatusSchema,
):
    """Activate or deactivate a user account (admin only)."""
    require_roles(user, "admin")
    target = db.query(Users).filter(Users.id == user_id).first()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    target.is_active = payload.is_active
    db.commit()
    return {
        "message": "User status updated successfully",
        "user_id": target.id,
        "is_active": target.is_active,
    }


@router.get("/admin/dashboard")
def admin_dashboard(db: db_dependency, user: user_dependency):
    """Return cake shop operational metrics and top-selling products (admin or manager)."""
    require_roles(user, *STAFF_ROLES)

    total_revenue = (
        db.query(func.coalesce(func.sum(Orders.bill), 0))
        .filter(Orders.status != "cancelled")
        .scalar()
    )
    total_orders = db.query(Orders).count()
    pending_orders = db.query(Orders).filter(Orders.status == "pending").count()
    completed_orders = db.query(Orders).filter(Orders.is_completed == True).count()
    cancelled_orders = db.query(Orders).filter(Orders.status == "cancelled").count()
    total_products = db.query(Products).count()
    low_stock_products = db.query(Products).filter(Products.total_available <= 5).count()
    total_customers = db.query(Users).filter(Users.role == "customer").count()
    pending_custom_orders = (
        db.query(CustomOrders).filter(CustomOrders.status == "pending").count()
    )
    top_selling = (
        db.query(Products)
        .order_by(Products.Total_Sold.desc(), Products.id.asc())
        .limit(5)
        .all()
    )

    return {
        "total_revenue": int(total_revenue or 0),
        "total_orders": total_orders,
        "pending_orders": pending_orders,
        "completed_orders": completed_orders,
        "cancelled_orders": cancelled_orders,
        "total_products": total_products,
        "low_stock_products": low_stock_products,
        "total_customers": total_customers,
        "pending_custom_orders": pending_custom_orders,
        "top_selling_products": [
            {
                "id": p.id,
                "title": p.title,
                "price": p.price,
                "total_available": p.total_available,
                "Total_Sold": p.Total_Sold,
            }
            for p in top_selling
        ],
    }