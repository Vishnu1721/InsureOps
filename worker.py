"""Durable cancellation triage worker for the synthetic demo."""

import logging
import time

from fastapi import HTTPException
from psycopg import Error
from psycopg.types.json import Jsonb

from app import refresh_evidence
from cancellation import extract_notice, record_event
from database import connect
from quoting import process_quote_run

RETRY_DELAYS = (5, 20)
logger = logging.getLogger(__name__)


def process_one():
    with connect() as conn:
        notice = conn.execute(
            """SELECT id, body, attempts FROM cancellation_notices
               WHERE status = 'queued' AND available_at <= now()
               ORDER BY available_at, id LIMIT 1 FOR UPDATE SKIP LOCKED"""
        ).fetchone()
        if notice is None:
            return False

        notice_id = notice["id"]
        attempts = notice["attempts"] + 1
        reference, cure_date, excerpts = extract_notice(notice["body"])
        order = conn.execute("SELECT id FROM orders WHERE id = %s", (reference,)).fetchone()
        order_id = order["id"] if order else None
        if order_id is None or cure_date is None:
            recommendation = "Verify the order reference and cure date from the original notice."
        else:
            try:
                refresh_evidence(order_id)
            except HTTPException as exc:
                if exc.status_code == 502 and attempts <= len(RETRY_DELAYS):
                    delay = RETRY_DELAYS[attempts - 1]
                    conn.execute(
                        """UPDATE cancellation_notices
                           SET attempts = %s, available_at = now() + %s * interval '1 second'
                           WHERE id = %s""",
                        (attempts, delay, notice_id),
                    )
                    record_event(conn, notice_id, "retry_scheduled", str(exc.detail))
                    return True
                recommendation = f"Verify partner records manually. {exc.detail}."
            else:
                evidence = conn.execute(
                    """SELECT check_result, current_date AS today FROM activation_queue
                       WHERE id = %s""",
                    (order_id,),
                ).fetchone()
                finding = evidence["check_result"].replace("_", " ")
                if cure_date <= evidence["today"]:
                    recommendation = f"Escalate immediately. Cure date is today or has passed. Order check: {finding}."
                else:
                    recommendation = f"Verify cancellation status with the partner before the cure date. Order check: {finding}."

        conn.execute(
            """UPDATE cancellation_notices SET status = 'review', attempts = %s, order_id = %s,
               cure_date = %s, excerpts = %s, recommendation = %s WHERE id = %s""",
            (attempts, order_id, cure_date, Jsonb(excerpts), recommendation, notice_id),
        )
        record_event(conn, notice_id, "routed_to_review", recommendation)
        return True


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    while True:
        try:
            notice_processed = process_one()
            quote_processed = process_quote_run()
            if not notice_processed and not quote_processed:
                time.sleep(1)
        except Error:
            logger.exception("Database error. The job remains queued.")
            time.sleep(3)
