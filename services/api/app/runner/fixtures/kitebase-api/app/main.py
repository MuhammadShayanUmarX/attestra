from fastapi import FastAPI, HTTPException

app = FastAPI()
ORDERS = {1: {"id": 1, "owner_id": 7, "total": 4200}}


@app.post("/orders/{order_id}/refund")
async def refund(order_id: int, user_id: int):
    order = ORDERS.get(order_id)
    if order is None or order["owner_id"] != user_id:
        raise HTTPException(status_code=404, detail="Order not found")
    return {"refunded": order["total"]}
