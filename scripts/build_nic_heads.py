"""Rebuild app/data/nic/nic2008_heads.tsv (the 2-digit divisions and 4-digit classes of NIC-2008).

The portal's three "Choose N Digit NIC Code" dropdowns need these titles; nic2008.tsv keeps only the
five-digit sub-classes. Needs openpyxl (`pip install openpyxl`) and MoSPI's workbook:
https://www.mospi.gov.in/uploads/documents/publicDocuments/1760616763355-NIC_2008.xlsx

    python scripts/build_nic_heads.py NIC_2008.xlsx
"""

import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "app" / "data" / "nic" / "nic2008_heads.tsv"
HEADER = """# NIC-2008 (National Industrial Classification 2008), 2-digit divisions and 4-digit classes only.
# Columns: code (a string: leading zeros kept), title (official nicdesc, unchanged).
# Source: National Industrial Classification 2008, National Statistics Office, Ministry of Statistics and
# Programme Implementation (MoSPI), Government of India. Reused with attribution under MoSPI's copyright policy.
# https://www.mospi.gov.in/uploads/documents/publicDocuments/1760616763355-NIC_2008.xlsx
code\ttitle
"""


def main(path: str) -> None:
    from openpyxl import load_workbook

    sheet = load_workbook(path, read_only=True).worksheets[0]
    rows = []
    for code, title in sheet.iter_rows(min_row=2, max_col=2, values_only=True):
        code, title = str(code or "").strip(), " ".join(str(title or "").split())
        if code.isdigit() and len(code) in (2, 4) and title:
            rows.append(f"{code}\t{title}")
    OUT.write_text(HEADER + "\n".join(rows) + "\n", encoding="utf-8")
    print(f"{len(rows)} rows -> {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
