from fastapi.testclient import TestClient

from app.main import app


def test_owner_can_refund_their_order():
    r = TestClient(app).post("/orders/1/refund?user_id=7")
    assert r.status_code == 200


def test_other_customer_cannot_refund():
    r = TestClient(app).post("/orders/1/refund?user_id=99")
    assert r.status_code == 404
