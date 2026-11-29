"""LiveKit transport for the server-side intake conversation."""

import asyncio
import logging
import os
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import aiohttp
from livekit import rtc
from livekit.agents import Agent, AgentServer, AgentSession, JobContext, cli, room_io
from livekit.plugins import deepgram, elevenlabs, silero

logger = logging.getLogger(__name__)
server = AgentServer()
SIP_ROOM_PREFIX = "sip-intake-"
GREETING = "This is a synthetic roofing intake demo. Please use fictional details. What is your business name?"


class IntakeAgent(Agent):
    def __init__(self, session_id: UUID, client: aiohttp.ClientSession, greeting: str):
        super().__init__(instructions="Read the intake service's prompts to the caller.")
        self.session_id = session_id
        self.client = client
        self.greeting = greeting

    async def on_enter(self):
        self.session.say(self.greeting, allow_interruptions=True)

    async def on_user_turn_completed(self, turn_ctx, new_message):
        text = new_message.text_content
        if not text or not text.strip():
            return
        body = {"turn_id": str(uuid4()), "text": text}
        try:
            async with self.client.post(f"/api/onboarding/{self.session_id}/turns", json=body) as response:
                response.raise_for_status()
                reply = (await response.json())["reply"]
        except (aiohttp.ClientError, TimeoutError):
            logger.warning("Intake service did not respond for session %s", self.session_id)
            reply = "I couldn't verify that answer. Please repeat it or end the call."
        self.session.say(reply, allow_interruptions=True)


def build_tts():
    provider = os.environ.get("VOICE_TTS_PROVIDER", "deepgram").strip().lower()
    if provider == "deepgram":
        return deepgram.TTS(model="aura-2-thalia-en")
    if provider == "elevenlabs":
        voice_id = os.environ.get("ELEVENLABS_VOICE_ID", "").strip()
        api_key = os.environ.get("ELEVEN_API_KEY", "").strip()
        if not voice_id or not api_key:
            raise ValueError("ElevenLabs requires ELEVEN_API_KEY and ELEVENLABS_VOICE_ID")
        return elevenlabs.TTS(voice_id=voice_id, api_key=api_key)
    raise ValueError("VOICE_TTS_PROVIDER must be deepgram or elevenlabs")


@server.rtc_session(agent_name="insureops-intake")
async def entrypoint(ctx: JobContext):
    room = ctx.room.name
    is_sip = room.startswith(SIP_ROOM_PREFIX)
    if not is_sip:
        prefix, separator, identifier = room.partition("-")
        if prefix != "intake" or not separator:
            return
        try:
            session_id = UUID(identifier)
        except ValueError:
            return

    client = aiohttp.ClientSession(
        base_url=os.environ.get("INTAKE_API_URL", "http://api:8000"),
        headers={"X-Voice-Worker-Token": os.environ["VOICE_WORKER_TOKEN"]},
        timeout=aiohttp.ClientTimeout(total=5),
    )

    async def close_client():
        await client.close()

    ctx.add_shutdown_callback(close_client)
    greeting = GREETING
    options = room_io.RoomOptions()
    if is_sip:
        await ctx.connect()
        try:
            caller = await asyncio.wait_for(
                ctx.wait_for_participant(kind=rtc.ParticipantKind.PARTICIPANT_KIND_SIP),
                timeout=20,
            )
        except TimeoutError:
            ctx.shutdown(reason="No SIP caller joined the intake room")
            return
        options.participant_identity = caller.identity
        options.text_input = False
        session_id = uuid5(NAMESPACE_URL, f"insureops-sip:{caller.sid}")
        try:
            async with client.post(f"/api/onboarding/sip-sessions/{session_id}") as response:
                response.raise_for_status()
                greeting = (await response.json())["greeting"]
        except (aiohttp.ClientError, TimeoutError):
            logger.warning("Could not open SIP intake session %s", session_id)
            ctx.shutdown(reason="Intake service unavailable")
            return

    session = AgentSession(
        stt=deepgram.STT(model="nova-3", language="en-US", smart_format=True),
        tts=build_tts(),
        vad=silero.VAD.load(),
        turn_detection="vad",
    )
    await session.start(agent=IntakeAgent(session_id, client, greeting), room=ctx.room, room_options=options)
    if not is_sip:
        await ctx.connect()


if __name__ == "__main__":
    cli.run_app(server)
