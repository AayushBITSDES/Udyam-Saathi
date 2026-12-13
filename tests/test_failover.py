"""Model failover (LLM_FALLBACK=1): a turn the first model fails or stalls on, before it has said anything, is
answered by the other provider with the same history; once words are out, an error ends the turn as before."""

import asyncio
import logging
from types import SimpleNamespace

import pytest
from openai import APIConnectionError

from app import main
from app.agent import SARVAM_BASE_URL, Agent, LLMConfig, fallback_config, llm_config
from tests.conftest import FakeResponses, FakeStream, calls, function_call, say, send_turn, stream_events

OPENAI = LLMConfig("openai", "o", None, "gpt-6-luna", "low", None)
SARVAM = LLMConfig("sarvam", "s", SARVAM_BASE_URL, "glm5.3-flash", "low", 4096)
KEYS = ("OPENAI_API_KEY", "SARVAM_API_KEY", "OPENAI_MODEL", "LLM_PROVIDER", "LLM_MODEL", "LLM_REASONING",
        "LLM_BASE_URL", "LLM_MAX_OUTPUT_TOKENS", "LLM_FALLBACK", "LLM_FALLBACK_MODEL", "LLM_FAILOVER_S")


@pytest.fixture
def clean_env(monkeypatch):
    for name in KEYS:
        monkeypatch.delenv(name, raising=False)


class Down:
    """A provider that is down: every request fails, as the SDK reports a refused connection."""

    def __init__(self):
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        raise APIConnectionError(request=None, message="Private business details")


class Hung:
    """A provider that accepts the request and never answers."""

    def __init__(self):
        self.calls, self.cancelled = [], 0

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            self.cancelled += 1
            raise


def pair(primary, backup, *, after=15.0) -> Agent:
    agent = Agent(SimpleNamespace(responses=primary), config=OPENAI,
                  fallback=(SimpleNamespace(responses=backup), SARVAM))
    agent.failover_after = after
    return agent


def stats(events):
    """Who answered, without the response times (tests/test_response_times.py covers those)."""
    return [
        {key: value for key, value in event.items() if not key.endswith("_ms")}
        for event in events if event["type"] == "ai_stats"
    ]


@pytest.mark.parametrize(("env", "provider", "model"), [
    ({"OPENAI_API_KEY": "o", "SARVAM_API_KEY": "s"}, "sarvam", "glm5.3-flash"),
    ({"OPENAI_API_KEY": "o", "SARVAM_API_KEY": "s", "LLM_PROVIDER": "sarvam"}, "openai", "gpt-6-luna"),
    ({"OPENAI_API_KEY": "o", "SARVAM_API_KEY": "s", "LLM_MODEL": "gpt-6-luna-mini"}, "sarvam", "glm5.3-flash"),
    ({"OPENAI_API_KEY": "o", "SARVAM_API_KEY": "s", "LLM_FALLBACK_MODEL": "deepseekv4.1-flash-1017"},
     "sarvam", "deepseekv4.1-flash-1017"),
])
def test_the_backup_is_the_other_provider_on_its_own_defaults(clean_env, monkeypatch, env, provider, model):
    monkeypatch.setenv("LLM_FALLBACK", "1")
    monkeypatch.setenv("LLM_BASE_URL", "https://proxy.example/v1")  # The first provider's endpoint only.
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    backup = fallback_config(llm_config())
    assert (backup.provider, backup.model) == (provider, model)
    assert backup.api_key == ("s" if provider == "sarvam" else "o")
    assert backup.base_url == (SARVAM_BASE_URL if provider == "sarvam" else None)
    assert backup.max_output_tokens == (4096 if provider == "sarvam" else None)


@pytest.mark.parametrize("env", [
    {"OPENAI_API_KEY": "o", "SARVAM_API_KEY": "s"},  # No LLM_FALLBACK=1: off means no change.
    {"OPENAI_API_KEY": "o", "LLM_FALLBACK": "1"},  # Only one key.
    {"SARVAM_API_KEY": "s", "LLM_FALLBACK": "1"},
    {"LLM_FALLBACK": "1"},
])
def test_no_backup_without_the_flag_and_both_keys(clean_env, monkeypatch, env):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert fallback_config(llm_config()) is None


