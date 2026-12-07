from typing import Literal, Optional
from fastapi import APIRouter, Query
from sqlalchemy import func, or_
from dependencies import db_dependency, get_product_or_404, paginate
from models import Products, Reviews

router = APIRouter(prefix="/products", tags=["Products"])


def _attach_ratings(db, products: list[Products]) -> list[dict]:
    """Attach average rating and review count to a list of product objects."""
    if not products:
        return []
    product_ids = [p.id for p in products]
    rows = (
        db.query(
            Reviews.product_id,
            func.avg(Reviews.rating).label("avg_rating"),
            func.count(Reviews.id).label("review_count"),
        )
        .filter(Reviews.product_id.in_(product_ids))
        .group_by(Reviews.product_id)
        .all()
    )
    rating_map = {
        r.product_id: (round(float(r.avg_rating), 2), int(r.review_count))
        for r in rows
    }
    result = []
    for p in products:
        avg_rating, review_count = rating_map.get(p.id, (None, 0))
        result.append({
            "id": p.id,
            "img_url": p.img_url,
            "title": p.title,
            "description": p.description,
            "price": p.price,
            "total_available": p.total_available,
            "Total_Sold": p.Total_Sold,
            "average_rating": avg_rating,
            "review_count": review_count,
        })
    return result


@router.get("")
def list_products(
    db: db_dependency,
    page: int = Query(1, ge=1),
    limit: int = Query(12, ge=1, le=100),
    search: Optional[str] = None,
    min_price: Optional[int] = Query(None, ge=0),
    max_price: Optional[int] = Query(None, ge=0),
    in_stock: Optional[bool] = None,
    sort_by: Literal["newest", "price_asc", "price_desc", "best_selling"] = "newest",
):
    """List cakes with optional search, price filter, stock filter, sorting, and pagination."""
    query = db.query(Products)

    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(Products.title.ilike(pattern), Products.description.ilike(pattern))
        )
    if min_price is not None:
        query = query.filter(Products.price >= min_price)
    if max_price is not None:
        query = query.filter(Products.price <= max_price)
    if in_stock is True:
        query = query.filter(Products.total_available > 0)
    elif in_stock is False:
        query = query.filter(Products.total_available <= 0)

    sort_map = {
        "newest": Products.id.desc(),
        "price_asc": Products.price.asc(),
        "price_desc": Products.price.desc(),
        "best_selling": Products.Total_Sold.desc(),
    }
    query = query.order_by(sort_map[sort_by])

    items, meta = paginate(query, page, limit)
    return {
        "page": meta["page"],
        "per_page": meta["per_page"],
        "total_page": meta["total_page"],
        "total_products": meta["total"],
        "products": _attach_ratings(db, items),
    }


@router.get("/best-sellers")
def best_sellers(db: db_dependency, limit: int = Query(8, ge=1, le=50)):
    """Return top-selling cakes ordered by Total_Sold descending."""
    products = (
        db.query(Products)
        .filter(Products.total_available > 0)
        .order_by(Products.Total_Sold.desc(), Products.id.desc())
        .limit(limit)
        .all()
    )
    return {"products": _attach_ratings(db, products)}


@router.get("/{product_id}")
def get_product(db: db_dependency, product_id: int):
    """Retrieve a single cake's details and rating summary."""
    product = get_product_or_404(db, product_id)
    return _attach_ratings(db, [product])[0]
