"""Sarvam speech and document responses, with the HTTP client faked."""

import asyncio
import base64
import json
from io import BytesIO
from zipfile import ZipFile

import httpx

from app.main import document_note
from app.sarvam import SarvamClient
from app.session import Session
from app.tools import ToolRunner


def test_speech_and_ocr_responses_are_parsed():
    archive = BytesIO()
    with ZipFile(archive, "w") as zip_file:
        zip_file.writestr("pages/001.md", "NAME: Sunita Devi\n| Account Number | 90000000000 |\nIFSC: DEMO0000042")
    paths = []

    def handle_req(request):
        assert request.headers["api-subscription-key"] == "fixture-key"
        paths.append(request.url.path)
        match request.url.path:
            case "/speech-to-text":
                assert b"saaras:v3" in request.content and b"transcribe" in request.content
                return httpx.Response(200, json={"transcript": "haan", "language_code": "hi-IN"})
            case "/text-to-speech":
                payload = json.loads(request.content)
                assert len(payload["text"]) == 1500
                assert payload["language_code"] == "hi-IN" and payload["output_audio_codec"] == "mp3"
                return httpx.Response(200, json={"audios": [base64.b64encode(part).decode() for part in (b"a", b"b")]})
            case "/doc-ai/v1/job/parse":
                assert b"image/png" in request.content
                return httpx.Response(200, json={"job_id": "mock"})
            case "/doc-ai/v1/job/mock/status":
                return httpx.Response(200, json={"status": "completed"})
            case "/doc-ai/v1/job/mock/results":
                assert request.url.params["format"] == "md"
                return httpx.Response(200, content=archive.getvalue())
        raise AssertionError(request.url.path)

    async def run():
        events = []

        async def send(event):
            events.append(event)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handle_req)) as http:
            sarvam = SarvamClient("fixture-key", http)
            assert await sarvam.stt(b"voice", "audio/webm;codecs=opus") == ("haan", "hi-IN")
            assert await sarvam.tts("a" * 1600, "hi") == b"ab"
            fields = await sarvam.ocr(b"photo", "image/png", "passbook")
        session = Session()
        note = await document_note(session, send, "passbook", fields)
        assert "90000000000" not in note
        assert "Sunita Devi" in note and "DEMO0000042" in note and "[BANK ACCOUNT ✓" in note
        assert events == [{"type": "field", "name": "bank_account", "status": "pending", "display": "XXXX XXXX 0000"}]
        assert (await ToolRunner(session, send).run("fill_portal", {"names": ["bank_account"]})).startswith("refused:")

    asyncio.run(run())
    assert paths[-3:] == ["/doc-ai/v1/job/parse", "/doc-ai/v1/job/mock/status", "/doc-ai/v1/job/mock/results"]
