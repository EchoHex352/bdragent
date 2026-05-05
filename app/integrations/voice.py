"""Twilio voice integration with Whisper-backed transcription.

The agent runs in MOCK mode when Twilio credentials are absent so demos
work without provisioning a phone number, but the production code path is
identical: Twilio places the call, posts to /twilio/voice for TwiML, streams
recording webhooks to /twilio/recording, and we transcribe via Whisper.
"""
from __future__ import annotations

import base64
import logging
import uuid
from dataclasses import dataclass
from typing import Optional

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


@dataclass
class CallResult:
    sid: str
    status: str
    mock: bool


class VoiceClient:
    def __init__(self) -> None:
        self.settings = get_settings()
        self._twilio = None
        if self.settings.twilio_enabled:
            from twilio.rest import Client

            self._twilio = Client(
                self.settings.twilio_account_sid,
                self.settings.twilio_auth_token,
            )

    def place_call(self, to_number: str, twiml_url: Optional[str] = None) -> CallResult:
        if not self._twilio:
            sid = f"MOCK-{uuid.uuid4().hex[:12]}"
            logger.info("[mock voice] would call %s, sid=%s", to_number, sid)
            return CallResult(sid=sid, status="queued", mock=True)

        url = twiml_url or f"{self.settings.public_base_url}/api/twilio/voice"
        call = self._twilio.calls.create(
            to=to_number,
            from_=self.settings.twilio_from_number,
            url=url,
            record=True,
            recording_status_callback=f"{self.settings.public_base_url}/api/twilio/recording",
        )
        return CallResult(sid=call.sid, status=call.status, mock=False)


class WhisperClient:
    """Speech-to-text via OpenAI Whisper or a local whisper.cpp server."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._openai = None
        if self.settings.openai_api_key:
            from openai import OpenAI

            self._openai = OpenAI(api_key=self.settings.openai_api_key)

    async def transcribe_url(self, audio_url: str) -> str:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.get(audio_url)
            resp.raise_for_status()
            return self._transcribe_bytes(resp.content, filename="recording.wav")

    async def transcribe_b64(self, audio_b64: str) -> str:
        return self._transcribe_bytes(base64.b64decode(audio_b64), filename="recording.wav")

    def _transcribe_bytes(self, audio_bytes: bytes, filename: str = "recording.wav") -> str:
        if self.settings.whisper_local_url:
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(
                    f"{self.settings.whisper_local_url}/inference",
                    files={"file": (filename, audio_bytes, "audio/wav")},
                )
                resp.raise_for_status()
                data = resp.json()
                return data.get("text", "").strip()

        if self._openai:
            import io

            buf = io.BytesIO(audio_bytes)
            buf.name = filename
            transcript = self._openai.audio.transcriptions.create(
                model=self.settings.whisper_model,
                file=buf,
            )
            return getattr(transcript, "text", "").strip()

        # Mock fallback — returns a deterministic placeholder so flows still
        # exercise downstream code (sentiment, NLU, etc.) during demos.
        return (
            "[mock transcription] Hi, yes this is the prospect. I'm interested "
            "in the Silverado you have on your lot. Can we schedule a test drive?"
        )


def synthesize_speech_twiml(message: str, voice: str = "Polly.Joanna-Neural") -> str:
    """Render a TwiML response that speaks `message` and gathers a reply.

    Twilio plays the TTS, records the caller's response, and POSTs the audio
    back to our recording webhook for Whisper transcription.
    """
    safe = (
        message.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    settings = get_settings()
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="{voice}">{safe}</Say>
    <Record
        maxLength="60"
        playBeep="true"
        trim="trim-silence"
        action="{settings.public_base_url}/api/twilio/voice/turn"
        recordingStatusCallback="{settings.public_base_url}/api/twilio/recording"
        transcribe="false"
    />
    <Say voice="{voice}">Sorry, I didn't catch that. Goodbye.</Say>
</Response>
""".strip()
