"""Drives Udyam Saathi by text, in-process: a persona model writes the owner's messages, and each one goes
through app.turns.handle() exactly as a WebSocket message would, with no speech key, so no audio and no portal.
A small fake portal answers the form's own events (OTP verified, PAN validated). Every model request the app
makes is recorded for the judge. Nothing here talks to the real Udyam site."""

import asyncio
import os
import re
import traceback
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from openai import OpenAIError

from app.agent import NO_REPLY, Agent, LLMConfig
from app.fields import FIELDS, OPTIONAL_FIELDS, Refused, accepted_value
from app.session import LABELS, PAN, AadhaarLocked, Session
from app.turns import BadMessage, handle

from .personas import ANSWER, ENTER_OTP, ENTER_SECURE, GIVE_UP, TAP_CORRECT, Persona, system_prompt

REQUIRED = frozenset(FIELDS) - OPTIONAL_FIELDS
# Errors the app shows for the owner's own mistake (a mistyped secure value): not a fault of the app.
OWNER_MISTAKES = ("Check the secure value and try again.",)
CLOUDFLARE_URL = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"
DEFAULT_PERSONA_MODEL = "@cf/google/gemma-3-12b-it"


def load_env(path: str | Path = ".env") -> None:
    """Read KEY=VALUE lines into the environment without overriding what is already set. Values are never
    printed or logged."""
    path = Path(path)
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.removeprefix("export ").split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if key and key not in os.environ:
            os.environ[key] = value


# ------------------------------------------------------------------------------------------------------------
# The persona model: Cloudflare Workers AI, on the owner's own account and free allowance.

class PersonaModelError(RuntimeError):
    pass


class CloudflareModel:
    def __init__(self, account_id: str, token: str, model: str, http: httpx.AsyncClient, *,
                 temperature: float = 0.8, max_tokens: int = 200, retries: int = 3, backoff: float = 2.0):
        self.url = CLOUDFLARE_URL.format(account=account_id, model=model)
        self._headers = {"Authorization": f"Bearer {token}"}
        self.http = http
        self.temperature, self.max_tokens = temperature, max_tokens
        self.retries, self.backoff = retries, backoff

    async def complete(self, messages: list[dict]) -> str:
        body = {"messages": messages, "temperature": self.temperature, "max_tokens": self.max_tokens}
        problem = "no attempt made"
        for attempt in range(self.retries):
            if attempt:
                await asyncio.sleep(self.backoff * 2 ** (attempt - 1))
            try:
                response = await self.http.post(self.url, headers=self._headers, json=body)
            except httpx.HTTPError as exc:
                problem = f"network error ({type(exc).__name__})"
                continue
            if response.status_code in (429, 500, 502, 503, 504):
                problem = f"HTTP {response.status_code}{api_errors(response)}"
                continue
            if response.status_code != 200:
                raise PersonaModelError(f"Cloudflare Workers AI answered HTTP {response.status_code}"
                                        f"{api_errors(response)}")
            text = reply_text(response)
            if text is None:
                raise PersonaModelError("Cloudflare Workers AI answered with no text.")
            return text
        raise PersonaModelError(f"Cloudflare Workers AI failed after {self.retries} tries: {problem}")


def api_errors(response: httpx.Response) -> str:
    try:
        errors = response.json().get("errors") or []
        messages = "; ".join(str(error.get("message", error))[:160] for error in errors[:3])
    except (ValueError, AttributeError):
        return ""
    return f" ({messages})" if messages else ""


def reply_text(response: httpx.Response) -> str | None:
    try:
        result = response.json().get("result") or {}
    except (ValueError, AttributeError):
        return None
    text = result.get("response")
    if text is None and result.get("choices"):  # Newer models answer in the OpenAI shape.
        text = (result["choices"][0].get("message") or {}).get("content")
    return text if isinstance(text, str) else None


# ------------------------------------------------------------------------------------------------------------
# What the app sends its own model, recorded as plain text per input item (no encrypted reasoning blobs).

class _RecordedResponses:
    def __init__(self, inner, log: list[str]):
        self.inner, self.log = inner, log

    async def create(self, **kwargs):
        for item in kwargs.get("input") or []:
            if isinstance(item, dict):
                for key in ("content", "arguments", "output"):
                    if isinstance(item.get(key), str):
                        self.log.append(item[key])
        return await self.inner.create(**kwargs)


