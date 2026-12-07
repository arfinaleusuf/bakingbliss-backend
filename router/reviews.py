from typing import Optional
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func
from dependencies import STAFF_ROLES, db_dependency, get_product_or_404, paginate, user_dependency
from models import Reviews, Users

router = APIRouter(tags=["Reviews"])


class ReviewRequest(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: Optional[str] = None


@router.get("/products/{product_id}/reviews")
def list_product_reviews(
    db: db_dependency,
    product_id: int,
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=100),
):
    """List paginated customer reviews and average rating for a cake."""
    get_product_or_404(db, product_id)

    summary = (
        db.query(func.avg(Reviews.rating), func.count(Reviews.id))
        .filter(Reviews.product_id == product_id)
        .first()
    )
    avg_rating = round(float(summary[0]), 2) if summary and summary[0] is not None else None
    total_reviews = int(summary[1]) if summary else 0

    query = (
        db.query(Reviews, Users)
        .join(Users, Reviews.user_id == Users.id)
        .filter(Reviews.product_id == product_id)
        .order_by(Reviews.id.desc())
    )
    rows, meta = paginate(query, page, limit)

    return {
        "product_id": product_id,
        "average_rating": avg_rating,
        "total_reviews": total_reviews,
        "page": meta["page"],
        "per_page": meta["per_page"],
        "total_page": meta["total_page"],
        "reviews": [
            {
                "id": review.id,
                "user_id": review.user_id,
                "username": reviewer.username,
                "rating": review.rating,
                "comment": review.comment,
                "created_at": review.created_at.isoformat() if review.created_at else None,
            }
            for review, reviewer in rows
        ],
    }


@router.post("/products/{product_id}/reviews", status_code=201)
def add_review(
    db: db_dependency,
    user: user_dependency,
    product_id: int,
    payload: ReviewRequest,
):
    """Create a review for a cake (one review per user per cake)."""
    get_product_or_404(db, product_id)

    existing = (
        db.query(Reviews)
        .filter(Reviews.product_id == product_id, Reviews.user_id == user["id"])
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="You have already reviewed this product")

    review = Reviews(
        product_id=product_id,
        user_id=user["id"],
        rating=payload.rating,
        comment=payload.comment,
    )
    db.add(review)
    db.commit()
    db.refresh(review)
    return {"message": "Review added successfully", "review_id": review.id}


@router.put("/reviews/{review_id}")
def update_review(
    db: db_dependency,
    user: user_dependency,
    review_id: int,
    payload: ReviewRequest,
):
    """Update an existing review owned by the authenticated user."""
    review = db.query(Reviews).filter(Reviews.id == review_id).first()
    if review is None:
        raise HTTPException(status_code=404, detail="Review not found")
    if review.user_id != user["id"]:
        raise HTTPException(status_code=403, detail="Not authorized to update this review")

    review.rating = payload.rating
    review.comment = payload.comment
    db.commit()
    return {"message": "Review updated successfully"}


@router.delete("/reviews/{review_id}")
def delete_review(db: db_dependency, user: user_dependency, review_id: int):
    """Delete a review if owned by the caller or if the caller is staff."""
    review = db.query(Reviews).filter(Reviews.id == review_id).first()
    if review is None:
        raise HTTPException(status_code=404, detail="Review not found")
    if review.user_id != user["id"] and user.get("role") not in STAFF_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to delete this review")

    db.delete(review)
    db.commit()
    return {"message": "Review deleted successfully"}
