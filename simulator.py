"""Synthetic partner service. Carrier records use JSON and lender records use HTML."""

from datetime import datetime, timedelta, timezone
from html import escape

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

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
