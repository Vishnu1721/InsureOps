"""Synthetic partner service. Carrier records use JSON and lender records use HTML."""

import time
from datetime import datetime, timedelta, timezone
from html import escape
from uuid import UUID

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

app = FastAPI(title="Synthetic partners")
PUBLISHED_AT = datetime.now(timezone.utc)
CARRIER_PLANS = {
    "IO-101": "INSTALLMENT",
    "IO-102": "FULL",
    "IO-103": "INSTALLMENT",
    "IO-104": "INSTALLMENT",
    "IO-105": "INSTALLMENT",
    "IO-106": "FULL",
    "IO-107": "INSTALLMENT",
}
LENDER_STATUSES = {
    "IO-101": "Awaiting funds",
    "IO-103": "Disbursed",
    "IO-105": "Disbursed",
    "IO-106": "Awaiting funds",
    "IO-107": "Disbursed",
}


@app.get("/carrier/orders/{order_id}")
def carrier_order(order_id: str):
    if order_id not in CARRIER_PLANS:
        raise HTTPException(404, "No carrier record")
    return {
        "orderReference": order_id,
        "billingCode": CARRIER_PLANS[order_id],
        "publishedAt": PUBLISHED_AT.isoformat(),
    }


@app.get("/lender/orders/{order_id}", response_class=HTMLResponse)
def lender_order(order_id: str):
    if order_id not in LENDER_STATUSES:
        raise HTTPException(404, "No lender record", headers={
            "X-Observed-At": PUBLISHED_AT.isoformat(),
        })
    observed = PUBLISHED_AT - timedelta(days=2) if order_id == "IO-105" else PUBLISHED_AT
    return f"""<!doctype html>
<html lang="en"><head><title>Synthetic lender portal</title></head>
<body><main>
<h1>Funding record</h1>
<dl>
<dt>Order reference</dt><dd data-testid="order">{escape(order_id)}</dd>
<dt>Funding status</dt><dd data-testid="funding">{LENDER_STATUSES[order_id]}</dd>
<dt>Published</dt><dd><time datetime="{observed.isoformat()}">{observed.isoformat()}</time></dd>
</dl>
</main></body></html>"""


class QuoteInput(BaseModel):
    application_id: UUID
    state: str
    employees: int = Field(ge=0, le=9999)
    solar: bool
    solar_share: int = Field(ge=0, le=100)


@app.post("/quotes/orders/{carrier}")
def quote(carrier: str, application: QuoteInput):
    if carrier not in {"Cedar", "Summit", "Harbor", "Prairie"}:
        raise HTTPException(404, "Unknown simulated carrier")
    if carrier == "Harbor":
        time.sleep(2.5)
    premium = 1800 + application.employees * 50 + application.solar_share * 12
    terms = {"annual_premium_cents": premium * 100} if carrier == "Cedar" else {"annual_premium_dollars": premium + 250}
    return {
        "application_id": str(application.application_id),
        "carrier": carrier,
        "currency": "USD",
        "occurrence_limit_dollars": 1000000 if carrier == "Cedar" else 2000000,
        "deductible_dollars": 1000 if carrier == "Cedar" else 2500,
        **terms,
    }
