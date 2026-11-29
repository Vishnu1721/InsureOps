"""Simulated carrier eligibility and durable quote runs for approved drafts."""

import json
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID

from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb

from database import connect
from partners import partner_url

router = APIRouter(prefix="/api/quotes")
VERSION = "roofing-carrier-rules-v1"
RULES = {
    VERSION: {
        "Cedar": {"states": {"IL", "IN", "WI"}, "max_employees": 25, "max_solar": 50},
        "Summit": {"states": None, "max_employees": 50, "max_solar": 100},
        "Harbor": {"states": None, "max_employees": 50, "max_solar": 100},
        "Prairie": {"states": None, "max_employees": 15, "max_solar": 0},
    },
}


def match(application, rules):
    for carrier, rule in rules.items():
        reasons = []
        if rule["states"] is not None and application["state"] not in rule["states"]:
            reasons.append("State outside carrier appetite")
        if application["employees"] > rule["max_employees"]:
            reasons.append(f"Carrier accepts up to {rule['max_employees']} employees")
        if application["solar"] and (
            rule["max_solar"] == 0 or application["solar_share"] > rule["max_solar"]
        ):
            reasons.append(f"Carrier accepts up to {rule['max_solar']}% solar work")
        yield carrier, reasons


@router.get("/{application_id}")
def get_run(application_id: UUID):
    with connect() as conn:
        return conn.execute(
            """SELECT rules_version, results, requested_at, completed_at
               FROM quote_runs WHERE application_id = %s""", (application_id,),
        ).fetchone()


@router.post("/{application_id}")
def create_run(application_id: UUID):
    with connect() as conn:
        draft = conn.execute(
            "SELECT questionnaire_version, status, state FROM onboarding_sessions WHERE id = %s FOR UPDATE",
            (application_id,),
        ).fetchone()
        if draft is None:
            raise HTTPException(404, "Application not found")
        if draft["status"] != "approved":
            raise HTTPException(409, "Approve the application before asking for quotes")
        if draft["questionnaire_version"] != "roofing-gl-v1":
            raise HTTPException(422, "No matching rules for this questionnaire")
        answers = draft["state"]["answers"]
        application = {field: answers[field]["value"] for field in ("state", "employees")}
        application["solar"] = answers["solar"]["value"] == "yes"
        application["solar_share"] = answers["solar_share"]["value"] if application["solar"] else 0
        conn.execute(
            """INSERT INTO quote_runs (application_id, rules_version, application) VALUES (%s, %s, %s)
               ON CONFLICT DO NOTHING""", (application_id, VERSION, Jsonb(application)),
        )
    return {"application_id": application_id}


def quote_carrier(carrier, application_id, application):
    request = Request(
        partner_url("quotes", carrier),
        data=json.dumps({"application_id": str(application_id), **application}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    result = {"carrier": carrier}
    try:
        with urlopen(request, timeout=1.5) as response:
            payload = json.loads(response.read(8193))
        if payload["carrier"] != carrier or payload["application_id"] != str(application_id):
            raise ValueError("Response identifiers do not match")
        premium = payload["annual_premium_cents"] if carrier == "Cedar" else payload["annual_premium_dollars"]
        limit = payload["occurrence_limit_dollars"]
        deductible = payload["deductible_dollars"]
        if not all(type(value) is int for value in (premium, limit, deductible)):
            raise ValueError("Amounts must be whole numbers")
        if not (premium > 0 and limit > 0 and 0 <= deductible < limit and payload["currency"] == "USD"):
            raise ValueError("Unexpected quote terms")
        return {
            **result,
            "status": "quoted",
            "annual_premium_cents": premium if carrier == "Cedar" else premium * 100,
            "occurrence_limit_dollars": limit,
            "deductible_dollars": deductible,
            "currency": payload["currency"],
            "coverage": "General liability",
        }
    except TimeoutError:
        return {**result, "status": "timed_out", "reasons": ["Carrier did not respond within 1.5 seconds"]}
    except HTTPError as exc:
        return {**result, "status": "error", "reasons": [f"Carrier returned HTTP {exc.code}"]}
    except (URLError, ValueError, KeyError, TypeError):
        return {**result, "status": "error", "reasons": ["Carrier response could not be verified"]}


def process_quote_run():
    with connect() as conn:
        job = conn.execute(
            """SELECT application_id, rules_version, application
               FROM quote_runs WHERE completed_at IS NULL ORDER BY requested_at, application_id
               LIMIT 1 FOR UPDATE SKIP LOCKED"""
        ).fetchone()
        if job is None:
            return False
        app_id = job["application_id"]
        application = job["application"]
        results = {}
        pending = {}
        with ThreadPoolExecutor(max_workers=4) as pool:
            for carrier, reasons in match(application, RULES[job["rules_version"]]):
                if reasons:
                    results[carrier] = {"carrier": carrier, "status": "ineligible", "reasons": reasons}
                else:
                    pending[carrier] = pool.submit(quote_carrier, carrier, app_id, application)
            for carrier, future in pending.items():
                results[carrier] = future.result()
        conn.execute(
            "UPDATE quote_runs SET results = %s, completed_at = now() WHERE application_id = %s",
            (Jsonb(list(results.values())), app_id),
        )
    return True
