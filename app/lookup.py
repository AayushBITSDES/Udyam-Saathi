"""Bundled reference data: states, PIN codes (India Post office list, GeoNames, CC BY 4.0), and the portal's
lookup data. The PIN index is warmed at startup. NIC-2008 codes live in nic.py."""

import asyncio
import gzip
import json
import logging
import os
import re
import threading
import zlib
from functools import cache, lru_cache
from pathlib import Path
from urllib.parse import quote

import httpx

from .nic import NicError, nic_lists

LOG = logging.getLogger(__name__)

# ------------------------------------------------------------------------------------------------------------
# Postal fields shared by form validation and OCR address screening.

# Must match the mock portal's state dropdown (web/portal/forms.js STATES).
STATES = (
    "Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh",
    "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep",
    "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry",
    "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
    "West Bengal",
)
PIN = re.compile(r"[1-9][0-9]{5}")


# ------------------------------------------------------------------------------------------------------------
# PIN code lookup from the bundled India Post office list (GeoNames, CC BY 4.0). `find_pin("Shahad", "Kalyan")`
# returns Shahad's 421103 and Kalyan's 421301, best match first, so the owner can tap theirs. A chosen PIN also
# tells us the state and district.

PIN_DATA = Path(__file__).parent / "data" / "pincodes.json.gz"
MAX_RESULTS = 3