def test_config_names_the_backup_and_the_server_opens_its_client(clean_env, ws_client, monkeypatch):
    made = []

    class FakeClient:
        def __init__(self, **kwargs):
            made.append(kwargs)
            self.responses = SimpleNamespace()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setenv("OPENAI_API_KEY", "o")
    monkeypatch.setenv("SARVAM_API_KEY", "s")
    monkeypatch.setenv("LLM_FALLBACK", "1")
    monkeypatch.setattr(main, "AsyncOpenAI", FakeClient)
    with ws_client() as client:
        config = client.get("/api/config").json()
        agent = main.app.state.assistant
    assert config["provider"] == "openai" and config["fallback"] == "sarvam"
    assert [kwargs["api_key"] for kwargs in made] == ["o", "s"] and made[1]["base_url"] == SARVAM_BASE_URL
    assert [backend.config.provider for backend in agent.backends] == ["openai", "sarvam"]
    monkeypatch.delenv("LLM_FALLBACK")
    with ws_client() as client:
        assert client.get("/api/config").json()["fallback"] == ""
        assert len(main.app.state.assistant.backends) == 1


@pytest.fixture
def server_log(caplog):
    """The agent logs on uvicorn.error, which a live uvicorn server (the browser tests) sets to warnings only
    and stops propagating."""
    log = logging.getLogger("uvicorn.error")
    log.addHandler(caplog.handler)
    with caplog.at_level(logging.INFO), caplog.at_level(logging.INFO, logger="uvicorn.error"):
        yield caplog
    log.removeHandler(caplog.handler)


def test_a_failed_model_hands_the_turn_to_the_backup_and_stays_last_for_a_while(ws_client, server_log):
    caplog = server_log
    primary = Down()
    backup = FakeResponses(say("Namaste! Aapka business kya hai?"), say("Accha, tiffin service."))
    agent = pair(primary, backup)
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        first = send_turn(socket, "user_text", text="Private business details")
        second = send_turn(socket, "user_text", text="tiffin service")
    assert "error" not in [event["type"] for event in first + second]
    assert next(e for e in first if e["type"] == "assistant")["text"] == "Namaste! Aapka business kya hai?"
    assert stats(first) == [{"type": "ai_stats", "provider": "sarvam", "model": "glm5.3-flash",
                             "failover": {"from": "openai", "reason": "error"}}]
    # The backup got the same request on its own model, and keeps the plain-text history next turn.
    assert backup.calls[0]["model"] == "glm5.3-flash" and backup.calls[0]["max_output_tokens"] == 4096
    assert backup.calls[0]["input"][-1] == {"role": "user", "content": "Private business details"}
    assert [item["role"] for item in backup.calls[1]["input"][:2]] == ["user", "assistant"]
    # Within the cool-down the failed model is tried last, so the next turn has no wait and no second failure.
    assert len(primary.calls) == 1
    assert stats(second) == [{"type": "ai_stats", "provider": "sarvam", "model": "glm5.3-flash"}]
    assert "llm_failover from=openai to=sarvam reason=error" in caplog.text
    assert "Private business details" not in caplog.text and "tiffin" not in caplog.text


def test_the_first_model_comes_back_after_its_cool_down(ws_client):
    agent = pair(Down(), FakeResponses(say("Namaste!")))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "user_text", text="namaste")
        agent.backends[0].down_until = 0.0
        agent.backends[0].client.responses = FakeResponses(say("Phir se namaste."))
        events = send_turn(socket, "user_text", text="namaste")
    assert stats(events) == [{"type": "ai_stats", "provider": "openai", "model": "gpt-6-luna"}]


def test_a_model_that_says_nothing_by_the_deadline_is_cut_off(ws_client):
    primary = Hung()
    backup = FakeResponses(say("Namaste! Main sun raha hoon."))
    agent = pair(primary, backup, after=0.2)
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="namaste")
    assert primary.cancelled == 1
    assert next(e for e in events if e["type"] == "assistant")["text"] == "Namaste! Main sun raha hoon."
    assert stats(events)[0]["failover"] == {"from": "openai", "reason": "stall"}