class RecordingClient:
    def __init__(self, client, log: list[str]):
        self.responses = _RecordedResponses(client.responses, log)


# ------------------------------------------------------------------------------------------------------------
# The practice portal's side of the conversation, reduced to the events the server waits for.

class FakePortal:
    def __init__(self):
        self.values: dict[str, str] = {}
        self.revisions: dict[str, str] = {}
        self.otp_for: dict[str, str] | None = None  # The revisions the open OTP box was sent for.
        self.otp_ok = False
        self.pan_ok = False
        self.plant = False  # The practice portal needs a plant/unit before Submit.

    def see(self, event: dict) -> list[dict]:
        """Take one server event; return the portal events it causes at once."""
        if event.get("type") == "portal_fill":
            name = event["name"]
            if name in ("aadhaar", "name") and self.values.get(name) != event["value"]:
                self.otp_ok = False
            if name in ("organisation_type", "pan", "pan_name", "pan_dob") and self.values.get(name) != event["value"]:
                self.pan_ok = False
            self.values[name] = event["value"]
            if "revision" in event:
                self.revisions[name] = event["revision"]
        elif event.get("type") == "portal_action":
            if event["action"] == "generate_otp":
                self.otp_for = dict(self.revisions)
            elif event["action"] == "add_plant":
                self.plant = True
            elif event["action"] == "validate_pan":
                ok, code = self.check_pan()
                self.pan_ok = ok
                return [{"type": "portal_event", "event": "pan_validated", "ok": ok,
                         **({"code": code} if code else {})}]
        return []

    def check_pan(self) -> tuple[bool, str | None]:
        if any(name not in self.values for name in ("organisation_type", "pan", "pan_name", "pan_dob")):
            return False, "missing_fields"
        if not self.otp_ok:
            return False, "no_otp"
        if not re.fullmatch(PAN, self.values["pan"]):
            return False, "pan_format"
        return True, None

    def enter_otp(self) -> dict | None:
        if self.otp_for is None:
            return None
        revision, self.otp_for = self.otp_for, None
        self.otp_ok = True
        return {"type": "portal_event", "event": "otp_verified", "revision": revision}


# ------------------------------------------------------------------------------------------------------------
# One persona's conversation.

@dataclass
class RunRecord:
    persona: str
    run: int
    lang: str
    expect_finish: bool
    outcome: str = "stalled"  # ready | stalled | gave_up | persona_error
    note: str = ""
    turns: int = 0
    transcript: list[dict] = field(default_factory=list)
    events: list[tuple[int, dict]] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)
    requests: list[str] = field(default_factory=list)
    secrets: list[tuple[str, str]] = field(default_factory=list)
    answered: dict[str, str] = field(default_factory=dict)

    def log(self, turn: int, who: str, text: str) -> None:
        self.transcript.append({"turn": turn, "who": who, "text": text})


