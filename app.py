import os

import psycopg
from fastapi import FastAPI, HTTPException
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

app = FastAPI(title="InsureOps")


def connect():
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)


class Correction(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@app.get("/api/orders")
def orders():
    with connect() as conn:
        return conn.execute("SELECT * FROM activation_queue ORDER BY id").fetchall()


def lock_order(conn, order_id):
    order = conn.execute(
        "SELECT * FROM orders WHERE id = %s FOR UPDATE", (order_id,)
    ).fetchone()
    if order is None:
        raise HTTPException(404, "Order not found")
    return order


def audit(conn, order_id, action, reason):
    conn.execute(
        "INSERT INTO order_audit (order_id, action, reason) VALUES (%s, %s, %s)",
        (order_id, action, reason),
    )


@app.get("/api/orders/{order_id}/audit")
def audit_history(order_id: str):
    with connect() as conn:
        return conn.execute(
            """SELECT action, reason, occurred_at FROM order_audit
               WHERE order_id = %s ORDER BY id DESC""",
            (order_id,),
        ).fetchall()


@app.post("/api/orders/{order_id}/correct")
def correct_order(order_id: str, correction: Correction):
    reason = correction.reason.strip()
    if not reason:
        raise HTTPException(422, "Enter a reason for the correction")
    with connect() as conn:
        order = lock_order(conn, order_id)
        if order["activated_at"]:
            raise HTTPException(409, "Order is already activated")
        if order["recorded_plan"] != order["signed_plan"]:
            conn.execute(
                "UPDATE orders SET recorded_plan = signed_plan WHERE id = %s",
                (order_id,),
            )
            audit(conn, order_id, "payment_plan_corrected", reason)
    return {"ok": True}


@app.post("/api/orders/{order_id}/activate")
def activate_order(order_id: str):
    with connect() as conn:
        order = lock_order(conn, order_id)
        if order["activated_at"] is None:
            result = conn.execute(
                "SELECT check_result FROM activation_queue WHERE id = %s",
                (order_id,),
            ).fetchone()["check_result"]
            if result != "ready":
                raise HTTPException(409, result)
            conn.execute(
                "UPDATE orders SET activated_at = now() WHERE id = %s", (order_id,)
            )
            audit(conn, order_id, "activated", "Activation check passed")
    return {"ok": True}
