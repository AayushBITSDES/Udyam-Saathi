"""F050: NIC eligibility rules (udyam_excluded.tsv) fail closed.

A missing, unreadable, empty or malformed rules file must never silently allow excluded NIC
codes: code validation (`check_nic`), lookup (`find_nic`) and the practice portal lists
(`portal_data`) all refuse, while the unrelated PIN/district data keeps working.
"""

import asyncio
import json
from pathlib import Path

import pytest

from app import lookup
from app.lookup import NicError, check_nic, find_nic, find_pin, nic_rule, nic_rules

TITLES = (
    "# NIC-2008 test titles.\n"
    "code\ttitle\n"
    "01111\tGrowing of cereals\n"
    "01462\tGrowing of vegetables\n"
    "47110\tRetail sale in non-specialised stores\n"
    "56210\tEvent catering\n"
)
VALID_RULES = (
    "# Udyam eligibility, test copy.\n"
    "prefix\trule\tsource\n"
    "01\texcluded\tOM test\n"
    "01462\tallowed\tOM test\n"
    "47\ttrade\tOM test\n"
    "92\texcluded\tOM test\n"
)
# Every cached reader of the NIC data, so a test pointing DATA at a temp dir (or back at the
# shipped data) never sees another test's entries. The PIN book cache is deliberately left
# alone: no test here patches PIN_DATA.
CACHED = (lookup.nic_rules, lookup.nic_titles, lookup.nic_keywords,
          lookup.nic_aliases, lookup.nic_index, lookup.portal_data)


def clear_caches() -> None:
    for reader in CACHED:
        reader.cache_clear()


@pytest.fixture
def nic_data(tmp_path, monkeypatch):
    """A temp DATA dir with minimal NIC titles and no rules file until a test writes one."""
    clear_caches()
    nic_dir = tmp_path / "nic"
    nic_dir.mkdir()
    (nic_dir / "nic2008.tsv").write_text(TITLES, encoding="utf-8")
    monkeypatch.setattr(lookup, "DATA", tmp_path)
    yield nic_dir
    clear_caches()


def write_rules(nic_dir: Path, body: str = VALID_RULES) -> None:
    (nic_dir / "udyam_excluded.tsv").write_text(body, encoding="utf-8")


def test_valid_rules_still_gate_codes(nic_data):
    write_rules(nic_data)
    check_nic("56210 Event catering")
    check_nic("01462")  # allowed exception under the excluded 01 division
    check_nic("47110")  # trade is allowed, with a note
    with pytest.raises(NicError, match="excluded"):
        check_nic("01111")
    excluded = json.loads(asyncio.run(find_nic("01111")))[0]
    assert excluded["note"] == "excluded: not covered by Udyam"
    assert "note" not in json.loads(asyncio.run(find_nic("01462")))[0]
    trade = json.loads(asyncio.run(find_nic("47110")))[0]
    assert trade["note"].startswith("trade:")
    codes = lookup.portal_data()["nic"]["codes"]
    assert "01111" not in codes and "56210" in codes


def test_shipped_rules_and_titles_load():
    clear_caches()
    try:
        assert nic_rule("01111") == "excluded"
        assert nic_rule("01462") == "allowed"
        assert nic_rule("47110") == "trade"
        check_nic("56210 Event catering")
        with pytest.raises(NicError, match="excluded"):
            check_nic("01111")
    finally:
        clear_caches()


def test_missing_rules_block_nic_paths_but_keep_pin_districts(nic_data):
    with pytest.raises(NicError, match="eligibility rules"):
        check_nic("56210 Event catering")
    with pytest.raises(NicError, match="eligibility rules"):
        nic_rule("01111")
    with pytest.raises(NicError, match="eligibility rules"):
        asyncio.run(find_nic("56210"))
    data = lookup.portal_data()
    assert data["nic"] == {"divisions": {}, "classes": {}, "codes": {}}
    assert "Thane" in data["districts"]["Maharashtra"]  # unrelated PIN data still served
    assert "421103" in find_pin("Shahad", "Kalyan")  # PIN lookup itself untouched


def test_rules_recover_when_file_restored(nic_data):
    # Exceptions are not cached: restoring the file needs no cache clear.
    with pytest.raises(NicError, match="eligibility rules"):
        nic_rules()
    write_rules(nic_data)
    assert nic_rule("01111") == "excluded"


def test_unreadable_rules_fail_closed(nic_data):
    (nic_data / "udyam_excluded.tsv").mkdir()  # a directory where the file should be
    with pytest.raises(NicError, match="eligibility rules"):
        nic_rules()
    with pytest.raises(NicError, match="eligibility rules"):
        check_nic("56210")


@pytest.mark.parametrize("body", [
    "",                                                     # empty file
    "# only a comment\nprefix\trule\tsource\n",             # header only, no rules
    "prefix\trule\tsource\n",                               # header only, no rules
    "code\trule\tsource\n01\texcluded\tOM\n",               # wrong header
    "prefix\trule\tsource\nab\texcluded\tOM\n",             # non-digit prefix
    "prefix\trule\tsource\n012\texcluded\tOM\n",            # 3-digit prefix is not a NIC level
    "prefix\trule\tsource\n01\tbanned\tOM\n",               # unknown rule
    "prefix\trule\tsource\n01\t\tOM\n",                     # empty rule
    "prefix\trule\tsource\n01\n",                           # missing rule column
    "prefix\trule\tsource\n01\texcluded\tOM\n01\tallowed\tOM\n",  # duplicate prefix
    "prefix\trule\tsource\n47\ttrade\tOM\n",                # no excluded rule at all
])
def test_empty_or_malformed_rules_fail_closed(nic_data, body):
    write_rules(nic_data, body)
    with pytest.raises(NicError, match="eligibility rules"):
        nic_rules()


def test_malformed_rules_block_lookup_and_portal_list(nic_data):
    write_rules(nic_data, "prefix\trule\tsource\n01\tbanned\tOM\n")
    with pytest.raises(NicError, match="eligibility rules"):
        asyncio.run(find_nic("01111"))
    data = lookup.portal_data()
    assert data["nic"]["codes"] == {}
    assert "Thane" in data["districts"]["Maharashtra"]
