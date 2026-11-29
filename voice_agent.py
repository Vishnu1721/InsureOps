"""LiveKit transport for the server-side intake conversation."""

import logging
import os
from uuid import UUID, uuid4

import aiohttp
from livekit.agents import Agent, AgentServer, AgentSession, JobContext, cli
from livekit.plugins import deepgram, silero

logger = logging.getLogger(__name__)
server = AgentServer()
GREETING = "This is a synthetic roofing intake demo. Please use fictional details. What is your business name?"


class IntakeAgent(Agent):
    def __init__(self, session_id: UUID, client: aiohttp.ClientSession):
        super().__init__(instructions="Read the intake service's prompts to the caller.")
        self.session_id = session_id
        self.client = client

    async def on_enter(self):
        self.session.say(GREETING, allow_interruptions=True)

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


@server.rtc_session(agent_name="insureops-intake")
async def entrypoint(ctx: JobContext):
    prefix, separator, identifier = ctx.room.name.partition("-")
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
    session = AgentSession(
        stt=deepgram.STT(model="nova-3", language="en-US", smart_format=True),
        tts=deepgram.TTS(model="aura-2-thalia-en"),
        vad=silero.VAD.load(),
        turn_detection="vad",
    )
    await session.start(agent=IntakeAgent(session_id, client), room=ctx.room)
    await ctx.connect()


if __name__ == "__main__":
    cli.run_app(server)
