"""Read partner evidence from the local synthetic service."""

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import urlopen

from playwright.sync_api import Error as BrowserError
from playwright.sync_api import sync_playwright


class PartnerError(Exception):
    """A source could not provide verifiable evidence."""


@dataclass(frozen=True)
class Evidence:
    source: str
    observed_at: datetime
    value: str
    raw_payload: str


def observed_at(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed > datetime.now(timezone.utc):
        raise ValueError("Invalid partner timestamp")
    return parsed


def partner_url(source: str, order_id: str) -> str:
    base = os.environ.get("PARTNER_URL", "http://partners:8000").rstrip("/")
    return f"{base}/{source}/orders/{quote(order_id, safe='')}"


def carrier_evidence(order_id: str) -> Evidence:
    try:
        with urlopen(partner_url("carrier", order_id), timeout=4) as response:
            raw = response.read(65537).decode("utf-8")
        if len(raw) > 65536:
            raise ValueError("Carrier record too large")
        data = json.loads(raw)
        if data["orderReference"] != order_id:
            raise ValueError("Carrier order reference mismatch")
        plan = {"FULL": "paid_in_full", "INSTALLMENT": "financed"}[data["billingCode"]]
        return Evidence("carrier", observed_at(data["publishedAt"]), plan, raw)
    except (HTTPError, URLError, TimeoutError, ValueError, KeyError, TypeError) as exc:
        raise PartnerError("Carrier record could not be verified") from exc


def lender_evidence(order_id: str) -> Evidence:
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(timeout=10000)
            try:
                page = browser.new_page()
                page.set_default_timeout(4000)
                response = page.goto(partner_url("lender", order_id), wait_until="domcontentloaded")
                if response and response.status == 404:
                    timestamp = response.headers.get("x-observed-at")
                    return Evidence("lender", observed_at(timestamp), "missing", response.text())
                if not response or not response.ok:
                    raise ValueError("Lender portal request failed")
                if page.get_by_test_id("order").inner_text().strip() != order_id:
                    raise ValueError("Lender order reference mismatch")
                funding = page.get_by_test_id("funding").inner_text().strip()
                timestamp = page.locator("time").get_attribute("datetime")
                status = {"Awaiting funds": "pending", "Disbursed": "funded"}[funding]
                return Evidence("lender", observed_at(timestamp), status, response.text())
            finally:
                browser.close()
    except (BrowserError, ValueError, KeyError, TypeError) as exc:
        raise PartnerError("Lender record could not be verified") from exc
