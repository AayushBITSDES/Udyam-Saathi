"""How sure the NIC pick is. A decision model weighs the codes find_nic found against the owner's described work
and gives each a probability, so the assistant knows when one code clearly fits (save it) and when two are close
(ask one plain question that tells them apart). OpenAI's Decisions API (gpt-6-luna) or Sarvam's (sarvam-prism),
on a key the app already uses, so the description goes nowhere the conversation does not.

Advice only: the model still picks, save_field still takes any code find_nic returned, and if the decision fails
find_nic returns its plain list as before."""

import asyncio
import logging
import math
import os

import httpx

LOG = logging.getLogger(__name__)
URLS = {"openai": "https://api.openai.com/v1/decisions", "sarvam": "https://api.sarvam.ai/v2/systemone"}
MODELS = {"openai": "gpt-6-luna", "sarvam": "sarvam-prism"}
KEYS = {"openai": "OPENAI_API_KEY", "sarvam": "SARVAM_API_KEY"}
TIMEOUT_S = 6.0
# The leader is clear when it is this far ahead of the next code; any nearer and the two are close.
CLEAR_MARGIN = 0.3
QUESTION = (
    "A small business owner described their work. Which NIC-2008 activity code fits their main work best? "
    "Each option is the official title followed by everyday names for that work."
)
CLEAR_NOTE = (
    "Code {code} clearly fits best: save it. Add another code only for other work the owner said they do."
)
CLOSE_NOTE = (
    "Codes {first} and {second} are close. Unless the owner already said which, ask one plain question that "
    "tells these two kinds of work apart (never the codes or official titles), then save the one that fits "
    "their answer, or both if they do both."
)


def options_for(matches: list[dict]) -> dict[str, str]:
    """The codes that can be saved (Udyam-excluded ones left out), each described by title and everyday names."""
    options = {}
    for match in matches:
        if match.get("note", "").startswith("excluded"):
            continue
        everyday = match.get("everyday")
        options[match["code"]] = f"{match['title']}. {everyday}" if everyday else match["title"]
    return options


def request_for(provider: str, query: str, options: dict[str, str]) -> dict:
    state = f"The owner's work: {query}"
    if provider == "openai":
        return {
            "model": MODELS[provider], "input": state,
            "questions": [{
                "type": "choice", "name": "nic", "instructions": QUESTION,
                "choices": [{"value": code, "description": text} for code, text in options.items()],
            }],
        }
    return {
        "model": MODELS[provider], "state": state,
        "questions": {"nic": {"type": "choice", "instructions": QUESTION, "criteria": options}},
    }


def probabilities(provider: str, body: dict, options: dict[str, str]) -> dict[str, float]:
    """One finite probability per option, and nothing else, or the answer is refused."""
    if provider == "openai":
        [answer] = body["answers"]
        if answer.get("type") != "choice":
            raise ValueError("no choice answer")
        given = {str(item["value"]): item["probability"] for item in answer["probabilities"]}
    else:
        answer = body["answers"]["nic"]
        if answer.get("type") != "choice":
            raise ValueError("no choice answer")
        given = dict(answer["probabilities"])
    if set(given) != set(options):
        raise ValueError("answer does not match the options")
    probs = {code: float(given[code]) for code in options}
    if not all(math.isfinite(p) and 0.0 <= p <= 1.0 for p in probs.values()):
        raise ValueError("probability out of range")
    return probs


class NicDecider:
    """Asks one provider's decision model which of the options fits the described work."""

    def __init__(self, provider: str, key: str, transport: httpx.AsyncBaseTransport | None = None):
        self.provider, self.key, self.transport = provider, key, transport

    def headers(self) -> dict[str, str]:
        if self.provider == "openai":
            return {"Authorization": f"Bearer {self.key}"}
        return {"api-subscription-key": self.key}

    async def __call__(self, query: str, options: dict[str, str]) -> dict[str, float]:
        async with httpx.AsyncClient(timeout=TIMEOUT_S, transport=self.transport) as client:
            response = await client.post(
                URLS[self.provider], json=request_for(self.provider, query, options), headers=self.headers(),
            )
            response.raise_for_status()
            return probabilities(self.provider, response.json(), options)


def nic_decider(provider: str, key: str) -> NicDecider | None:
    """NIC_DECIDER=auto (default) uses the conversation's own provider and key; openai or sarvam picks one when
    its key is set; off turns the decision off."""
    asked = os.getenv("NIC_DECIDER", "").strip().lower() or "auto"
    if asked == "off":
        return None
    if asked in URLS:
        provider, key = asked, os.getenv(KEYS[asked], "").strip()
    if provider not in URLS or not key:
        return None
    return NicDecider(provider, key)


def weigh(matches: list[dict], probs: dict[str, float]) -> dict:
    """The matches most likely first, each with its fit, and whether the leader is clear or close to the next."""
    for match in matches:
        if match["code"] in probs:
            match["fit"] = round(probs[match["code"]], 2)
    ranked = sorted(matches, key=lambda match: -probs.get(match["code"], -1.0))
    first, second = ranked[0]["code"], ranked[1]["code"]
    if probs[first] - probs[second] >= CLEAR_MARGIN:
        return {"matches": ranked, "decision": "clear", "best": first, "note": CLEAR_NOTE.format(code=first)}
    return {
        "matches": ranked, "decision": "close", "close": [first, second],
        "note": CLOSE_NOTE.format(first=first, second=second),
    }


async def decide_matches(query: str, matches: list[dict], decide) -> dict | None:
    """The weighed matches, or None (find_nic then returns its plain list) when there is nothing to decide between
    or the decision fails."""
    options = options_for(matches)
    if len(options) < 2:
        return None
    try:
        probs = await asyncio.wait_for(decide(query, options), TIMEOUT_S)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # Advice only: the plain list still lets the assistant pick.
        LOG.info("nic_decide_failed %s", type(exc).__name__)
        return None
    return weigh([dict(match) for match in matches], probs)
