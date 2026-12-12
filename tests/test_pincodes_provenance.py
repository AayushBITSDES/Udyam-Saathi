"""PIN artifact provenance checks (docs/pin-data-provenance.md).

The committed artifact is never rewritten here: the inventory test only reads it, and the
builder tests run on synthetic input with output under pytest's tmp_path.
"""

import gzip
import hashlib
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "app" / "data" / "pincodes.json.gz"

# Documented in docs/pin-data-provenance.md. A deliberate artifact replacement must update
# both constants there and here.
ARTIFACT_GZ_SHA256 = "412c03e449b0cab354fdfa2a1a924c86519f3bcca2e36cbdd605ba8e38c65f70"
ARTIFACT_RAW_SHA256 = "a2405179e9aa4d8dafc39d623c718869f9036f91d9bcfbf32adcbaccce43aad8"
ARTIFACT_SOURCE = "GeoNames postal codes for India (CC BY 4.0), https://www.geonames.org"


def load_builder():
    spec = importlib.util.spec_from_file_location("build_pincodes", ROOT / "scripts" / "build_pincodes.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def row(pin, place, state, district, sub):
    # GeoNames IN.txt columns the builder reads: 1=PIN, 2=place, 3=state, 5=district, 7=sub-district.
    return "\t".join(["IN", pin, place, state, "XX", district, "YY", sub])


SYNTHETIC = "\n".join([
    row("421301", "Kalyan City H.O", "Maharashtra", "Thane", "Kalyan"),
    row("421301", "Kalyan City S.O", "Maharashtra", "OtherDistrict", "OtherSub"),  # cleans to a duplicate place
    row("421301", "Kalyan Rs", "Maharashtra", "Thane", "Kalyan"),
    row("194201", "Leh H.O", "Jammu & Kashmir", "Leh", "Leh"),  # builder moves Leh/Kargil to Ladakh
    row("605001", "Pondicherry H.O", "Pondicherry", "Puducherry", "Pondicherry"),
    row("021301", "Leading Zero", "Maharashtra", "Thane", "Kalyan"),  # not a [1-9] PIN: skipped
    "IN\t421999\tToo Short",  # fewer than 8 columns: skipped
]) + "\n"


def test_committed_artifact_matches_documented_hash_and_inventory():
    gzipped = ARTIFACT.read_bytes()
    assert hashlib.sha256(gzipped).hexdigest() == ARTIFACT_GZ_SHA256
    assert gzipped[4:8] == b"\x00\x00\x00\x00"  # gzip mtime=0, as the builder writes

    raw = gzip.decompress(gzipped)
    assert hashlib.sha256(raw).hexdigest() == ARTIFACT_RAW_SHA256
    data = json.loads(raw)
    assert data["source"] == ARTIFACT_SOURCE
    # This artifact predates input-hash recording; a rebuild adds source_input_sha256.
    assert "source_input_sha256" not in data
    assert len(data["pins"]) == 19238
    assert len(data["states"]) == 36
    # The tables intern every accepted row, so they hold entries no PIN refers to.
    assert len(data["districts"]) == 658
    assert len(data["subs"]) == 10036
    referenced = [set(), set(), set()]
    for pin, (s, d, sub, places) in data["pins"].items():
        assert re.fullmatch(r"[1-9]\d{5}", pin)
        assert places
        for i, index in enumerate((s, d, sub)):
            referenced[i].add(index)
    assert [len(used) for used in referenced] == [36, 630, 5349]
    assert sum(1 for s, d, sub, _ in data["pins"].values() if data["subs"][sub] == "NA") == 1002
    s, d, sub, _ = data["pins"]["421301"]
    assert (data["states"][s], data["districts"][d], data["subs"][sub]) == ("Maharashtra", "Thane", "Kalyan")


def test_build_records_input_hash_and_applies_documented_adaptations(tmp_path):
    builder = load_builder()
    source = tmp_path / "IN.txt"
    source.write_text(SYNTHETIC, encoding="utf-8")
    output = tmp_path / "nested" / "pincodes.json.gz"

    result = builder.build(source, output)

    input_sha256 = hashlib.sha256(source.read_bytes()).hexdigest()
    assert result["input_sha256"] == input_sha256
    assert result["output_sha256"] == hashlib.sha256(output.read_bytes()).hexdigest()
    assert result["pins"] == 3

    data = json.loads(gzip.decompress(output.read_bytes()))
    assert data["source"] == ARTIFACT_SOURCE
    assert data["source_input_sha256"] == input_sha256
    assert list(data["pins"]) == ["194201", "421301", "605001"]  # sorted by PIN

    def resolved(pin):
        s, d, sub, places = data["pins"][pin]
        return data["states"][s], data["districts"][d], data["subs"][sub], places

    # Suffix-cleaned, de-duplicated places; the first row for a PIN keeps its district/sub.
    assert resolved("421301") == ("Maharashtra", "Thane", "Kalyan", "Kalyan City|Kalyan Rs")
    assert resolved("194201") == ("Ladakh", "Leh", "Leh", "Leh")
    assert resolved("605001") == ("Puducherry", "Puducherry", "Pondicherry", "Pondicherry")

    # Same input, same bytes (mtime=0), in this environment.
    again = tmp_path / "again.json.gz"
    builder.build(source, again)
    assert again.read_bytes() == output.read_bytes()


def test_build_refuses_an_unexpected_input_hash_and_writes_nothing(tmp_path):
    builder = load_builder()
    source = tmp_path / "IN.txt"
    source.write_text(SYNTHETIC, encoding="utf-8")
    output = tmp_path / "nested" / "pincodes.json.gz"

    with pytest.raises(ValueError, match="input SHA-256 mismatch"):
        builder.build(source, output, expected_input_sha256="0" * 64)
    assert not output.exists()


def test_build_cannot_overwrite_its_source(tmp_path):
    source = tmp_path / "IN.txt"
    source.write_bytes(SYNTHETIC.encode())
    with pytest.raises(ValueError, match="overwrite the source"):
        load_builder().build(source, source)
    assert source.read_bytes() == SYNTHETIC.encode()


def test_cli_prints_input_and_output_hashes(tmp_path, capsys):
    builder = load_builder()
    source = tmp_path / "IN.txt"
    source.write_text(SYNTHETIC, encoding="utf-8")
    output = tmp_path / "pincodes.json.gz"
    input_sha256 = hashlib.sha256(source.read_bytes()).hexdigest()

    assert builder.main([str(source), "--output", str(output), "--expected-input-sha256", input_sha256]) == 0
    shown = capsys.readouterr().out
    assert f"input_sha256={input_sha256}" in shown
    assert f"output_sha256={hashlib.sha256(output.read_bytes()).hexdigest()}" in shown
    # The CLI wrote only to the temp output; the committed artifact is untouched.
    assert hashlib.sha256(ARTIFACT.read_bytes()).hexdigest() == ARTIFACT_GZ_SHA256
