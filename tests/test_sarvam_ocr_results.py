"""OCR /results limits (F016): the body is streamed and counted as it arrives, gzip expansion
(content-encoding and gzip body) is bounded, and oversize rejects with a safe message."""

import asyncio
import gzip
import json
from io import BytesIO
from zipfile import ZipFile

import httpx
import pytest

from app import sarvam
from app.sarvam import SarvamClient, SarvamError, result_text

SECRET = "SECRET-MARKER-12345"
TOO_LARGE = "Sarvam returned a document that is too large."
UNREADABLE = "Sarvam returned an unreadable document."
MARKDOWN = b"Name: Sunita Devi\nIFSC: DEMO0000042"


class ChunkStream(httpx.AsyncByteStream):
    """A results body fed chunk by chunk, recording how far the reader got."""

    def __init__(self, chunks):
        self.chunks = chunks
        self.yielded = 0
        self.closed = False

    async def __aiter__(self):
        try:
            for chunk in self.chunks:
                self.yielded += 1
                yield chunk
        finally:
            self.closed = True

    async def aclose(self):
        self.closed = True


def zip_bytes(pages: dict[str, str]) -> bytes:
    archive = BytesIO()
    with ZipFile(archive, "w") as zip_file:
        for name, text in pages.items():
            zip_file.writestr(name, text)
    return archive.getvalue()


def run_ocr(make_results) -> dict:
    def handle(request):
        if request.url.path.endswith("/parse"):
            return httpx.Response(200, json={"job_id": "mock"})
        if request.url.path.endswith("/status"):
            return httpx.Response(200, json={"status": "completed"})
        if request.url.path.endswith("/results"):
            return make_results()
        raise AssertionError(request.url.path)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            return await SarvamClient("fixture-key", http).ocr(b"photo", "image/png", "passbook")

    return asyncio.run(run())


@pytest.mark.parametrize("body", [
    MARKDOWN,
    json.dumps({"result": MARKDOWN.decode()}).encode(),
    zip_bytes({"pages/001.md": MARKDOWN.decode()}),
], ids=["plain", "json", "zip"])
def test_legit_plain_json_and_zip_results_still_parse(body):
    assert run_ocr(lambda: httpx.Response(200, content=body)) == {
        "name": "Sunita Devi", "ifsc": "DEMO0000042",
    }


@pytest.mark.parametrize("headers", [{}, {"Content-Length": "10"}], ids=["no-length", "lying-length"])
def test_oversize_stream_stops_reading_and_closes(monkeypatch, headers):
    monkeypatch.setattr(sarvam, "MAX_RESULT_BYTES", 64)
    chunks = [(SECRET.encode() + b"\n").ljust(32, b"x")] + [b"x" * 32] * 9
    stream = ChunkStream(chunks)
    with pytest.raises(SarvamError) as excinfo:
        run_ocr(lambda: httpx.Response(200, stream=stream, headers=headers))
    assert str(excinfo.value) == TOO_LARGE
    assert SECRET not in str(excinfo.value)
    assert 0 < stream.yielded < len(chunks)
    assert stream.closed


def test_declared_length_over_limit_is_rejected_before_reading(monkeypatch):
    monkeypatch.setattr(sarvam, "MAX_RESULT_BYTES", 64)
    stream = ChunkStream([b"x" * 32] * 5)
    with pytest.raises(SarvamError) as excinfo:
        run_ocr(lambda: httpx.Response(200, stream=stream, headers={"Content-Length": "1000000"}))
    assert str(excinfo.value) == TOO_LARGE
    assert stream.yielded == 0
    assert stream.closed


def test_http_gzip_content_encoding_bomb_is_rejected(monkeypatch):
    monkeypatch.setattr(sarvam, "MAX_RESULT_BYTES", 256)
    compressed = gzip.compress(SECRET.encode() + b"A" * 8192)
    stream = ChunkStream([compressed[i:i + 16] for i in range(0, len(compressed), 16)])
    with pytest.raises(SarvamError) as excinfo:
        run_ocr(lambda: httpx.Response(200, stream=stream, headers={"Content-Encoding": "gzip"}))
    assert str(excinfo.value) == TOO_LARGE
    assert SECRET not in str(excinfo.value)


