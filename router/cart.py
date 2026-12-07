from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from dependencies import db_dependency, get_product_or_404, user_dependency
from models import CartItems, Products

router = APIRouter(prefix="/cart", tags=["Cart"])


class AddToCartRequest(BaseModel):
    product_id: int
    quantity: int = Field(default=1, gt=0)


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(gt=0)


@router.get("")
def get_cart(db: db_dependency, user: user_dependency):
    """Return the authenticated user's shopping cart and calculated totals."""
    rows = (
        db.query(CartItems, Products)
        .join(Products, CartItems.product_id == Products.id)
        .filter(CartItems.user_id == user["id"])
        .order_by(CartItems.id.asc())
        .all()
    )

    items = []
    total_bill = 0
    total_items = 0
    for cart_item, product in rows:
        subtotal = product.price * cart_item.quantity
        total_bill += subtotal
        total_items += cart_item.quantity
        items.append({
            "cart_item_id": cart_item.id,
            "product_id": product.id,
            "title": product.title,
            "img_url": product.img_url,
            "unit_price": product.price,
            "quantity": cart_item.quantity,
            "subtotal": subtotal,
            "available_stock": product.total_available,
        })

    return {
        "items": items,
        "total_items": total_items,
        "total_bill": total_bill,
    }


@router.post("", status_code=201)
def add_to_cart(db: db_dependency, user: user_dependency, payload: AddToCartRequest):
    """Add a cake to the user's cart or increment its quantity if already present."""
    product = get_product_or_404(db, payload.product_id)

    existing = (
        db.query(CartItems)
        .filter(CartItems.user_id == user["id"], CartItems.product_id == payload.product_id)
        .first()
    )
    new_quantity = payload.quantity + (existing.quantity if existing else 0)
    if new_quantity > product.total_available:
        raise HTTPException(
            status_code=400,
            detail=f"Only {product.total_available} unit(s) available in stock",
        )

    if existing:
        existing.quantity = new_quantity
        db.commit()
        db.refresh(existing)
        return {"message": "Cart updated", "cart_item_id": existing.id, "quantity": existing.quantity}

    item = CartItems(
        user_id=user["id"],
        product_id=payload.product_id,
        quantity=payload.quantity,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"message": "Added to cart", "cart_item_id": item.id, "quantity": item.quantity}


@router.put("/{cart_item_id}")
def update_cart_item(
    db: db_dependency,
    user: user_dependency,
    cart_item_id: int,
    payload: UpdateCartItemRequest,
):
    """Update the quantity of a specific cart item."""
    item = (
        db.query(CartItems)
        .filter(CartItems.id == cart_item_id, CartItems.user_id == user["id"])
        .first()
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Cart item not found")

    product = get_product_or_404(db, item.product_id)
    if payload.quantity > product.total_available:
        raise HTTPException(
            status_code=400,
            detail=f"Only {product.total_available} unit(s) available in stock",
        )

    item.quantity = payload.quantity
    db.commit()
    return {"message": "Cart item updated", "cart_item_id": item.id, "quantity": item.quantity}


@router.delete("/{cart_item_id}")
def remove_cart_item(db: db_dependency, user: user_dependency, cart_item_id: int):
    """Remove a single item from the user's cart."""
    item = (
        db.query(CartItems)
        .filter(CartItems.id == cart_item_id, CartItems.user_id == user["id"])
        .first()
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Cart item not found")

    db.delete(item)
    db.commit()
    return {"message": "Item removed from cart"}


@router.delete("")
def clear_cart(db: db_dependency, user: user_dependency):
    """Remove all items from the authenticated user's cart."""
    db.query(CartItems).filter(CartItems.user_id == user["id"]).delete()
    db.commit()
    return {"message": "Cart cleared"}
