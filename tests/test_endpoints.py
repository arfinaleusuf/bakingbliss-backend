import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

TEST_DB_PATH = ROOT_DIR / "test_bakingbliss.db"
if TEST_DB_PATH.exists():
    TEST_DB_PATH.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ.setdefault("MY_SECRET_KEY", "test-secret-key-for-pytest-suite")

from database import Base, engine  # noqa: E402
from main import app  # noqa: E402


@pytest.fixture(autouse=True)
def reset_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def register_and_login(client: TestClient, username: str, email: str, is_admin: bool = False):
    endpoint = "/createadmin" if is_admin else "/createuser"
    resp = client.post(
        endpoint,
        json={
            "email": email,
            "username": username,
            "firstname": "Test",
            "lastname": "User",
            "password": "Password123!",
            "phone_number": "01700000000",
        },
    )
    assert resp.status_code == 201, resp.text
    login = client.post("/login", data={"username": username, "password": "Password123!"})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def create_cake(client: TestClient, admin_headers: dict, title="Chocolate Fudge Cake", price=1200, stock=10):
    resp = client.post(
        "/admin/add_product",
        headers=admin_headers,
        json={
            "img_url": "https://example.com/cake.jpg",
            "title": title,
            "description": "Rich layered chocolate cake",
            "price": price,
            "total_available": stock,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["product_id"]


def test_health_and_auth_flows(client):
    assert client.get("/health").status_code == 200
    assert client.get("/").status_code == 200

    cust_headers = register_and_login(client, "alice", "alice@example.com")
    # Duplicate username/email rejected cleanly
    dup = client.post(
        "/createuser",
        json={
            "email": "alice@example.com",
            "username": "alice2",
            "firstname": "Alice",
            "lastname": "Smith",
            "password": "Password123!",
            "phone_number": "01711111111",
        },
    )
    assert dup.status_code == 400

    me = client.get("/user", headers=cust_headers)
    assert me.status_code == 200
    user_id = me.json()["id"]

    # Update own profile succeeds
    upd = client.put(f"/update_user/{user_id}", headers=cust_headers, json={"firstname": "Alicia"})
    assert upd.status_code == 200

    # Other customer cannot update Alice's profile
    other_headers = register_and_login(client, "bob", "bob@example.com")
    forbidden = client.put(f"/update_user/{user_id}", headers=other_headers, json={"firstname": "Hack"})
    assert forbidden.status_code == 403

    # Password change works
    pw = client.put(
        "/passwordChange",
        headers=cust_headers,
        json={"current_password": "Password123!", "new_password": "NewPassword123!"},
    )
    assert pw.status_code == 200
    relogin = client.post("/login", data={"username": "alice", "password": "NewPassword123!"})
    assert relogin.status_code == 200


def test_products_catalog_and_admin_management(client):
    admin_headers = register_and_login(client, "admin1", "admin1@example.com", is_admin=True)
    cust_headers = register_and_login(client, "cust1", "cust1@example.com")

    # Customer cannot add products
    denied = client.post(
        "/admin/add_product",
        headers=cust_headers,
        json={"img_url": "x", "title": "Nope", "description": "Nope", "price": 500, "total_available": 5},
    )
    assert denied.status_code == 403

    p1 = create_cake(client, admin_headers, "Red Velvet Cake", price=1500, stock=8)
    p2 = create_cake(client, admin_headers, "Vanilla Bean Cake", price=900, stock=0)

    # Update product (verifies the fixed update_product bug!)
    upd = client.put(
        f"/product/update/{p1}",
        headers=admin_headers,
        json={"price": 1600, "total_available": 12},
    )
    assert upd.status_code == 200

    # Stock patch
    patch = client.patch(f"/admin/product/{p2}/stock", headers=admin_headers, json={"total_available": 4})
    assert patch.status_code == 200
    assert patch.json()["total_available"] == 4

    # List, search, filter, sort
    resp = client.get("/products?search=velvet&min_price=1000&sort_by=price_desc")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_products"] == 1
    assert data["products"][0]["price"] == 1600

    # Detail & /feature & best-sellers
    detail = client.get(f"/products/{p1}")
    assert detail.status_code == 200
    assert detail.json()["title"] == "Red Velvet Cake"
    assert len(client.get("/feature").json()) == 2
    assert len(client.get("/products/best-sellers").json()["products"]) == 2

    # Delete product without orders
    delete_resp = client.delete(f"/admin/product/{p2}", headers=admin_headers)
    assert delete_resp.status_code == 200


def test_cart_checkout_and_orders_lifecycle(client):
    admin_headers = register_and_login(client, "admin2", "admin2@example.com", is_admin=True)
    cust_headers = register_and_login(client, "cust2", "cust2@example.com")

    cake_id = create_cake(client, admin_headers, "Strawberry Shortcake", price=1000, stock=10)

    # Add to cart
    add_cart = client.post("/cart", headers=cust_headers, json={"product_id": cake_id, "quantity": 2})
    assert add_cart.status_code == 201
    cart_item_id = add_cart.json()["cart_item_id"]

    # Exceeding stock fails
    too_many = client.put(f"/cart/{cart_item_id}", headers=cust_headers, json={"quantity": 20})
    assert too_many.status_code == 400

    # Update cart quantity
    upd_cart = client.put(f"/cart/{cart_item_id}", headers=cust_headers, json={"quantity": 3})
    assert upd_cart.status_code == 200

    cart = client.get("/cart", headers=cust_headers).json()
    assert cart["total_items"] == 3
    assert cart["total_bill"] == 3000

    # Checkout cart
    checkout = client.post("/orders/checkout", headers=cust_headers, json={})
    assert checkout.status_code == 201
    assert checkout.json()["total_bill"] == 3000
    order1_id = checkout.json()["orders"][0]["id"]

    # Cart is now empty, stock is 7, Total_Sold is 3
    assert client.get("/cart", headers=cust_headers).json()["total_items"] == 0
    cake_after = client.get(f"/products/{cake_id}").json()
    assert cake_after["total_available"] == 7
    assert cake_after["Total_Sold"] == 3

    # Direct order placement
    direct = client.post("/orders", headers=cust_headers, json={"product_id": cake_id, "quantity": 2})
    assert direct.status_code == 201
    order2_id = direct.json()["order"]["id"]

    # Cancel order2 restores stock
    cancel = client.put(f"/orders/{order2_id}/cancel", headers=cust_headers)
    assert cancel.status_code == 200
    cake_restored = client.get(f"/products/{cake_id}").json()
    assert cake_restored["total_available"] == 7
    assert cake_restored["Total_Sold"] == 3

    # Admin cannot delete product with orders
    del_conflict = client.delete(f"/admin/product/{cake_id}", headers=admin_headers)
    assert del_conflict.status_code == 409

    # Admin updates order1 status to delivered
    status_upd = client.put(
        f"/admin/orders/{order1_id}/status",
        headers=admin_headers,
        json={"status": "delivered"},
    )
    assert status_upd.status_code == 200
    assert status_upd.json()["is_completed"] is True

    # Customer lists own orders
    my_orders = client.get("/orders/my", headers=cust_headers).json()
    assert my_orders["total_orders"] == 2

    # Admin dashboard & orders endpoints
    dash = client.get("/admin/dashboard", headers=admin_headers).json()
    assert dash["total_revenue"] == 3000
    assert dash["completed_orders"] == 1
    assert dash["cancelled_orders"] == 1
    assert client.get("/admin/all_order/1", headers=admin_headers).status_code == 200
    assert client.get("/admin/orders?status=delivered", headers=admin_headers).json()["total_orders"] == 1


def test_reviews_wishlist_custom_orders_and_user_admin(client):
    admin_headers = register_and_login(client, "admin3", "admin3@example.com", is_admin=True)
    cust_headers = register_and_login(client, "cust3", "cust3@example.com")
    cust_id = client.get("/user", headers=cust_headers).json()["id"]
    cake_id = create_cake(client, admin_headers, "Lemon Drizzle Cake", price=800, stock=5)

    # Wishlist
    assert client.post(f"/wishlist/{cake_id}", headers=cust_headers).status_code == 201
    assert len(client.get("/wishlist", headers=cust_headers).json()["items"]) == 1
    assert client.delete(f"/wishlist/{cake_id}", headers=cust_headers).status_code == 200

    # Reviews
    rev = client.post(
        f"/products/{cake_id}/reviews",
        headers=cust_headers,
        json={"rating": 5, "comment": "Delicious and moist!"},
    )
    assert rev.status_code == 201
    review_id = rev.json()["review_id"]
    reviews_resp = client.get(f"/products/{cake_id}/reviews").json()
    assert reviews_resp["average_rating"] == 5.0
    assert reviews_resp["total_reviews"] == 1
    assert client.put(f"/reviews/{review_id}", headers=cust_headers, json={"rating": 4, "comment": "Great!"}).status_code == 200
    assert client.delete(f"/reviews/{review_id}", headers=cust_headers).status_code == 200

    # Custom orders
    future_date = (datetime.now() + timedelta(days=5)).isoformat()
    custom = client.post(
        "/custom-orders",
        headers=cust_headers,
        json={
            "flavor": "Belgian Chocolate",
            "weight_kg": 2.5,
            "servings": 20,
            "message_on_cake": "Happy Birthday!",
            "delivery_address": "123 Baker St",
            "delivery_date": future_date,
        },
    )
    assert custom.status_code == 201
    custom_id = custom.json()["custom_order"]["id"]

    # Admin quotes custom order
    quote = client.put(
        f"/admin/custom-orders/{custom_id}",
        headers=admin_headers,
        json={"status": "quoted", "quoted_price": 3500},
    )
    assert quote.status_code == 200
    assert quote.json()["custom_order"]["quoted_price"] == 3500

    assert client.get("/custom-orders/my", headers=cust_headers).json()["total_custom_orders"] == 1
    assert client.get("/admin/custom-orders", headers=admin_headers).json()["total_custom_orders"] == 1

    # Promote customer to manager & verify manager can access staff endpoints
    assert client.put(f"/admin/add-manager?id={cust_id}", headers=admin_headers).status_code == 200
    mgr_login = client.post("/login", data={"username": "cust3", "password": "Password123!"})
    mgr_headers = {"Authorization": f"Bearer {mgr_login.json()['access_token']}"}
    assert client.get("/admin/dashboard", headers=mgr_headers).status_code == 200
    # Manager cannot manage user roles (admin only)
    assert client.get("/admin/users", headers=mgr_headers).status_code == 403
    assert client.get("/admin/users", headers=admin_headers).status_code == 200
