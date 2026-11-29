"""Intake, extraction, and operator review for synthetic cancellation notices."""

import hashlib
import re
from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from database import connect

router = APIRouter(prefix="/api/cancellations")


class Intake(BaseModel):
    body: str = Field(min_length=1, max_length=12000)


class Review(BaseModel):
    note: str = Field(min_length=1, max_length=500)


def extract_notice(body):
    excerpts = {}
    for key, label, pattern in (
        ("order", "Order reference", r"IO-[0-9]{3}"),
        ("date", "Cure date", r"[0-9]{4}-[0-9]{2}-[0-9]{2}"),
    ):
        lines = [line for line in body.splitlines() if re.match(rf"^\s*{label}\s*:", line, re.I)]
        if len(lines) == 1:
            value = lines[0].partition(":")[2].strip()
            if re.fullmatch(pattern, value):
                excerpts[key] = lines[0]
    order_id = excerpts["order"].partition(":")[2].strip() if "order" in excerpts else None
    try:
        cure_date = date.fromisoformat(excerpts["date"].partition(":")[2].strip()) if "date" in excerpts else None
    except ValueError:
        cure_date = None
    return order_id, cure_date, excerpts


def record_event(conn, notice_id, action, detail):
    conn.execute(
        "INSERT INTO cancellation_audit (notice_id, action, detail) VALUES (%s, %s, %s)",
        (notice_id, action, detail),
    )


@router.post("")
def ingest_notice(notice: Intake):
    normalized = notice.body.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        raise HTTPException(422, "Enter a notice")
    fingerprint = hashlib.sha256(normalized.encode()).hexdigest()
    with connect() as conn:
        row = conn.execute(
            """INSERT INTO cancellation_notices (fingerprint, body) VALUES (%s, %s)
               ON CONFLICT DO NOTHING RETURNING id""",
            (fingerprint, normalized),
        ).fetchone()
        if row:
            record_event(conn, row["id"], "received", "Notice added to the triage queue")
            return {"id": row["id"], "duplicate": False}
        existing = conn.execute(
            "SELECT id FROM cancellation_notices WHERE fingerprint = %s", (fingerprint,)
        ).fetchone()
        return {"id": existing["id"], "duplicate": True}


@router.get("")
def list_notices():
    with connect() as conn:
        return conn.execute(
            """SELECT id, body, status, attempts, available_at, received_at, order_id, cure_date,
                      excerpts, recommendation, review_note
               FROM cancellation_notices
               ORDER BY (status = 'reviewed'), cure_date NULLS LAST, id DESC"""
        ).fetchall()


@router.get("/{notice_id}/audit")
def notice_audit(notice_id: int):
    with connect() as conn:
        return conn.execute(
            """SELECT action, detail, occurred_at FROM cancellation_audit
               WHERE notice_id = %s ORDER BY id""",
            (notice_id,),
        ).fetchall()


@router.post("/{notice_id}/review")
def review_notice(notice_id: int, review: Review):
    note = review.note.strip()
    if not note:
        raise HTTPException(422, "Enter a review note")
    with connect() as conn:
        row = conn.execute(
            "SELECT status, review_note FROM cancellation_notices WHERE id = %s FOR UPDATE",
            (notice_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Notice not found")
        if row["status"] == "reviewed" and row["review_note"] == note:
            return {"ok": True}
        if row["status"] != "review":
            raise HTTPException(409, "Notice is no longer awaiting review")
        conn.execute(
            "UPDATE cancellation_notices SET status = 'reviewed', review_note = %s WHERE id = %s",
            (note, notice_id),
        )
        record_event(conn, notice_id, "reviewed", note)
    return {"ok": True}
