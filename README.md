# InsureOps

InsureOps is a synthetic commercial insurance operations demo. The first workflow catches payment-plan mismatches and missing funding evidence before an operator activates a demo order.

## Run

Run `docker compose up`, then open http://localhost:5173. The demo binds to localhost and uses synthetic records. The database volume persists corrections and activations.

## Review the activation queue

- **IO-101** is recorded as paid in full. Its signed plan says financed and its funding is pending. Correct the plan with a reason. Activation stays blocked until funding is confirmed.
- **IO-107** has the same mismatch with funded evidence. Correcting the plan makes the order eligible for activation.
- **IO-103** is financed and funded. The most recent observation wins even though the older pending observation was inserted later.
- **IO-104** and **IO-105** illustrate missing and stale records. Lender snapshots expire after 24 hours in this demo.
- **IO-102** is a valid paid-in-full control.

The API evaluates the same SQL view used by the queue before any activation. The update and audit entry commit together, and repeated activation is idempotent.

## Evaluate

Run `python evaluate.py` while the demo is running from fresh seed data. It compares the queue against labeled cases and prints the number of unsafe orders the check caught and eligible orders it flagged. This is a synthetic correctness check. A manual timing baseline requires separate operator trials.

To run a manual baseline, review the raw seed evidence in `db/init.sql` without the queue labels, record each decision and time, then compare with an assisted run on a comparable case set. Track misses, false flags, and median review time.
