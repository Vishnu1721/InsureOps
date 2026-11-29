"""Versioned contractor intake with transcript evidence and an operator checkpoint."""

import hmac
import os
import re
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from database import connect

router = APIRouter(prefix="/api/onboarding")
VERSION = "roofing-gl-v1"
QUESTIONS = {
    VERSION: {
        "business_name": "What is your business name?",
        "state": "Which U.S. state do you operate in? Please give the two-letter abbreviation.",
        "employees": "How many employees do you have? Please give a number.",
        "solar": "Does your business install solar panels? Please say yes or no.",
        "solar_share": "Roughly what percentage of your jobs involve solar?",
    }
}
STATES = set("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split())
YES = {"yes", "yep", "yeah", "correct", "that's correct"}
NO = {"no", "nope", "nah", "incorrect", "that's wrong"}
GREETING = "This is a synthetic roofing intake demo. Please use fictional details. "


class Start(BaseModel):
    mode: str = Field(pattern="^(text|voice)$")


class Turn(BaseModel):
    turn_id: UUID
    text: str = Field(min_length=1, max_length=1000)


def next_question(version, state):
    for field, question in QUESTIONS[version].items():
        if field == "solar_share" and state["answers"].get("solar", {}).get("value") != "yes":
            continue
        if field not in state["answers"]:
            return field, question
    return None, "The draft is ready for an operator to review."


SMALL_NUMBERS = {
    name: number for number, name in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
        "fifteen sixteen seventeen eighteen nineteen".split()
    )
}
TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))


def spoken_integer(value):
    if re.fullmatch(r"[0-9]{1,4}", value):
        return int(value)
    words = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", value).split()
    if len(words) > 1 and all(word in SMALL_NUMBERS and SMALL_NUMBERS[word] < 10 for word in words):
        return int("".join(str(SMALL_NUMBERS[word]) for word in words)) if len(words) <= 4 else None

    total = 0
    for scale, multiplier in (("thousand", 1000), ("hundred", 100)):
        if len(words) >= 2 and words[1] == scale and 1 <= SMALL_NUMBERS.get(words[0], 0) <= 9:
            total += SMALL_NUMBERS[words[0]] * multiplier
            words = words[2:]
            if len(words) > 1 and words[0] == "and":
                words = words[1:]
    if not words:
        return total if total else None
    if len(words) == 1:
        remainder = SMALL_NUMBERS.get(words[0], TENS.get(words[0]))
        return total + remainder if remainder is not None else None
    if len(words) == 2 and words[0] in TENS and 1 <= SMALL_NUMBERS.get(words[1], 0) <= 9:
        return total + TENS[words[0]] + SMALL_NUMBERS[words[1]]
    return None


def normalized_answer(field, text):
    value = text.strip().rstrip(".!?")
    if field == "business_name":
        return value if 2 <= len(value) <= 120 else None
    if field == "state":
        value = value.upper().replace(".", "").replace(" ", "")
        return value if value in STATES else None
    if field == "solar":
        answer = value.lower().replace("’", "'")
        if answer in YES:
            return "yes"
        if answer in NO:
            return "no"
        return None
    value = value.lower().replace("’", "'")
    value = re.sub(r"^(?:it's|it is)\s+", "", value)
    suffix = r"\s*(?:%|percent)$" if field == "solar_share" else r"\s+employees?$"
    value = re.sub(suffix, "", value).strip()
    number = spoken_integer(value)
    limit = 100 if field == "solar_share" else 9999
    return number if number is not None and number <= limit else None


def readback_prompt(field, value):
    readback = f"{value} percent" if field == "solar_share" else value
    return f"For {field.replace('_', ' ')}, I heard {readback}. Is that correct?"


def apply_turn(version, state, status, turn_id, text):
    if status != "collecting":
        return status, "This draft is with the operator. Thanks for trying the demo."
    intent = text.lower().strip().rstrip(".!?").replace("’", "'")
    if re.search(r"\b(?:human|representative|operator|someone|person)\b", intent) and (
        intent in {"human", "representative", "operator"} or re.search(r"\b(?:speak|talk|transfer|handoff)\b", intent)
    ):
        state["pending"] = None
        return "review", "I’ve queued your draft for operator review."
    pending = state["pending"]
    if pending:
        if intent in YES:
            field = pending["field"]
            state["answers"][field] = {
                **pending,
                "confirmation_turn_id": str(turn_id),
                "confirmation_excerpt": text,
            }
            if field == "solar" and pending["value"] == "no":
                state["answers"].pop("solar_share", None)
            state["pending"] = None
            state["active_field"] = None
        elif intent in NO:
            state["pending"] = None
            return status, QUESTIONS[version][pending["field"]]
        else:
            return status, "Please say yes to confirm, or no to give the answer again."
    else:
        correction = re.fullmatch(r"correct (business name|state|employees|solar|solar share)", intent)
        if correction:
            field = correction[1].replace(" ", "_")
            if field == "solar_share" and state["answers"].get("solar", {}).get("value") != "yes":
                return status, "Solar percentage only applies if your business installs solar."
            state["active_field"] = field
            return status, QUESTIONS[version][field]
        if intent == "finish":
            return "review", "I’ve sent the draft to an operator for review."
        field = state["active_field"] or next_question(version, state)[0]
        if field:
            value = normalized_answer(field, text)
            if value is None:
                return status, QUESTIONS[version][field]
            state["pending"] = {"field": field, "value": value, "turn_id": str(turn_id), "excerpt": text}
            return status, readback_prompt(field, value)
    field, prompt = next_question(version, state)
    return status, prompt if field else "The required answers are confirmed. Say finish to send the draft, or say correct followed by the field you want to change."