class Stalls:
    """Starts the reply, then hangs: the owner has already heard words."""

    def __init__(self):
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        message = SimpleNamespace(type="message", phase=None, content=[])
        return SlowAfterWords([
            SimpleNamespace(type="response.output_item.added", item=message),
            SimpleNamespace(type="response.output_text.delta", delta="Namaste ji, ek minute. "),
            SimpleNamespace(type="response.output_text.delta", delta="Aapka naam?"),
            SimpleNamespace(type="response.completed", response=say("Namaste ji, ek minute. Aapka naam?")),
        ])


class SlowAfterWords(FakeStream):
    def __init__(self, events):
        super().__init__(events)
        self.sent = 0

    async def __anext__(self):
        self.sent += 1
        if self.sent == 3:
            await asyncio.sleep(0.4)  # Well past the 0.1 s deadline, with words already out.
        return await super().__anext__()


def test_a_slow_reply_that_has_started_speaking_is_not_cut_off(ws_client):
    backup = FakeResponses()
    agent = pair(Stalls(), backup, after=0.1)
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="namaste")
    assert next(e for e in events if e["type"] == "assistant")["text"] == "Namaste ji, ek minute. Aapka naam?"
    assert backup.calls == [] and "failover" not in stats(events)[0]


def test_an_error_after_words_are_out_ends_the_turn_as_before(ws_client):
    words = [
        SimpleNamespace(type="response.output_item.added", item=SimpleNamespace(type="message", phase=None, content=[])),
        SimpleNamespace(type="response.output_text.delta", delta="Namaste ji, "),
        SimpleNamespace(type="response.failed", response=None),
    ]

    class Breaks:
        async def create(self, **kwargs):
            return FakeStream(iter(words))

    backup = FakeResponses()
    agent = pair(Breaks(), backup)
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="namaste")
        error = socket.receive_json()
    assert error["type"] == "error" and backup.calls == [] and stats(events) == []


def test_a_round_after_tool_calls_moves_over_without_running_the_tools_again(ws_client):
    class ThenDown:
        def __init__(self):
            self.calls = []
            self.first = calls(function_call("save_field", name="business_name", value="Sunita Catering"))
            self.first.output.insert(0, SimpleNamespace(type="reasoning", id="rs_1", encrypted_content="openai-only"))

        async def create(self, **kwargs):
            self.calls.append(kwargs)
            if len(self.calls) == 1:
                return FakeStream(stream_events(self.first))
            raise APIConnectionError(request=None, message="down")

    primary = ThenDown()
    backup = FakeResponses(say("Sunita Catering, likh liya."))
    agent = pair(primary, backup)
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="Sunita Catering")
    fields = [event for event in events if event["type"] == "field"]
    assert [field["name"] for field in fields] == ["business_name"]  # Saved once, by the first model's call.
    sent = backup.calls[0]["input"]
    assert not [item for item in sent if item.get("type") == "reasoning"]
    assert [item["type"] for item in sent if item.get("type")] == ["function_call", "function_call_output"]
    assert stats(events)[0]["provider"] == "sarvam"


def test_both_models_down_is_the_usual_error(ws_client):
    agent = pair(Down(), Down())
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="namaste", id="t1")
        error = socket.receive_json()
    assert error == {"type": "error", "message": "The AI couldn't reply. Please try again.", "id": "t1"}
    assert stats(events) == []


def test_one_model_reports_who_answered(ws_client):
    agent = Agent(SimpleNamespace(responses=FakeResponses(say("Namaste!"))), config=OPENAI)
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="namaste")
    assert stats(events) == [{"type": "ai_stats", "provider": "openai", "model": "gpt-6-luna"}]


# ------------------------------------------------------------------------------------------------------------
# Cancelling the turn (Reset, a disconnect) while a round waits or closes never starts the backup, and a turn
# stays on one provider, so encrypted reasoning only goes back to the provider that wrote it.

