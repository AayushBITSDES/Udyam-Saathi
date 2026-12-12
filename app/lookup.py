"""Bundled reference data: states, PIN codes (India Post office list, GeoNames, CC BY 4.0), and the portal's
lookup data. All read from app/data at first use. NIC-2008 codes live in nic.py."""

import gzip
import json
import re
from functools import lru_cache
from pathlib import Path

from .nic import nic_lists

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
        self.pins: dict[str, tuple[int, int, int, list[str]]] = {
            pin: (s, d, sub, places.split("|") if places else [])
            for pin, (s, d, sub, places) in data["pins"].items()
        }
        # Every word of a place, sub-district or district name points at its PINs.
        self.words: dict[str, set[str]] = {}
        for pin, (_, d, sub, places) in self.pins.items():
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


@lru_cache(maxsize=1)
def book() -> PinBook:
    return PinBook(json.loads(gzip.decompress(PIN_DATA.read_bytes())))


def find_pin(locality: str, city: str = "", district: str = "", state: str = "") -> str:
    """Tool result for the model: up to three PINs with their area, best first."""
    if not any(part.strip() for part in (locality, city, district)):
        return "refused: Give the locality, area or city name."
    results = book().search(locality, city, district, state)
    if not results:
        return "No PIN found for that place. Ask the owner for a nearby landmark, area or the city."
    lines = [
        f"{row['label']} ({', '.join(dict.fromkeys(p for p in (row['area'], row['district'], row['state']) if p != 'NA'))})"
        for row in results
    ]
    return ("PIN matches, best first: " + "; ".join(lines) + ". Offer them as tap options with ask_input "
            "name=pin, options exactly as labelled here; the owner can also type their PIN.")


# ------------------------------------------------------------------------------------------------------------
# Lists the practice portal loads once: districts per state (from the PIN data) and NIC-2008 titles. The
# portal's State, District and DIC dropdowns and its three NIC dropdowns read these, so what the assistant fills
# (a district from a PIN, a five-digit NIC code) is always one of the options shown.

@lru_cache(maxsize=1)
def portal_data() -> dict:
    pins = book()
    districts: dict[str, set[str]] = {state: set() for state in pins.states}
    for s, d, _, _ in pins.pins.values():
        name = pins.districts[d]
        if name and name != "NA":
            districts[pins.states[s]].add(name)
    return {
        "districts": {state: sorted(names) for state, names in sorted(districts.items())},
        "nic": nic_lists(),
    }
