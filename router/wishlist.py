from fastapi import APIRouter, HTTPException
from dependencies import db_dependency, get_product_or_404, user_dependency
from models import Products, Wishlist

router = APIRouter(prefix="/wishlist", tags=["Wishlist"])


@router.get("")
def get_wishlist(db: db_dependency, user: user_dependency):
    """Return all cakes saved in the authenticated user's wishlist."""
    rows = (
        db.query(Wishlist, Products)
        .join(Products, Wishlist.product_id == Products.id)
        .filter(Wishlist.user_id == user["id"])
        .order_by(Wishlist.id.desc())
        .all()
    )
    return {
        "items": [
            {
                "wishlist_id": entry.id,
                "product_id": product.id,
                "title": product.title,
                "description": product.description,
                "img_url": product.img_url,
                "price": product.price,
                "total_available": product.total_available,
                "added_at": entry.added_at.isoformat() if entry.added_at else None,
            }
            for entry, product in rows
        ]
    }


@router.post("/{product_id}", status_code=201)
def add_to_wishlist(db: db_dependency, user: user_dependency, product_id: int):
    """Save a cake to the user's wishlist (idempotent)."""
    get_product_or_404(db, product_id)
    existing = (
        db.query(Wishlist)
        .filter(Wishlist.user_id == user["id"], Wishlist.product_id == product_id)
        .first()
    )
    if existing:
        return {"message": "Product already in wishlist", "wishlist_id": existing.id}

    entry = Wishlist(user_id=user["id"], product_id=product_id)
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return {"message": "Added to wishlist", "wishlist_id": entry.id}


@router.delete("/{product_id}")
def remove_from_wishlist(db: db_dependency, user: user_dependency, product_id: int):
    """Remove a cake from the user's wishlist."""
    entry = (
        db.query(Wishlist)
        .filter(Wishlist.user_id == user["id"], Wishlist.product_id == product_id)
        .first()
    )
    if entry is None:
        raise HTTPException(status_code=404, detail="Product not found in wishlist")

    db.delete(entry)
    db.commit()
    return {"message": "Removed from wishlist"}
