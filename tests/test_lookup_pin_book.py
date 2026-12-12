"""F049: the shared PIN book is built once, off the event loop, and bad PIN data degrades.

Cold-building the book from the shipped data took ~0.6 s on the event loop at first use,
and threads racing the old lru_cache each built their own copy. These tests use a tiny
synthetic PIN file (counted constructions, widened races) so they stay fast and offline.
"""

import asyncio
import gzip
import json
import threading
import time

import pytest

from app import fields, lookup
from app.session import Fact, Session
from app.lookup import STATES, book, find_pin, pin_place, portal_data, prewarm_pin_book
from app.tools import pin_lookup

PINS = {"421103": [0, 0, 0, "Shahad"], "421301": [0, 0, 0, "Kalyan"]}


def write_pins(path, pins=None):
    payload = {"states": ["Maharashtra"], "districts": ["Thane"], "subs": ["Kalyan"],
               "pins": pins if pins is not None else PINS}
    path.write_bytes(gzip.compress(json.dumps(payload).encode()))


@pytest.fixture
def pin_file(tmp_path, monkeypatch):
    """Point PIN_DATA at a temp file that does not exist yet; leave no cached state behind."""
    path = tmp_path / "pincodes.json.gz"
    monkeypatch.setattr(lookup, "PIN_DATA", path)
    lookup._load_pin_book.cache_clear()
    portal_data.cache_clear()
    yield path
    lookup._load_pin_book.cache_clear()
    portal_data.cache_clear()


@pytest.fixture
def counting_book(monkeypatch):
    """A PinBook that counts constructions and sleeps, widening any build race."""
    real, builds = lookup.PinBook, []

    class Counting(real):
        def __init__(self, data):
            builds.append(threading.get_ident())
            time.sleep(0.15)
            super().__init__(data)

    monkeypatch.setattr(lookup, "PinBook", Counting)
    return builds


def test_concurrent_first_load_builds_once(pin_file, counting_book):
    write_pins(pin_file)
    barrier, found = threading.Barrier(8), []

    def load():
        barrier.wait(timeout=10)
        found.append(book())

    threads = [threading.Thread(target=load) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert len(found) == 8 and len({id(item) for item in found}) == 1
    assert len(counting_book) == 1  # one build, not one per racing thread
    lookup._load_pin_book.cache_clear()
    assert book() is not found[0]
    assert len(counting_book) == 2


def test_prewarm_builds_off_the_event_loop(pin_file, counting_book):
    write_pins(pin_file)
    assert asyncio.run(prewarm_pin_book()) is True
    assert len(counting_book) == 1
    assert counting_book[0] != threading.get_ident()
    assert "421103 · Shahad" in find_pin("Shahad", "Kalyan")  # warm: no rebuild
    assert pin_place("421301")["district"] == "Thane"
    assert len(counting_book) == 1


def test_concurrent_async_lookups_build_once(pin_file, counting_book):
    write_pins(pin_file)

    async def main():
        return await asyncio.gather(*(pin_lookup("Shahad", "Kalyan", "", "") for _ in range(4)))

    results = asyncio.run(main())
    assert len(counting_book) == 1
    assert all("421103 · Shahad" in result for result in results)


@pytest.mark.parametrize("body", [None, b"not a gzip file", gzip.compress(b'{"states": ["Maharashtra"]}')],
                         ids=["missing", "not-gzip", "missing-keys"])
def test_unavailable_pin_data_degrades_without_raising(pin_file, body):
    if body is not None:
        pin_file.write_bytes(body)
    assert asyncio.run(prewarm_pin_book()) is False  # never raises
    assert "PIN lookup is unavailable" in find_pin("Shahad", "Kalyan")
    assert pin_place("421301") is None
    data = portal_data()  # PIN districts empty, NIC lists still served
    assert data["districts"] == {state: [] for state in STATES}
    assert data["nic"]["codes"]["56210"] == "Event catering"


@pytest.mark.parametrize("bad_index", [-1, 1, 0.5])
def test_bad_state_reference_is_never_cached(pin_file, bad_index):
    write_pins(pin_file, {"421301": [bad_index, 0, 0, "Kalyan"]})
    assert asyncio.run(prewarm_pin_book()) is False
    assert pin_place("421301") is None
    write_pins(pin_file)
    assert pin_place("421301")["state"] == "Maharashtra"


def test_pin_book_recovers_when_data_is_restored(pin_file):
    assert asyncio.run(prewarm_pin_book()) is False  # file missing, failure not cached
    write_pins(pin_file)
    assert asyncio.run(prewarm_pin_book()) is True
    assert "421103 · Shahad" in find_pin("Shahad", "Kalyan")
    portal_data.cache_clear()  # portal lists are cached, as before; a restart also refreshes them
    assert portal_data()["districts"] == {"Maharashtra": ["Thane"]}


def test_cleared_pin_does_not_fill_a_location_after_thread_returns(pin_file, monkeypatch):
    write_pins(pin_file)
    session = Session()
    session.facts["pin"] = Fact("421301", "confirmed")
    events = []

    async def send(event):
        events.append(event)

    async def delayed_lookup(fn, pin):
        session.facts.clear()
        return fn(pin)

    monkeypatch.setattr(fields.asyncio, "to_thread", delayed_lookup)
    asyncio.run(fields.fill_pin_place(session, send, "421301"))
    assert not events and not session.facts


def test_lifespan_survives_missing_pin_data(pin_file, monkeypatch):
    from app.main import app, lifespan

    for name in ("OPENAI_API_KEY", "SARVAM_API_KEY", "LLM_PROVIDER", "LLM_MODEL", "OPENAI_MODEL"):
        monkeypatch.delenv(name, raising=False)

    async def main():
        async with lifespan(app):
            assert app.state.assistant is not None

    asyncio.run(main())  # a naive awaited build would raise here and stop startup
