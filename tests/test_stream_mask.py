"""A known vault value split across streamed text and speech must stay masked at every boundary."""

import asyncio

import pytest

from app.session import Session
from app.speech import Voice as ReplyVoice
from tests.conftest import make_agent, say, send_turn
from tests.test_speech import Voice, kinds

LONG_SEP = " , - . / "  # Between every character, a 12-digit value spans over 100 raw characters.


def stretched(value, sep=LONG_SEP):
    return sep.join(value)


def assert_streaming_never_leaks(session, full):
    """At every split of full, the streaming prefix is a prefix of the final masked text and only grows."""
    final = session.mask_vault(full)
    shown = ""
    for cut in range(len(full) + 1):
        streamed = session.mask_prefix(full[:cut], streaming=True)
        assert final.startswith(streamed), (cut, streamed, final)
        assert streamed.startswith(shown), (cut, streamed, shown)
        shown = streamed
    assert final.startswith(shown)
    return final


@pytest.mark.parametrize(("kind", "value"), [
    ("aadhaar", "234567890124"),
    ("pan", "ABCDP1234F"),
    ("bank_account", "9000000000012345"),
])
def test_streaming_holds_a_secure_value_from_its_first_character_whatever_the_separators(kind, value):
    session = Session()
    session.store_vault(kind, value)
    written = value.lower() if kind == "pan" else value
    for full in (
        f"The number is {stretched(written)} and it stays private here.",
        f"Again {stretched(written)} and once more {stretched(written)} please.",
    ):
        final = assert_streaming_never_leaks(session, full)
        assert "HIDDEN" in final and value not in final and stretched(written[:4]) not in final
    # A prefix that diverges is ordinary text: it streams once it can no longer become the value.
    diverging = f"It starts {stretched(written[:4])}9999, then the number is {stretched(written)} now."
    final = assert_streaming_never_leaks(session, diverging)
    assert "HIDDEN" in final and value not in final and stretched(written[:4]) in final
    # Well past 64 raw characters into the value, nothing of it has been released yet.
    partial = f"The number is {stretched(written[:8])}"
    assert len(stretched(written[:8])) > 64
    assert session.mask_prefix(partial, streaming=True) == "The number is "


def test_streaming_holds_retired_and_overlapping_secure_values():
    session = Session()
    session.store_vault("aadhaar", "234567890124")
    session.store_vault("aadhaar", "987654321098")  # The first number is retired, and stays masked.
    for value in ("234567890124", "987654321098"):
        final = assert_streaming_never_leaks(session, f"Old or new, the number is {stretched(value)} here.")
        assert "HIDDEN" in final and value not in final
    session.retire("aadhaar")
    assert_streaming_never_leaks(session, f"Still private: {stretched('987654321098')}.")

    overlapping = Session()
    overlapping.store_vault("aadhaar", "234567890124")
    overlapping.store_vault("bank_account", "234567890")  # The account number starts the Aadhaar number.
    final = assert_streaming_never_leaks(overlapping, f"The number is {stretched('234567890124')} here.")
    assert final.count("HIDDEN") == 1 and "234567890124" not in final

    repeated = Session()
    repeated.store_vault("aadhaar", "111111111111")
    repeated.store_vault("bank_account", "111111111")
    final = assert_streaming_never_leaks(
        repeated, f"Ones: {stretched('111111111111')} and 2 {stretched('111111111111')}."
    )
    assert final.count("HIDDEN") == 2 and "111111111111" not in final


def test_interruption_does_not_flush_a_held_partial_number_to_the_bubble_or_history():
    async def run():
        events = []

        async def send(event):
            events.append(event)

        session = Session()
        session.store_vault("aadhaar", "234567890124")
        reply = ReplyVoice(send, session, None, live=False).reply()
        await reply.feed("The number is ")
        await reply.feed(stretched("२३४५६७८९०"))  # Alternate numeral script, still a known prefix.
        reply.cancel()
        text, _ = await reply.finish()
        assert text == "The number is"  # This is what the model history receives.
        assert events[-1]["type"] == "assistant" and events[-1]["text"] == text
        assert "".join(e["text"] for e in events if e["type"] == "assistant_delta") == text + " "

    asyncio.run(run())


def test_streaming_releases_ordinary_text_at_once_when_no_secure_value_is_arriving():
    session = Session()
    session.store_vault("aadhaar", "234567890124")
    for text in ("Hi there.", "Hello, please keep your documents ready.",
                 "Your PIN is 421301 and the shop opens at nine in the morning."):
        assert session.mask_prefix(text, streaming=True) == text


@pytest.mark.parametrize(("kind", "value", "written"), [
    ("aadhaar", "234567890124", None),
    ("pan", "ABCDP1234F", "abcdp1234f"),
    ("bank_account", "9000000000012345", None),
])
def test_a_long_separator_secure_value_is_masked_in_deltas_and_speech(ws_client, kind, value, written):
    written = written or value
    reply = (f"I noted it carefully for your form today. The number is {stretched(written)}. "
             "Please keep it private and do not type it in chat again.")
    speech = Voice()
    agent, _ = make_agent(say("Secure box noted."), say(reply))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "secure_value", kind=kind, value=value)
        spoken_before = len(speech.spoken)
        events = send_turn(socket, "user_text", text="kya number sahi hai?")
    final = next(event for event in events if event["type"] == "assistant")
    deltas = "".join(event["text"] for event in events if event["type"] == "assistant_delta")
    spoken = [text for text, _ in speech.spoken[spoken_before:]]
    assert final["text"] == deltas.strip()
    assert "HIDDEN" in final["text"] and value not in final["text"] and written not in final["text"]
    assert stretched(written[:4]) not in deltas and stretched(written[:4]) not in " ".join(spoken)
    assert " ".join(spoken) == final["text"]  # Fake TTS only ever received the masked sentences.
    assert len([event for event in events if event["type"] == "assistant_delta"]) > 3
    assert kinds(events).index("audio_chunk") < kinds(events).index("assistant")
