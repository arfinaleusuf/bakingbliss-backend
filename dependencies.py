from typing import Annotated
from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from models import Products
from router.auth import get_current_user

db_dependency = Annotated[Session, Depends(get_db)]
user_dependency = Annotated[dict, Depends(get_current_user)]

STAFF_ROLES = ("admin", "manager")


def require_roles(user: dict, *allowed_roles: str):
    """Ensure the authenticated user has one of the allowed roles."""
    if user is None or user.get("role") not in allowed_roles:
        raise HTTPException(status_code=403, detail="Insufficient permissions")


def paginate(query, page: int, limit: int = 10):
    """Validate pagination arguments and return items plus pagination metadata."""
    if page < 1:
        raise HTTPException(status_code=400, detail="Page must be greater than 0")
    if limit < 1 or limit > 100:
        raise HTTPException(status_code=400, detail="Limit must be between 1 and 100")

    total = query.count()
    skip = (page - 1) * limit
    items = query.offset(skip).limit(limit).all()
    total_page = (total + limit - 1) // limit
    return items, {
        "page": page,
        "per_page": limit,
        "total_page": total_page,
        "total": total,
    }


def get_product_or_404(db: Session, product_id: int) -> Products:
    """Fetch a product by ID or raise a 404 HTTPException."""
    product = db.query(Products).filter(Products.id == product_id).first()
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return product
