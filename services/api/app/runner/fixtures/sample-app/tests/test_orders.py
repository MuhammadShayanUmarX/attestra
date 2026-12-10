from fastapi.testclient import TestClient

from app.main import app


def test_owner_can_refund_their_order():
    r = TestClient(app).post("/orders/1/refund?user_id=7")
    assert r.status_code == 200
    assert r.json() == {"refunded": 4200}