def livekit_config(session_id):
    from livekit import api

    url, key, secret = (os.environ.get(name) for name in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"))
    if not all((url, key, secret, os.environ.get("VOICE_WORKER_TOKEN"))):
        raise HTTPException(503, "LiveKit is not configured. Use the text demo to try the same intake.")
    room = f"intake-{session_id}"
    token = (
        api.AccessToken(key, secret)
        .with_identity(f"caller-{session_id}")
        .with_grants(api.VideoGrants(room_join=True, room=room, can_publish=True, can_subscribe=True, can_publish_data=False, can_publish_sources=["microphone"]))
        .with_room_config(api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name="insureops-intake")]))
        .to_jwt()
    )
    return {"url": url, "token": token}


def initial_state():
    return {"answers": {}, "pending": None, "active_field": None}


def insert_session(conn, session_id, mode):
    conn.execute(
        """INSERT INTO onboarding_sessions (id, questionnaire_version, mode, state)
           VALUES (%s, %s, %s, %s) ON CONFLICT (id) DO NOTHING""",
        (session_id, VERSION, mode, Jsonb(initial_state())),
    )


def require_voice_worker(provided_token):
    token = os.environ.get("VOICE_WORKER_TOKEN")
    if not token or not hmac.compare_digest(token.encode(), provided_token.encode()):
        raise HTTPException(403, "Voice worker authorization required")


@router.post("")
def start(request: Start):
    session_id = uuid4()
    voice = livekit_config(session_id) if request.mode == "voice" else None
    with connect() as conn:
        insert_session(conn, session_id, request.mode)
    return {"id": session_id, "voice": voice, "greeting": GREETING + next_question(VERSION, initial_state())[1]}


@router.post("/sip-sessions/{session_id}")
def start_sip(session_id: UUID, x_voice_worker_token: str = Header(default="")):
    require_voice_worker(x_voice_worker_token)
    with connect() as conn:
        insert_session(conn, session_id, "voice")
        row = conn.execute(
            "SELECT questionnaire_version, mode, status, state FROM onboarding_sessions WHERE id = %s",
            (session_id,),
        ).fetchone()
    if row["mode"] != "voice":
        raise HTTPException(409, "Intake ID is already in use")
    state = row["state"]
    version = row["questionnaire_version"]
    if row["status"] != "collecting":
        prompt = "This draft is already with the operator."
    elif state["pending"]:
        pending = state["pending"]
        prompt = readback_prompt(pending["field"], pending["value"])
    elif state["active_field"]:
        prompt = QUESTIONS[version][state["active_field"]]
    else:
        field, prompt = next_question(version, state)
        if field is None:
            prompt = "The required answers are confirmed. Say finish to send the draft for review."
    return {"greeting": GREETING + prompt}


@router.get("")
def applications():
    with connect() as conn:
        return conn.execute(
            """SELECT id, questionnaire_version, mode, status, state->'answers' AS answers, created_at
               FROM onboarding_sessions ORDER BY created_at DESC LIMIT 50"""
        ).fetchall()


@router.get("/{session_id}/turns")
def transcript(session_id: UUID):
    with connect() as conn:
        return conn.execute(
            """SELECT turn_id, caller_text, reply FROM onboarding_turns
               WHERE session_id = %s ORDER BY sequence""", (session_id,)
        ).fetchall()


@router.post("/{session_id}/turns")
def add_turn(session_id: UUID, turn: Turn, x_voice_worker_token: str = Header(default="")):
    text = turn.text.strip()
    if not text:
        raise HTTPException(422, "Enter a caller turn")
    with connect() as conn:
        row = conn.execute("SELECT * FROM onboarding_sessions WHERE id = %s FOR UPDATE", (session_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Intake not found")
        if row["mode"] == "voice":
            require_voice_worker(x_voice_worker_token)
        previous = conn.execute(
            "SELECT reply, caller_text FROM onboarding_turns WHERE session_id = %s AND turn_id = %s",
            (session_id, turn.turn_id),
        ).fetchone()
        if previous:
            if previous["caller_text"] != text:
                raise HTTPException(409, "This turn ID already has different text")
            return {"reply": previous["reply"]}
        status, reply = apply_turn(row["questionnaire_version"], row["state"], row["status"], turn.turn_id, text)
        conn.execute(
            "UPDATE onboarding_sessions SET state = %s, status = %s WHERE id = %s",
            (Jsonb(row["state"]), status, session_id),
        )
        conn.execute(
            "INSERT INTO onboarding_turns (session_id, turn_id, caller_text, reply) VALUES (%s, %s, %s, %s)",
            (session_id, turn.turn_id, text, reply),
        )
    return {"reply": reply}


@router.post("/{session_id}/approve")
def approve(session_id: UUID):
    with connect() as conn:
        row = conn.execute("SELECT * FROM onboarding_sessions WHERE id = %s FOR UPDATE", (session_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Intake not found")
        if row["status"] == "approved":
            return {"ok": True}
        if row["status"] != "review" or next_question(row["questionnaire_version"], row["state"])[0]:
            raise HTTPException(409, "A complete draft must be submitted for review before approval")
        conn.execute("UPDATE onboarding_sessions SET status = 'approved' WHERE id = %s", (session_id,))
    return {"ok": True}
