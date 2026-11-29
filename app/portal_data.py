"""Lists the practice portal loads once: districts per state (from the PIN data) and NIC-2008 titles.

The portal's State, District and DIC dropdowns and its three NIC dropdowns read these, so what the
assistant fills (a district from a PIN, a five-digit NIC code) is always one of the options shown.
"""

from functools import lru_cache

from .nic import nic_rule, nic_titles, tsv_rows
from .pin import book


@lru_cache(maxsize=1)
def portal_data() -> dict:
    pins = book()
    districts: dict[str, set[str]] = {state: set() for state in pins.states}
    for s, d, _, _ in pins.pins.values():
        name = pins.districts[d]
        if name and name != "NA":
            districts[pins.states[s]].add(name)
    heads = {row[0]: row[1] for row in tsv_rows("nic2008_heads.tsv") if len(row) == 2}
    codes = {code: title for code, title in nic_titles().items() if nic_rule(code) != "excluded"}
    for code, title in codes.items():  # MoSPI's list has a code (20313) whose class has no row of its own.
        heads.setdefault(code[:4], title)
    return {
        "districts": {state: sorted(names) for state, names in sorted(districts.items())},
        "nic": {
            "divisions": {code: title for code, title in heads.items() if len(code) == 2},
            "classes": {code: title for code, title in heads.items() if len(code) == 4},
            "codes": codes,
        },
    }
