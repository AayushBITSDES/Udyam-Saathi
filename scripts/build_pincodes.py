"""Build app/data/pincodes.json.gz from the GeoNames India postal file.

Source: https://download.geonames.org/export/zip/IN.zip (GeoNames, CC BY 4.0), which lists
India Post offices with PIN, state, district and sub-district. Run:

    python scripts/build_pincodes.py path/to/IN.txt
"""

import gzip
import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "app" / "data" / "pincodes.json.gz"
STATE_NAMES = {
    "Andaman & Nicobar Islands": "Andaman and Nicobar Islands",
    "Jammu & Kashmir": "Jammu and Kashmir",
    "Pondicherry": "Puducherry",
}
LADAKH_DISTRICTS = {"Leh", "Kargil"}
# Office suffixes that say nothing about the place: "Kalyan City H.O" -> "Kalyan City".
SUFFIX = re.compile(r"\s+(?:[HSB]\.?O\.?|D\.?C\.?|Extension Counter|E\.?C\.?)$", re.I)


def clean(place: str) -> str:
    return " ".join(SUFFIX.sub("", place.strip()).split())


def main(path: str) -> None:
    states, districts, subs = [], [], []
    pins: dict[str, list] = {}

    def index(table: list[str], value: str) -> int:
        if value not in table:
            table.append(value)
        return table.index(value)

    for line in Path(path).read_text(encoding="utf-8").splitlines():
        cols = line.split("\t")
        if len(cols) < 8 or not re.fullmatch(r"[1-9]\d{5}", cols[1]):
            continue
        pin, place, state, district, sub = cols[1], clean(cols[2]), cols[3].strip(), cols[5].strip(), cols[7].strip()
        state = STATE_NAMES.get(state, state)
        if state == "Jammu and Kashmir" and district in LADAKH_DISTRICTS:
            state = "Ladakh"
        entry = pins.setdefault(pin, [index(states, state), index(districts, district), index(subs, sub or district), []])
        if place and place not in entry[3]:
            entry[3].append(place)
    data = {
        "source": "GeoNames postal codes for India (CC BY 4.0), https://www.geonames.org",
        "states": states, "districts": districts, "subs": subs,
        "pins": {pin: [s, d, sub, "|".join(places)] for pin, (s, d, sub, places) in sorted(pins.items())},
    }
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    OUT.write_bytes(gzip.compress(raw, mtime=0))
    print(f"{len(pins)} PINs, {len(raw)} bytes -> {OUT.stat().st_size} gzipped")


if __name__ == "__main__":
    main(sys.argv[1])