def norm(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


class PinBook:
    def __init__(self, data: dict):
        self.states = data["states"]
        self.districts = data["districts"]
        self.subs = data["subs"]
        for table in (self.states, self.districts, self.subs):
            if not isinstance(table, list) or not all(isinstance(name, str) for name in table):
                raise ValueError("Invalid PIN place table")
        self.pins: dict[str, tuple[int, int, int, list[str]]] = {
            pin: (s, d, sub, places.split("|") if places else [])
            for pin, (s, d, sub, places) in data["pins"].items()
        }
        # Every word of a place, sub-district or district name points at its PINs.
        self.words: dict[str, set[str]] = {}
        for pin, (s, d, sub, places) in self.pins.items():
            # Check all three references before caching, including the state (not used in the index).
            for index, table in ((s, self.states), (d, self.districts), (sub, self.subs)):
                if type(index) is not int or not 0 <= index < len(table):
                    raise ValueError("Invalid PIN place reference")
            for name in (*places, self.subs[sub], self.districts[d]):
                for word in norm(name).split():
                    self.words.setdefault(word, set()).add(pin)

    def place(self, pin: str) -> dict | None:
        if pin not in self.pins:
            return None
        s, d, sub, places = self.pins[pin]
        return {"pin": pin, "state": self.states[s], "district": self.districts[d], "area": self.subs[sub],
                "places": places}

    def search(self, locality: str, city: str = "", district: str = "", state: str = "") -> list[dict]:
        locality, city, district, state = (norm(part) for part in (locality, city, district, state))
        candidates: set[str] = set()
        for part in (locality, city, district):
            for word in part.split():
                if len(word) >= 3:
                    candidates |= self.words.get(word, set())
        scored = []
        for pin in candidates:
            s, d, sub, places = self.pins[pin]
            if state and norm(self.states[s]) != state:
                continue
            names = [norm(label(place)) for place in places]
            area, dist, state_name = norm(self.subs[sub]), norm(self.districts[d]), norm(self.states[s])
            score, best = 0.0, None
            for target, exact, partial in ((locality, 10, 6), (city, 5, 3)):
                if not target:
                    continue
                for place, raw in zip(names, places):
                    hit = exact if place == target else partial if target in place.split() or place.startswith(target) else 0
                    if hit > score:
                        score, best = hit, raw
                # "Kalyan" the taluka, "Delhi" in "East Delhi", "Bangalore" for the city's offices.
                words = set(target.split())
                if any(words <= set(name.split()) for name in (area, dist, state_name)):
                    score += 2
            if district and district in (dist, area):
                score += 2
            if score:
                scored.append([score, len(places), pin, best or self.subs[sub], d])
        if scored:
            top = max(scored, key=lambda row: (row[0], row[1]))
            for row in scored:  # Neighbours of the best match before same-named places elsewhere.
                row[0] += 1 if row[4] == top[4] else 0
        scored.sort(key=lambda row: (-row[0], -row[1], row[2]))
        return [
            {**self.place(pin), "label": f"{pin} · {label(name)}"} for _, _, pin, name, _ in scored[:MAX_RESULTS]
        ]


def label(place: str) -> str:
    return re.sub(r"\s*\([^)]*\)", "", place).strip() or place


_PIN_LOCK = threading.Lock()


@cache
def _load_pin_book() -> PinBook:
    return PinBook(json.loads(gzip.decompress(PIN_DATA.read_bytes())))


def book() -> PinBook:
    # Lock outside the cache: racing misses would otherwise build several copies.
    # Exceptions aren't cached, so a restored file is picked up on the next lookup.
    with _PIN_LOCK:
        return _load_pin_book()


def book_or_none() -> PinBook | None:
    """The PIN book, or None when the bundled data is missing or malformed. Logs the type only."""
    try:
        return book()
    except (OSError, EOFError, zlib.error, ValueError, KeyError, TypeError, AttributeError) as exc:
        LOG.info("pin_book_unavailable %s", type(exc).__name__)
        return None


def pin_place(pin: str) -> dict | None:
    """State/district/area for a PIN, or None when unknown or the PIN book is unavailable."""
    available = book_or_none()
    return available.place(pin) if available is not None else None


async def prewarm_pin_book() -> bool:
    """Build the index before serving; missing PIN data must not prevent startup."""
    return await asyncio.to_thread(book_or_none) is not None


def find_pin(locality: str, city: str = "", district: str = "", state: str = "") -> str:
    """Tool result for the model: up to three PINs with their area, best first."""
    if not any(part.strip() for part in (locality, city, district)):
        return "refused: Give the locality, area or city name."
    available = book_or_none()
    results = available.search(locality, city, district, state) if available is not None else []
    want = norm(locality)
    if not any(want in norm(row["label"]) for row in results):  # Nothing local names the place: ask online.
        results = online_pins(locality, city, district, state) or results
    if not results and available is None:
        return "PIN lookup is unavailable. Ask the owner to enter the six-digit PIN directly."
    if not results:
        return "No PIN found for that place. Ask the owner for a nearby landmark, area or the city."
    lines = [
        f"{row['label']} ({', '.join(dict.fromkeys(p for p in (row['area'], row['district'], row['state']) if p != 'NA'))})"
        for row in results
    ]
    return ("PIN matches, best first: " + "; ".join(lines) + ". Offer them as tap options with ask_input "
            "name=pin, options exactly as labelled here; the owner can also type their PIN.")


# A place the bundled list misses (a newer post office, another spelling) is looked up once online in India
# Post's office list at api.postalpincode.in (free, no key). Only the place name is sent, never anything with
# four digits in a row; a slow or failed answer is the same as no match. PIN_API=0 keeps lookups offline.
PIN_API = "https://api.postalpincode.in/postoffice/"
PIN_API_TIMEOUT = 3.0


def online_pins(locality: str, city: str = "", district: str = "", state: str = "") -> list[dict]:
    """Up to three offices from the online list, those in the named city or district first."""
    name = next((part.strip() for part in (locality, city, district) if part.strip()), "")
    private = re.search(r"\d{4}", " ".join((locality, city, district)))
    if os.environ.get("PIN_API", "1") == "0" or not name or private:
        return []
    try:
        response = httpx.get(PIN_API + quote(name[:80]), timeout=PIN_API_TIMEOUT)
        response.raise_for_status()
        offices = response.json()[0].get("PostOffice") or []
    except (httpx.HTTPError, ValueError, IndexError, KeyError, AttributeError, TypeError) as exc:
        LOG.info("pin_api_failed %s", type(exc).__name__)
        return []
    want_state, want_place = norm(state), {norm(part) for part in (city, district) if part.strip()}
    nearby, elsewhere = [], []
    for office in offices if isinstance(offices, list) else []:
        if not isinstance(office, dict) or not PIN.fullmatch(pin := str(office.get("Pincode", ""))):
            continue
        if want_state and norm(str(office.get("State", ""))) != want_state:
            continue
        where = {norm(str(office.get(key, ""))) for key in ("District", "Block", "Division", "Region")}
        row = {"pin": pin, "state": str(office.get("State", "")), "district": str(office.get("District", "")),
               "area": str(office.get("Block") or "NA"), "label": f"{pin} · {label(str(office.get('Name', '')))}"}
        (nearby if want_place & where else elsewhere).append(row)
    unique: dict[str, dict] = {}
    for row in nearby + elsewhere:
        unique.setdefault(row["pin"], row)  # One option per PIN.
    return list(unique.values())[:MAX_RESULTS]


# ------------------------------------------------------------------------------------------------------------
# Lists the practice portal loads once: districts per state (from the PIN data) and NIC-2008 titles. The
# portal's State, District and DIC dropdowns and its three NIC dropdowns read these, so what the assistant fills
# (a district from a PIN, a five-digit NIC code) is always one of the options shown.

@lru_cache(maxsize=1)
def portal_data() -> dict:
    # PIN data unavailable: empty district lists (the portal adds filled values as their
    # own options), with the NIC lists below still served. This cached fallback lasts
    # until a restart, like the rest of this cache; find_pin retries on every call.
    pins = book_or_none()
    districts: dict[str, set[str]] = {state: set() for state in (pins.states if pins else STATES)}
    if pins is not None:
        for s, d, _, _ in pins.pins.values():
            name = pins.districts[d]
            if name and name != "NA":
                districts[pins.states[s]].add(name)
    return {
        "districts": {state: sorted(names) for state, names in sorted(districts.items())},
        "nic": nic_or_none(),
    }


def nic_or_none() -> dict[str, dict[str, str]]:
    """The portal's NIC lists, or empty ones when the eligibility rules can't be read (never unfiltered codes)."""
    try:
        return nic_lists()
    except NicError:
        return {"divisions": {}, "classes": {}, "codes": {}}
