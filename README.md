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

## Reconcile partner evidence

Run `docker compose up --build`. The API applies the partner evidence schema on startup and preserves an existing demo volume. The carrier serves JSON and the lender serves an HTML portal that the API reads with Playwright. Both run inside the demo network.

- Open **IO-106** and select **Refresh partner records**. The carrier reports paid in full while the signed plan says financed. The queue flags the disagreement and keeps activation blocked.
- Open **IO-105** and refresh. The lender reports funding, but its source timestamp is stale. Refreshing changes when we retrieved the evidence, not when the lender published it.
- Open **IO-104** and refresh. The carrier responds, but the lender has no record. The order stays blocked.
- Expand a partner record to see its original payload, normalized value, source timestamp and retrieval timestamp. Repeating a refresh with identical observations does not add duplicate snapshots or audit entries.

Run the seeded evaluation before refreshing partners or modifying orders. It measures the original activation cases.

## Triage a cancellation notice

Run `docker compose up --build`, open **Cancellation triage**, select **Load example**, and queue the synthetic notice. The worker extracts the labeled order reference and cure date, attaches their original lines, refreshes partner evidence, and routes the case to operator review. Review only records the operator's assessment. The demo never changes policy status or moves money.

- Submit the same body twice to verify deduplication.
- Remove the cure date or add a second one to see the case routed for manual verification.
- Stop the simulator temporarily to see retry events. Partner access failures retry after 5 and then 20 seconds before the case is routed to manual review.
- Restarting the worker retains queued jobs and completed reviews in PostgreSQL.

The parser supports the two labeled lines in the example. Free-form emails and documents require an additional extractor and evaluation.

## Onboard a contractor

Open **Onboarding** and choose **Start text demo** to run the questionnaire without provider credentials. Try a fictional name, a two-letter state such as IL, an employee count, and yes for solar. Confirm each readback. Solar installers get a follow-up question about job percentage. After all answers are confirmed, try **correct employees**, confirm the replacement value, and say **finish**. The operator can inspect the answer and confirmation excerpts and approve the complete demo draft. Saying **talk to a human** sends the current draft for operator follow-up.

To try browser audio, copy `.env.example` to `.env` and fill in LiveKit and Deepgram credentials. Set `VOICE_WORKER_TOKEN` to a separate random secret shared by the local API and the worker. Run `docker compose --profile voice up --build`. Open Onboarding at http://localhost:5173, choose **Start voice call**, and allow microphone access. This uses a LiveKit room per intake and a Deepgram speech-to-text and text-to-speech pipeline. Both transports share the same deterministic questionnaire. Voice handoff creates an operator review item. The demo runs on browser audio with synthetic details.

### Call InsureOps by phone

The browser and SIP paths use the same worker and application draft. LiveKit receives the phone call and dispatches the worker, Deepgram Nova-3 transcribes each caller turn, the onboarding API handles confirmations and corrections, and the TTS provider speaks the next prompt. Saying **finish** or **talk to a human** puts the draft in operator review.

1. Set the LiveKit project credentials, Deepgram key, and shared voice worker token in your local `.env`. For the token, you can generate a random value with `openssl rand -hex 32`. Keep Docker Desktop open.
2. Run `docker compose --profile voice up --build`. In a second terminal, run `docker compose logs --tail=40 voice` and check that the worker registered. Try **Onboarding → Start voice call** in the browser to verify the audio pipeline separately.
3. In the same LiveKit project, route a test phone number to a LiveKit **inbound SIP trunk**. Use your SIP provider's inbound setup or a LiveKit phone number if available. See the [LiveKit inbound call guide](https://docs.livekit.io/telephony/accepting-calls/).
4. Create a trunk-scoped **Individual** dispatch rule for that number. Set the room prefix to `sip-intake-` and the agent name to `insureops-intake`. With the LiveKit CLI configured for the same project, copy `examples/sip-dispatch.json`, replace its placeholder with the inbound trunk ID, and run `lk sip dispatch create <your-config-file.json>`. See the [LiveKit dispatch rule guide](https://docs.livekit.io/telephony/accepting-calls/dispatch-rule/).
5. Call your test number and use fictional details. Confirm each readback and say **finish**. Open the latest voice draft under **Onboarding** to verify the confirmed fields and their transcript excerpts.

Deepgram handles both speech recognition and synthesis by default. To use ElevenLabs for synthesis, set `VOICE_TTS_PROVIDER=elevenlabs`, `ELEVEN_API_KEY`, and `ELEVENLABS_VOICE_ID` in `.env` and recreate the voice service with `docker compose --profile voice up -d --build voice`. Keep `DEEPGRAM_API_KEY` configured for recognition.
