from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import models
from database import engine, get_db
from dependencies import db_dependency
from models import Products
from router import admin, auth, cart, custom_orders, orders, products, reviews, wishlist

app = FastAPI(title="Baking Bliss Cake Shop API")

origins = ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

models.Base.metadata.create_all(bind=engine)

app.include_router(auth.router)
app.include_router(products.router)
app.include_router(cart.router)
app.include_router(orders.router)
app.include_router(reviews.router)
app.include_router(wishlist.router)
app.include_router(custom_orders.router)
app.include_router(admin.router)


@app.get("/", tags=["Health"])
def root():
    return {"message": "Welcome to Baking Bliss Cake Shop API"}


@app.get("/health", tags=["Health"])
def health_check():
    return {"status": "ok"}


@app.get("/feature", tags=["Products"])
def feature_product(db: db_dependency):
    return db.query(Products).all()