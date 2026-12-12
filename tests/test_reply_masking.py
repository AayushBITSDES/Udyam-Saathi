"""A spoken reply whose masking reaches back into text already streamed and spoken."""

from app.numbers import number_digits
from tests.conftest import make_agent, say, send_turn
from tests.test_speech import Voice


def test_a_reply_whose_masking_reaches_back_still_speaks_the_rest_masked(ws_client):
    # "nine" is spoken before the rest of the Aadhaar arrives; once masking rewrites it, the voice goes on from
    # there with the masked text, so the owner still hears the question and never the other digits.
    speech = Voice()
    reply = ("Your Aadhaar begins with nine. After that, reading slowly from the photo you sent a while ago, I see "
             "eight seven six five four three two one zero nine eight. Is that right?")
    agent, _ = make_agent(say("Got it."), say(reply))
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "secure_value", kind="aadhaar", value="987654321098")
        before = len(speech.spoken)
        events = send_turn(socket, "user_text", text="check it")
    spoken = [text for text, _ in speech.spoken[before:]]
    final = next(event for event in events if event["type"] == "assistant")
    assert "AADHAAR HIDDEN" in final["text"] and spoken[0] == "Your Aadhaar begins with nine."
    assert spoken[-1].endswith("Is that right?") and not number_digits(" ".join(spoken[1:]))