def test_http_gzip_limits_wire_bytes_even_when_decoded_text_is_small(monkeypatch):
    compressed = gzip.compress(MARKDOWN)
    assert len(compressed) > len(MARKDOWN)
    monkeypatch.setattr(sarvam, "MAX_RESULT_BYTES", len(MARKDOWN))
    stream = ChunkStream([compressed])  # No Content-Length; the wire limit alone must reject this.
    with pytest.raises(SarvamError) as excinfo:
        run_ocr(lambda: httpx.Response(200, stream=stream, headers={"Content-Encoding": "gzip"}))
    assert str(excinfo.value) == TOO_LARGE
    assert stream.closed


def test_corrupt_http_gzip_is_rejected_without_showing_payload():
    stream = ChunkStream([SECRET.encode()])
    with pytest.raises(SarvamError) as excinfo:
        run_ocr(lambda: httpx.Response(200, stream=stream, headers={"Content-Encoding": "gzip"}))
    assert str(excinfo.value) == UNREADABLE
    assert stream.closed


def test_gzip_body_bomb_is_rejected(monkeypatch):
    monkeypatch.setattr(sarvam, "MAX_RESULT_BYTES", 256)
    body = gzip.compress(SECRET.encode() + b"A" * 100000)
    assert len(body) < 256  # the wire bytes fit; the expansion does not
    with pytest.raises(SarvamError) as excinfo:
        run_ocr(lambda: httpx.Response(200, content=body))
    assert str(excinfo.value) == TOO_LARGE
    assert SECRET not in str(excinfo.value)


@pytest.mark.parametrize("mode", ["body", "encoding", "body-zip"])
def test_legit_gzip_flows_still_parse(monkeypatch, mode):
    monkeypatch.setattr(sarvam, "MAX_RESULT_BYTES", 4096)
    data = zip_bytes({"001.md": MARKDOWN.decode()}) if mode == "body-zip" else MARKDOWN
    headers = {"Content-Encoding": "gzip"} if mode == "encoding" else {}
    stream = ChunkStream([gzip.compress(data)])
    assert run_ocr(lambda: httpx.Response(200, stream=stream, headers=headers))["name"] == "Sunita Devi"


def test_result_at_limit_passes_and_over_limit_is_rejected(monkeypatch):
    body = b"Name: Sunita Devi\n"
    monkeypatch.setattr(sarvam, "MAX_RESULT_BYTES", len(body))
    assert run_ocr(lambda: httpx.Response(200, content=body)) == {"name": "Sunita Devi"}
    monkeypatch.setattr(sarvam, "MAX_RESULT_BYTES", len(body) - 1)
    with pytest.raises(SarvamError) as excinfo:
        run_ocr(lambda: httpx.Response(200, content=body))
    assert str(excinfo.value) == TOO_LARGE
    monkeypatch.setattr(sarvam, "MAX_RESULT_BYTES", 8)
    with pytest.raises(SarvamError):
        result_text(b"123456789")


def test_corrupt_gzip_body_is_unreadable_without_leaking_text():
    with pytest.raises(SarvamError) as excinfo:
        result_text(b"\x1f\x8bgarbage" + SECRET.encode())
    assert str(excinfo.value) == UNREADABLE
    assert SECRET not in str(excinfo.value)


def test_existing_markdown_cap_still_truncates_zip_and_plain(monkeypatch):
    monkeypatch.setattr(sarvam, "MAX_MARKDOWN_BYTES", 8)
    monkeypatch.setattr(sarvam, "MAX_RESULT_BYTES", 1_000_000)
    assert result_text(zip_bytes({"001.md": MARKDOWN.decode()})) == "Name: Su"
    assert result_text(MARKDOWN) == "Name: Su"
