"""F015: the prior-history replay sent on each paid model request is bounded.

The stored session.history is never trimmed (live-speech duplicate detection keys off
its length); only the per-request copy is limited to the newest complete pairs within
MAX_PRIOR_PAIRS / MAX_PRIOR_CHARS. The fresh developer state, any read-back card note,
the current owner message and the current turn's tool rounds always go in full.
"""

import asyncio

from app.agent import MAX_PRIOR_CHARS, MAX_PRIOR_PAIRS
from app.session import Fact, ReadbackCard, Session
from tests.conftest import calls, function_call, make_agent, say


def pair(index, user=None, assistant=None):
    return [
        {"role": "user", "content": user if user is not None else f"user {index}"},
        {"role": "assistant", "content": assistant if assistant is not None else f"assistant {index}"},
    ]


def session_with(turns):
    session = Session()
    for turn in turns:
        session.history.extend(turn)
    return session


def run_turn(session, text="current question", replies=None, **turn_kwargs):
    agent, responses = make_agent(*(replies or [say("ठीक है।")]))
    sent = []

    async def send(event):
        sent.append(event)

    asyncio.run(agent.turn(session, send, text, owner_text=True, **turn_kwargs))
    return responses, sent


def prior_of(inputs):
    # inputs are [*prior history, developer state, current user message]
    assert inputs[-2]["role"] == "developer"
    assert inputs[-1]["role"] == "user"
    return inputs[:-2]


def pair_indices(prior):
    return [int(prior[i]["content"].split()[1]) for i in range(0, len(prior), 2)]


def test_short_history_is_replayed_in_full_in_order():
    history = [pair(0), pair(1)]
    session = session_with(history)
    session.facts["name"] = Fact("Sunita Devi", "pending")
    session.store_vault("pan", "ABCDP1234F")

    responses, _ = run_turn(session, text="my name is Sunita")
    inputs = responses.calls[0]["input"]

    assert prior_of(inputs) == [item for turn in history for item in turn]
    # Field/vault state and the current message ride along fresh, outside the budget.
    assert "name=pending" in inputs[-2]["content"]
    assert "[PAN ✓]" in inputs[-2]["content"]
    assert inputs[-1] == {"role": "user", "content": "my name is Sunita"}
    # The stored history itself is not trimmed: the new exchange is appended to all of it.
    assert len(session.history) == 2 * len(history) + 2


def test_card_note_survives_even_when_prior_history_is_bounded():
    session = session_with([pair(i) for i in range(60)])
    session.facts["name"] = Fact("Sunita Devi", "pending")
    card = ReadbackCard.create(
        "en", [{"name": "name", "display": "Sunita Devi"}], [("name", "Sunita Devi")],
    )
    session.readback_card = card
    session.note_sent(f"readback:{card.id}")

    responses, _ = run_turn(session, text="yes, correct", card_id=card.id)
    inputs = responses.calls[0]["input"]

    assert len(prior_of(inputs)) == 2 * MAX_PRIOR_PAIRS
    state = inputs[-2]["content"]
    assert "Current form fields" in state and "name=pending" in state
    assert "Please check" in state and "name" in state  # the open-card note for this turn


def test_long_history_replays_only_the_newest_complete_pairs_in_order():
    total = 60
    session = session_with([pair(i) for i in range(total)])

    responses, _ = run_turn(session)
    prior = prior_of(responses.calls[0]["input"])

    assert len(prior) == 2 * MAX_PRIOR_PAIRS
    assert sum(len(item["content"]) for item in prior) <= MAX_PRIOR_CHARS
    # A contiguous suffix of complete pairs: user k immediately followed by assistant k.
    assert pair_indices(prior) == list(range(total - MAX_PRIOR_PAIRS, total))
    for at in range(0, len(prior), 2):
        assert [prior[at]["role"], prior[at + 1]["role"]] == ["user", "assistant"]
        assert prior[at]["content"].replace("user", "assistant") == prior[at + 1]["content"]
    assert len(session.history) == 2 * total + 2  # stored history untouched by the bound


def test_replay_stops_masking_at_the_pair_limit(monkeypatch):
    session = session_with([pair(i) for i in range(MAX_PRIOR_PAIRS + 1)])
    masked = []
    mask = session.mask_vault

    def track(text):
        masked.append(text)
        return mask(text)

    monkeypatch.setattr(session, "mask_vault", track)
    responses, _ = run_turn(session)
    assert pair_indices(prior_of(responses.calls[0]["input"])) == list(range(1, MAX_PRIOR_PAIRS + 1))
    assert "user 0" not in masked and "assistant 0" not in masked


