"""Build app/data/pincodes.json.gz from the GeoNames India postal file.

Source: https://download.geonames.org/export/zip/IN.zip (GeoNames, CC BY 4.0), which lists
India Post offices with PIN, state, district and sub-district. This script never downloads
anything: unzip IN.zip yourself, then pass the extracted IN.txt. Run:

    python scripts/build_pincodes.py path/to/IN.txt

The SHA-256 of the exact IN.txt bytes passed in is recorded in the output as
``source_input_sha256`` and printed (with the output's SHA-256) so a rebuild can be
verified offline. See docs/pin-data-provenance.md. To trial a build without touching
the committed artifact, add ``--output path/to/file.json.gz``. To refuse a build whose
input is not the file you hashed beforehand, add
``--expected-input-sha256 <hex>`` (nothing is written on a mismatch).
"""

import argparse
import gzip
import hashlib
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


def build(
    input_path: Path | str,
    output_path: Path | str = OUT,
    expected_input_sha256: str | None = None,
) -> dict:
    """Build the PIN artifact from an extracted GeoNames IN.txt. Returns its hashes/counts.

    Raises ValueError (writing nothing) if ``expected_input_sha256`` is given and does
    not match the SHA-256 of the input file's bytes.
    """
    input_path, output_path = Path(input_path), Path(output_path)
    if output_path.exists() and output_path.samefile(input_path):
        raise ValueError("output would overwrite the source file; nothing written")
    raw_input = input_path.read_bytes()
    input_sha256 = hashlib.sha256(raw_input).hexdigest()
    if expected_input_sha256 is not None and expected_input_sha256.strip().lower() != input_sha256:
        raise ValueError(
            f"input SHA-256 mismatch: expected {expected_input_sha256.strip().lower()}, "
            f"got {input_sha256}; nothing written"
        )
    states, districts, subs = [], [], []
    pins: dict[str, list] = {}

    def index(table: list[str], value: str) -> int:
        if value not in table:
            table.append(value)
        return table.index(value)

    for line in raw_input.decode("utf-8").splitlines():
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
        "source_input_sha256": input_sha256,
        "states": states, "districts": districts, "subs": subs,
        "pins": {pin: [s, d, sub, "|".join(places)] for pin, (s, d, sub, places) in sorted(pins.items())},
    }
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    gzipped = gzip.compress(raw, mtime=0)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(gzipped)
    return {
        "pins": len(pins),
        "raw_bytes": len(raw),
        "output_bytes": len(gzipped),
        "input_sha256": input_sha256,
        "output_sha256": hashlib.sha256(gzipped).hexdigest(),
        "output": str(output_path),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build app/data/pincodes.json.gz from an extracted GeoNames IN.txt (offline; downloads nothing).")
    parser.add_argument("input", help="Path to the extracted IN.txt (tab-separated) from GeoNames' IN.zip")
    parser.add_argument("--output", default=OUT, type=Path, help=f"Where to write (default: {OUT}); use a temp path to trial a build")
    parser.add_argument(
        "--expected-input-sha256", default=None,
        help="Refuse (writing nothing) unless this hex SHA-256 matches the input file's bytes",
    )
    args = parser.parse_args(argv)
    try:
        result = build(args.input, args.output, args.expected_input_sha256)
    except ValueError as exc:
        parser.error(str(exc))
    print(f"{result['pins']} PINs, {result['raw_bytes']} bytes -> {result['output']} ({result['output_bytes']} gzipped)")
    print(f"input_sha256={result['input_sha256']} (SHA-256 of the input file bytes passed in)")
    print(f"output_sha256={result['output_sha256']}")
    return 0


if __name__ == "__main__":
    main(sys.argv[1:])