class SlowClose:
    """Never answers; closing its stream takes until `gate` opens."""

    def __init__(self):
        self.calls, self.closing, self.gate, self.closed = [], asyncio.Event(), asyncio.Event(), 0

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        owner = self

        class Stream:
            def __aiter__(self):
                return self

            async def __anext__(self):
                await asyncio.sleep(3600)

            async def close(self):
                owner.closing.set()
                await owner.gate.wait()
                owner.closed += 1

        return Stream()


def run_turn(agent):
    from app.session import Session

    async def send(event):
        pass

    return asyncio.create_task(agent.turn(Session(), send, "namaste", owner_text=True))


@pytest.mark.parametrize("when", ["waiting", "closing"])
def test_a_cancelled_turn_closes_the_stream_and_never_starts_the_backup(when):
    async def go():
        primary, backup = SlowClose(), FakeResponses(say("Namaste!"))
        agent = pair(primary, backup, after=0.05 if when == "closing" else 30)
        turn = run_turn(agent)
        if when == "closing":
            await primary.closing.wait()  # Past the deadline: the stalled stream is closing.
        else:
            while not primary.calls:
                await asyncio.sleep(0.01)
        turn.cancel()
        await asyncio.sleep(0.05)
        still_running = not turn.done()  # It waits for the stream to finish closing.
        primary.gate.set()
        with pytest.raises(asyncio.CancelledError):
            await turn
        return still_running, primary.closed, backup.calls

    still_running, closed, backup_calls = asyncio.run(go())
    assert closed == 1 and backup_calls == []
    assert still_running


def test_a_turn_stays_on_the_model_that_answered_its_first_round(ws_client):
    class Backup(FakeResponses):
        async def create(self, **kwargs):
            if not self.calls:
                agent.backends[0].down_until = 0.0  # The first model's cool-down ends mid-turn.
            return await super().create(**kwargs)

    first_round = calls(function_call("save_field", name="business_name", value="Sunita Catering"))
    first_round.output.insert(0, SimpleNamespace(type="reasoning", id="rs_b", encrypted_content="sarvam-only"))
    primary, backup = Down(), Backup(first_round, say("Likh liya."))
    agent = pair(primary, backup)
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="Sunita Catering")
    assert len(primary.calls) == 1 and len(backup.calls) == 2
    reasoning = [item for item in backup.calls[1]["input"] if item.get("type") == "reasoning"]
    assert [item["encrypted_content"] for item in reasoning] == ["sarvam-only"]  # Back to its own provider.
    assert stats(events)[0]["provider"] == "sarvam"


def test_barge_in_during_silent_primary_stops_without_starting_backup_and_next_turn_runs(ws_client):
    """Barge-in (`interrupt`) while primary is silent cancels primary immediately, never invokes the
    backup, does not cool down primary, and lets the next owner turn run without waiting."""

    class FirstHangsThenAnswers:
        def __init__(self):
            self.calls, self.cancelled = [], 0

        async def create(self, **kwargs):
            self.calls.append(kwargs)
            if len(self.calls) == 1:
                try:
                    await asyncio.sleep(3600)
                except asyncio.CancelledError:
                    self.cancelled += 1
                    raise
            return FakeStream(stream_events(say("Ji, Sunita ji.")))

    primary = FirstHangsThenAnswers()
    backup = Hung()
    agent = pair(primary, backup, after=0.3)
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "user_text", "text": "namaste"})
        while socket.receive_json()["type"] != "ai_view":
            pass
        socket.send_json({"type": "interrupt"})
        first = []
        while (event := socket.receive_json()) != {"type": "thinking", "on": False}:
            first.append(event)
        second = send_turn(socket, "user_text", text="mera naam Sunita hai")
    assert primary.cancelled == 1
    assert backup.calls == []  # No backup request for the interrupted turn.
    assert agent.backends[0].down_until == 0.0  # Interruption is not a provider outage.
    assert "assistant" not in [e["type"] for e in first] and stats(first) == []
    assert next(e for e in second if e["type"] == "assistant")["text"] == "Ji, Sunita ji."
    assert stats(second) == [{"type": "ai_stats", "provider": "openai", "model": "gpt-6-luna"}]