def test_char_budget_binds_for_verbose_pairs():
    total = 30
    session = session_with([
        pair(i, f"user {i} " + "u" * 600, f"assistant {i} " + "a" * 600) for i in range(total)
    ])

    responses, _ = run_turn(session)
    prior = prior_of(responses.calls[0]["input"])

    assert 0 < len(prior) < 2 * MAX_PRIOR_PAIRS
    assert sum(len(item["content"]) for item in prior) <= MAX_PRIOR_CHARS
    kept = pair_indices(prior)
    assert kept == list(range(total - len(kept), total))  # newest suffix, no gaps


def test_single_oversized_newest_pair_sends_no_prior_context():
    oversized = pair(-1, "u" * (MAX_PRIOR_CHARS + 1000), "a" * 100)
    session = session_with([pair(i) for i in range(3)] + [oversized])

    responses, _ = run_turn(session, text="fresh current words")
    inputs = responses.calls[0]["input"]

    # The budget holds: the oversized pair is dropped whole, and older pairs are not
    # leaked past it (they may contradict the dropped exchange).
    assert prior_of(inputs) == []
    assert "user 0" not in str(inputs)
    assert inputs[-1] == {"role": "user", "content": "fresh current words"}


def test_oversized_old_pair_dropped_while_recent_small_pairs_are_kept():
    huge_old = pair(-1, "u" * (MAX_PRIOR_CHARS + 1000), "a" * 100)
    session = session_with([huge_old, pair(1), pair(2)])

    responses, _ = run_turn(session)
    prior = prior_of(responses.calls[0]["input"])

    assert prior == pair(1) + pair(2)


def test_fresh_current_input_is_sent_in_full_beyond_the_prior_budget():
    session = session_with([pair(i) for i in range(40)])
    current = "current words " + "z" * (MAX_PRIOR_CHARS + 5000)

    responses, _ = run_turn(session, text=current)
    inputs = responses.calls[0]["input"]
    prior = prior_of(inputs)

    assert inputs[-1]["content"] == current
    assert len(prior) == 2 * MAX_PRIOR_PAIRS
    assert sum(len(item["content"]) for item in prior) <= MAX_PRIOR_CHARS


def test_prior_context_is_re_masked_with_secrets_stored_later():
    session = session_with([
        pair(0, "my aadhaar is 2345 6789-0124", "noted"),
        pair(1, "pan is abcdp 1234 f", "your PAN ABCDP1234F is noted"),
    ])
    # Secrets enter the vault only after those messages were spoken.
    session.store_vault("aadhaar", "234567890124")
    session.store_vault("pan", "ABCDP1234F")

    responses, _ = run_turn(session, text="and my PAN is ABCDP1234F")
    inputs = responses.calls[0]["input"]
    joined_prior = " ".join(item["content"] for item in prior_of(inputs))

    for secret in ("234567890124", "2345 6789", "ABCDP1234F", "abcdp 1234 f"):
        assert secret not in joined_prior
        assert secret not in inputs[-1]["content"]
    assert "[AADHAAR HIDDEN" in joined_prior
    assert "[PAN HIDDEN" in joined_prior
    # Re-masking is per request: the stored history keeps the owner's original words.
    assert session.history[0]["content"] == "my aadhaar is 2345 6789-0124"


def test_incomplete_items_form_no_pair():
    session = Session()
    session.history = [
        {"role": "assistant", "content": "stray assistant"},
        *pair(0),
        {"role": "user", "content": "user 1 never answered"},
        *pair(2),
        {"role": "user", "content": "user 3 never answered"},
    ]

    responses, _ = run_turn(session)
    assert prior_of(responses.calls[0]["input"]) == pair(0) + pair(2)


def test_tool_rounds_within_the_current_turn_are_not_truncated():
    session = session_with([pair(i) for i in range(60)])
    replies = [
        calls(function_call("classify", investment=500_000, turnover=300_000)),
        say("That is a Micro enterprise."),
    ]

    responses, _ = run_turn(session, replies=replies)
    first, second = (call["input"] for call in responses.calls)

    assert prior_of(first) and len(prior_of(first)) <= 2 * MAX_PRIOR_PAIRS
    # Round two replays round one verbatim plus the call and its output, in full.
    assert second[:len(first)] == first
    replay, output = second[len(first):]
    assert replay["type"] == "function_call" and replay["name"] == "classify"
    assert output == {"type": "function_call_output", "call_id": replay["call_id"], "output": "Micro"}
