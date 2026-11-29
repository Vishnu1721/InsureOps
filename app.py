from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from cancellation import router as cancellation_router
from database import connect
from onboarding import router as onboarding_router
from partners import PartnerError, carrier_evidence, lender_evidence
from quoting import router as quote_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    migrations = sorted(Path(__file__).with_name("db").glob("00[2-9]_*.sql"))
    with connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(48221)")
        for migration in migrations:
            conn.execute(migration.read_text())
    yield


app = FastAPI(title="InsureOps", lifespan=lifespan)
app.include_router(cancellation_router)
app.include_router(onboarding_router)
app.include_router(quote_router)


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


@app.get("/api/orders/{order_id}/evidence")
def evidence_history(order_id: str):
    with connect() as conn:
        return conn.execute(
            """SELECT source, observed_at, ingested_at, normalized_value, raw_payload
               FROM partner_evidence WHERE order_id = %s
               ORDER BY observed_at DESC, source""",
            (order_id,),
        ).fetchall()


@app.post("/api/orders/{order_id}/refresh")
def refresh_evidence(order_id: str):
    with connect() as conn:
        exists = conn.execute(
            "SELECT 1 FROM orders WHERE id = %s", (order_id,)
        ).fetchone()
    if not exists:
        raise HTTPException(404, "Order not found")
    try:
        carrier = carrier_evidence(order_id)
        lender = lender_evidence(order_id)
    except PartnerError as exc:
        raise HTTPException(502, str(exc)) from exc

    lender_found = lender.value != "missing"
    with connect() as conn:
        lock_order(conn, order_id)
        changed = False
        for item in (carrier, lender):
            inserted = conn.execute(
                """INSERT INTO partner_evidence
                   (order_id, source, observed_at, normalized_value, raw_payload)
                   VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT DO NOTHING RETURNING source""",
                (order_id, item.source, item.observed_at, item.value, item.raw_payload),
            ).fetchone()
            if inserted is None:
                previous = conn.execute(
                    """SELECT normalized_value, raw_payload FROM partner_evidence
                       WHERE order_id = %s AND source = %s AND observed_at = %s""",
                    (order_id, item.source, item.observed_at),
                ).fetchone()
                if previous != {"normalized_value": item.value, "raw_payload": item.raw_payload}:
                    raise HTTPException(409, "Partner changed an existing observation")
            changed = changed or inserted is not None

        if lender_found:
            conn.execute(
                """INSERT INTO lender_snapshots (order_id, observed_at, funding_status)
                   VALUES (%s, %s, %s) ON CONFLICT DO NOTHING""",
                (order_id, lender.observed_at, lender.value),
            )
            snapshot = conn.execute(
                """SELECT funding_status FROM lender_snapshots
                   WHERE order_id = %s AND observed_at = %s""",
                (order_id, lender.observed_at),
            ).fetchone()
            if snapshot["funding_status"] != lender.value:
                raise HTTPException(409, "Lender evidence conflicts with an existing snapshot")

        if changed:
            reason = "Carrier and lender verified" if lender_found else "Carrier verified. Lender reported no record"
            audit(conn, order_id, "partner_evidence_refreshed", reason)
    return {"lender_record_found": lender_found}