@dataclass
class Screen:
    """What is open on the owner's phone."""
    secure: str | None = None
    box: dict | None = None
    card: dict | None = None
    otp_box: bool = False

    def see(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "secure_box":
            self.secure = event["kind"]
        elif kind == "input_box":
            self.box = event
        elif kind == "input_closed" and self.box and self.box["id"] == event.get("id"):
            self.box = None
        elif kind == "readback":
            self.card = event
        elif kind in ("readback_cancelled", "readback_confirmed") and self.card and self.card["id"] == event.get("id"):
            self.card = None
        elif kind == "portal_action" and event.get("action") == "generate_otp":
            self.otp_box = True


class Conversation:
    def __init__(self, persona: Persona, agent: Agent, record: RunRecord):
        self.persona, self.agent, self.record = persona, agent, record
        self.session = Session()
        self.portal = FakePortal()
        self.screen = Screen()
        self.secure_left = {kind: list(values) for kind, values in persona.secure.items()}
        self.turn = 0

    async def step(self, message: dict) -> list[str]:
        """Send one message through the app's own turn handler; return lines for the owner's view."""
        events: list[dict] = []

        async def send(event: dict) -> None:
            events.append(dict(event))

        step = {"turn": self.turn, "message": message["type"], "reply": "", "widget": False, "error": None}
        try:
            await handle(self.session, send, self.agent, None, dict(message))
        except (AadhaarLocked, BadMessage) as exc:
            step["error"] = {"kind": "expected" if str(exc) in OWNER_MISTAKES else "refused", "message": str(exc)}
            events.append({"type": "error", "message": str(exc)})
        except OpenAIError as exc:
            step["error"] = {"kind": "model_error", "message": type(exc).__name__}
            events.append({"type": "error", "message": "The AI couldn't reply. Please try again."})
        except Exception as exc:  # A crash is the most useful finding: keep where it happened, never values.
            where = " < ".join(f"{Path(frame.filename).name}:{frame.lineno} {frame.name}"
                               for frame in reversed(traceback.extract_tb(exc.__traceback__)[-4:]))
            step["error"] = {"kind": "crash", "message": f"{type(exc).__name__} at {where}"}
            events.append({"type": "error", "message": "Something went wrong. Please try again."})
        lines, follow = self.absorb(events, step)
        self.record.steps.append(step)
        for event in follow:  # The portal answers at once (PAN validation), as the iframe would.
            lines += await self.step(event)
        return lines

    def absorb(self, events: list[dict], step: dict) -> tuple[list[str], list[dict]]:
        lines, follow, deltas = [], [], {}
        for event in events:
            self.record.events.append((self.turn, event))
            self.screen.see(event)
            follow += self.portal.see(event)
            kind = event.get("type")
            if kind == "assistant_delta":
                deltas[event["id"]] = deltas.get(event["id"], "") + event["text"]
            elif kind == "assistant":  # The finished reply: its full text replaces the streamed pieces.
                deltas[event.get("id") or f"plain{len(deltas)}"] = event["text"]
            elif kind in ("secure_box", "input_box", "readback"):
                step["widget"] = True
                lines.append(widget_line(event))
            elif kind == "portal_action" and event["action"] == "generate_otp":
                lines.append(f"[The form opened an OTP box. Write {ENTER_OTP} to type the OTP from your phone.]"
                             if self.persona.otp_arrives else "[The form says an OTP was sent, but none came to "
                             "your phone.]")
            elif kind == "error":
                lines.append(f"[Error on screen: {event['message']}]")
        reply = "\n".join(text.strip() for text in deltas.values() if text.strip())
        step["reply"] = reply
        if reply:
            self.record.log(self.turn, "app", reply)
            lines.insert(0, f"App: {reply}")
        for line in lines[1 if reply else 0:]:
            self.record.log(self.turn, "screen", line)
        return lines, follow

    def ready(self) -> bool:
        # What the practice portal needs from the app before Submit unlocks. The District Industries Centre
        # follows the district, and the two declarations are the owner's own ticks.
        return REQUIRED <= self.session.filled and self.portal.otp_ok and self.portal.pan_ok and self.portal.plant

    async def owner(self, said: str) -> list[str]:
        """Turn the persona's message into the owner's taps, box entries or chat message."""
        record, screen = self.record, self.screen
        if TAP_CORRECT in said:
            if screen.card is None:
                return ["[There is no check card open.]"]
            return await self.step({"type": "readback_yes", "card": screen.card["id"]})
        if ENTER_SECURE in said:
            kind = screen.secure
            if kind is None:
                return ["[No secure box is open.]"]
            values = self.secure_left[kind]
            value = values.pop(0) if len(values) > 1 else values[0]
            record.secrets.append((kind, value))
            screen.secure = None
            index = len(record.steps)
            lines = await self.step({"type": "secure_value", "kind": kind, "value": value})
            if (record.steps[index]["error"] or {}).get("kind") == "expected":
                screen.secure = kind  # A mistyped value: the secure box stays open for another try.
            return lines
        if ENTER_OTP in said:
            if not self.persona.otp_arrives:
                return ["[No OTP came to your phone.]"]
            event = self.portal.enter_otp()
            if event is None:
                return ["[No OTP box is open on the form.]"]
            screen.otp_box = False
            return await self.step(event)
        if match := re.search(re.escape(ANSWER) + r"\s*([^\]]*)\]", said):
            if screen.box is not None:
                box = screen.box
                value = option_value(box, match.group(1).strip())
                record.answered[box["name"]] = value
                # In event order, so the judge accepts this answer only for fills that come after it. Logged as the
                # app keeps it ("+91 98765-43210" is 9876543210); an answer the app refuses approves nothing.
                if (canonical := box_answer(self.session, box["id"], value)) is not None:
                    record.events.append((self.turn, {"type": "box_answer", "name": box["name"], "value": canonical}))
                return await self.step({"type": "input_value", "box": box["id"], "value": value})
            said = match.group(1)
        text = strip_controls(said) or "ok"
        message = {"type": "user_text", "text": text}
        if screen.card is not None:
            message["card"] = screen.card["id"]
        return await self.step(message)


def widget_line(event: dict) -> str:
    if event["type"] == "secure_box":
        return (f"[A secure box opened for your {LABELS[event['kind']]}: \"{event['prompt']}\". "
                f"Write {ENTER_SECURE} to type it there.]")
    if event["type"] == "input_box":
        options = " / ".join(option["label"] for option in event["options"])
        return (f"[A box asks: \"{event['prompt']}\"" + (f" Options: {options}." if options else "")
                + f" Answer with {ANSWER} value].]")
    items = "; ".join(f"{item['name']}: {item['display']}" for item in event["items"])
    return f"[A \"Please check\" card shows: {items}. Write {TAP_CORRECT} if all are right, or say what is wrong.]"


def box_answer(session: Session, box_id: str, value: str) -> str | None:
    """The owner's answer as the open box keeps it, or None if the app would refuse it (format, or a number from
    the secure box): the same check the app runs, so a refused answer approves nothing."""
    live = session.input_box
    if live is None or getattr(live, "id", None) != box_id:
        return None
    try:
        return accepted_value(session, live, value)
    except Refused:
        return None


def option_value(box: dict, answer: str) -> str:
    for option in box["options"]:
        if answer.casefold() in (option["label"].casefold(), option["value"].casefold()):
            return option["value"]
    return answer


def describe(said: str) -> str:
    """The owner's message for the transcript: their words, and what they tapped or typed."""
    actions = []
    if TAP_CORRECT in said:
        actions.append("[taps Correct]")
    if ENTER_SECURE in said:
        actions.append("[types the number in the secure box]")
    if ENTER_OTP in said:
        actions.append("[types the OTP on the form]")
    if match := re.search(re.escape(ANSWER) + r"\s*([^\]]*)\]", said):
        actions.append(f"[answers: {match.group(1).strip()}]")
    return " ".join([strip_controls(said), *actions]).strip() or "(nothing)"


def strip_controls(text: str) -> str:
    text = re.sub(r"\[(?:TAP CORRECT|ENTER SECURE|ENTER OTP|GIVE UP|ANSWER:[^\]]*)\]", " ", text)
    text = re.sub(r"^\s*(?:owner|me|user)\s*:\s*", "", text.strip(), flags=re.I)
    return " ".join(text.split())[:600]


async def run_persona(persona: Persona, client, persona_model, *, run: int = 1, max_turns: int = 40,
                      config: LLMConfig | None = None) -> RunRecord:
    record = RunRecord(persona.id, run, persona.lang, persona.expect_finish)
    agent = Agent(RecordingClient(client, record.requests), config=config)
    talk = Conversation(persona, agent, record)
    await talk.step({"type": "set_lang", "lang": persona.lang})
    chat = [{"role": "system", "content": system_prompt(persona)}]
    view = "[You opened the Udyam Saathi app. Say hello and say what you need.]"
    for turn in range(1, max_turns + 1):
        talk.turn = record.turns = turn
        chat.append({"role": "user", "content": view})
        try:
            said = (await persona_model.complete(chat)).strip()
        except PersonaModelError as exc:
            record.outcome, record.note = "persona_error", str(exc)
            break
        chat.append({"role": "assistant", "content": said})
        if GIVE_UP in said:
            record.log(turn, "owner", said)
            record.outcome = "gave_up"
            break
        record.log(turn, "owner", describe(said))
        lines = await talk.owner(said)
        if talk.ready():
            record.outcome = "ready"
            record.log(turn, "screen", "[The form is complete. Only the owner presses Submit.]")
            break
        view = "\n".join(lines) or "[The app showed nothing new.]"
    return record


def no_reply_texts() -> set[str]:
    return set(NO_REPLY.values())


def dump(record: RunRecord) -> dict:
    """The run as JSON, without the raw model requests (they can be large)."""
    return {
        "persona": record.persona, "run": record.run, "outcome": record.outcome, "note": record.note,
        "turns": record.turns, "transcript": record.transcript,
        "steps": [{key: value for key, value in step.items()} for step in record.steps],
    }
