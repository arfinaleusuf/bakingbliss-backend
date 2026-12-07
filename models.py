from database import Base
from sqlalchemy import Column, String, Integer, Boolean, Float, DateTime, ForeignKey
from datetime import datetime

class Users(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index= True)
    email = Column(String, unique=True)
    img_url = Column(String, nullable=True)
    username = Column(String, unique=True)
    firstname = Column(String)
    lastname = Column(String)
    phone_number = Column(String, nullable=True)
    hash_password = Column(String)
    role = Column(String, default="customer")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.now)

class Products(Base):
    __tablename__= "products"
    id = Column(Integer, index=True, primary_key=True)
    img_url = Column(String, nullable=True)
    title = Column(String)
    description = Column(String)
    price = Column(Integer)
    total_available = Column(Integer)
    Total_Sold = Column(Integer, default=0)


class Orders(Base):
    __tablename__= "orders"

    id = Column(Integer, index=True, primary_key=True)
    product_id = Column(Integer,ForeignKey("products.id"),nullable=False)
    customer_id = Column(Integer,ForeignKey("users.id"),nullable=False)
    customer_phone = Column(String)
    quantity = Column(Integer, default=1, nullable=False)
    unit_price = Column(Integer, nullable=False)
    bill = Column(Integer, nullable=False)
    status = Column(String, default="pending", nullable=False)
    is_completed = Column(Boolean, default=False, nullable=False)
    order_at = Column(DateTime, default=datetime.now, nullable=False)

class PasswordResetOtp(Base):
    __tablename__ = "password_reset_otp"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    otp = Column(String,nullable=False)
    expires_at = Column(DateTime,nullable=False)
    is_used = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.now)


class CartItems(Base):
    __tablename__ = "cart_items"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    quantity = Column(Integer, default=1, nullable=False)
    added_at = Column(DateTime, default=datetime.now, nullable=False)


class Wishlist(Base):
    __tablename__ = "wishlist"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    added_at = Column(DateTime, default=datetime.now, nullable=False)


class Reviews(Base):
    __tablename__ = "reviews"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    rating = Column(Integer, nullable=False)
    comment = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.now, nullable=False)


class CustomOrders(Base):
    __tablename__ = "custom_orders"

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    customer_phone = Column(String, nullable=False)
    flavor = Column(String, nullable=False)
    weight_kg = Column(Float, nullable=False)
    servings = Column(Integer, nullable=True)
    message_on_cake = Column(String, nullable=True)
    theme_notes = Column(String, nullable=True)
    delivery_address = Column(String, nullable=False)
    delivery_date = Column(DateTime, nullable=False)
    quoted_price = Column(Integer, nullable=True)
    status = Column(String, default="pending", nullable=False)
    created_at = Column(DateTime, default=datetime.now, nullable=False)