def test_barge_in_while_stalled_primary_is_closing_never_starts_backup():
    """If the owner barges in while a timed-out primary stream is still closing, failover is suppressed."""

    async def go():
        from app.session import Session
        from app.speech import Voice

        primary, backup = SlowClose(), FakeResponses(say("Backup reply"))
        agent = pair(primary, backup, after=0.05)
        session = Session()

        async def send(_event):
            pass

        voice = Voice(send, session, None, live=True)
        task = asyncio.create_task(agent.turn(session, send, "namaste", owner_text=True, voice=voice))
        await primary.closing.wait()  # Deadline elapsed; stream is mid-close.
        session.reply.cancel()  # Owner barges in before close finishes.
        primary.gate.set()
        text, _ = await task
        return text, primary.closed, backup.calls

    text, closed, backup_calls = asyncio.run(go())
    assert text == "" and closed == 1 and backup_calls == []


def test_parent_cancel_while_draining_stop_on_timeout_never_starts_backup():
    """Reset/disconnect (`turn.cancel()`) firing while `_attempt` drains its cancelled `stop` waiter after
    a primary timeout must NOT be swallowed: the turn raises CancelledError, closes primary, and never
    starts the backup."""

    class CancelParentOnStopCancel(asyncio.Event):
        def __init__(self):
            super().__init__()
            self.parent: asyncio.Task | None = None

        async def wait(self):
            try:
                return await super().wait()
            except asyncio.CancelledError:
                if self.parent is not None:
                    self.parent.cancel()
                raise

    async def go():
        from app.session import Session
        from app.speech import Voice

        primary, backup = SlowClose(), Hung()
        agent = pair(primary, backup, after=0.03)
        session = Session()

        async def send(_event):
            pass

        voice = Voice(send, session, None, live=True)
        orig_reply = voice.reply
        stop_event = CancelParentOnStopCancel()

        def hooked_reply():
            reply = orig_reply()
            reply.interrupted = stop_event
            return reply

        voice.reply = hooked_reply
        turn = asyncio.create_task(agent.turn(session, send, "namaste", owner_text=True, voice=voice))
        stop_event.parent = turn
        await primary.closing.wait()  # Timeout fired -> stop cancelled -> turn.cancel() ran -> primary closing.
        primary.gate.set()
        with pytest.raises(asyncio.CancelledError):
            await turn
        return primary.closed, backup.calls

    closed, backup_calls = asyncio.run(go())
    assert closed == 1 and backup_calls == []


def test_parent_cancel_while_draining_stop_after_task_done_propagates():
    """Reset/disconnect (`turn.cancel()`) firing while `_attempt` drains its cancelled `stop` waiter right
    after `task` completes must NOT be swallowed into returning a reply or running tools."""

    class CancelParentOnStopCancel(asyncio.Event):
        def __init__(self):
            super().__init__()
            self.parent: asyncio.Task | None = None

        async def wait(self):
            try:
                return await super().wait()
            except asyncio.CancelledError:
                if self.parent is not None:
                    self.parent.cancel()
                raise

    async def go():
        from app.session import Session
        from app.speech import Voice

        primary = FakeResponses(say("Should not be spoken after Reset"))
        backup = FakeResponses(say("Backup"))
        agent = pair(primary, backup, after=1.0)
        session = Session()
        sent = []

        async def send(event):
            sent.append(event)

        voice = Voice(send, session, None, live=True)
        orig_reply = voice.reply
        stop_event = CancelParentOnStopCancel()

        def hooked_reply():
            reply = orig_reply()
            reply.interrupted = stop_event
            return reply

        voice.reply = hooked_reply
        turn = asyncio.create_task(agent.turn(session, send, "namaste", owner_text=True, voice=voice))
        stop_event.parent = turn
        with pytest.raises(asyncio.CancelledError):
            await turn
        return sent, backup.calls

    sent, backup_calls = asyncio.run(go())
    assert backup_calls == []
    assert not any(e.get("type") == "assistant" for e in sent)
