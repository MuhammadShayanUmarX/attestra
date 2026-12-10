from fastapi import FastAPI

app = FastAPI()
ORDERS = {1: {"id": 1, "owner_id": 7, "total": 4200}}


@app.post("/orders/{order_id}/refund")
async def refund(order_id: int, user_id: int):
    order = ORDERS[order_id]
    # BUG (sample): no ownership check, any user can refund any order.
    return {"refunded": order["total"]}
