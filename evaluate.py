"""Compare the activation queue against the labeled synthetic fixture."""

import json
from urllib.request import urlopen

EXPECTED = {
    "IO-101": "payment_plan_mismatch",
    "IO-102": "ready",
    "IO-103": "ready",
    "IO-104": "missing_lender_record",
    "IO-105": "stale_lender_record",
    "IO-106": "funding_pending",
    "IO-107": "payment_plan_mismatch",
}

if __name__ == "__main__":
    with urlopen("http://localhost:5173/api/orders", timeout=5) as response:
        actual = {row["id"]: row["check_result"] for row in json.load(response)}
    unsafe = {order for order, result in EXPECTED.items() if result != "ready"}
    eligible = EXPECTED.keys() - unsafe
    caught = sum(actual.get(order) not in (None, "ready") for order in unsafe)
    false_flags = sum(actual.get(order) not in (None, "ready") for order in eligible)
    print(f"Unsafe orders flagged: {caught}/{len(unsafe)}")
    print(f"Eligible orders flagged: {false_flags}/{len(eligible)}")
    if actual != EXPECTED:
        raise SystemExit(f"Expected {EXPECTED}, got {actual}")
