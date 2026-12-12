"""Write app/data/nic/nic_names.tsv: everyday English names for every NIC-2008 code, made by the configured model.

The official titles are 2008 government English ("Maintenance and repair of motor vehicles"); owners and the
model say "car repair garage". The names are only read by find_nic's embedding search, next to each title (app/nic.py); the owner
hears them in their own language from the assistant, and the portal still gets the official code and title.

Run from the repo root with a model key in the environment:  python scripts/build_nic_names.py
Review the output before committing: a wrong name steers every owner who says it.
"""
import asyncio
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from openai import AsyncOpenAI  # noqa: E402

from app.agent import llm_config  # noqa: E402
from app.nic import nic_titles  # noqa: E402

OUT = ROOT / "app" / "data" / "nic" / "nic_names.tsv"
BATCH = 60
PROMPT = (
    "You write a lookup list for Indian micro and small business owners registering on Udyam. For each NIC-2008 "
    "code below, write 2 to 5 short everyday English names a shop owner or their family would use for that work, "
    "separated by commas. Prefer words used in India (kirana, tiffin, dhaba, aaya, chakki, tent house, kabadi) "
    "where they fit, and name concrete products or trades (\"cricket bats\", \"sitar\", \"split AC fitting\"). "
    "Never repeat the official wording; never invent work the title does not cover. For a code too broad or "
    "too technical for a small business, give the plainest description. Reply with one line per code, exactly "
    "CODE<TAB>names, and nothing else."
)


async def batch(client, cfg, rows: list[tuple[str, str]]) -> dict[str, str]:
    lines = "\n".join(f"{code}\t{title}" for code, title in rows)
    for _ in range(3):
        try:
            response = await client.responses.create(
                model=cfg.model, reasoning={"effort": cfg.reasoning}, store=False,
                instructions=PROMPT, input=lines)
        except Exception as exc:  # A transient error: try the batch again.
            print("retry", type(exc).__name__, file=sys.stderr)
            continue
        names = {}
        for line in response.output_text.splitlines():
            code, _, text = line.partition("\t")
            if re.fullmatch(r"\d{5}", code.strip()) and text.strip():
                names[code.strip()] = re.sub(r"\s+", " ", text.strip())
        if all(code in names for code, _ in rows):
            return names
    return names


async def main() -> None:
    cfg = llm_config()
    client = AsyncOpenAI(api_key=cfg.api_key, base_url=cfg.base_url)
    rows = sorted(nic_titles().items())
    chunks = [rows[i:i + BATCH] for i in range(0, len(rows), BATCH)]
    sem = asyncio.Semaphore(8)

    async def run(chunk):
        async with sem:
            return await batch(client, cfg, chunk)

    names = {}
    for part in await asyncio.gather(*(run(chunk) for chunk in chunks)):
        names.update(part)
    missing = [code for code, _ in rows if code not in names]
    header = [
        "# Everyday English names for NIC-2008 codes: find_nic's embedding search reads them with each title.",
        f"# Written by {cfg.model} with scripts/build_nic_names.py; reviewed by a person before release.",
        "# Columns: code, names (comma-separated). Never shown to the owner as is.",
        "code\tnames",
    ]
    OUT.write_text("\n".join(header + [f"{code}\t{names[code]}" for code, _ in rows if code in names]) + "\n")
    print(json.dumps({"codes": len(rows), "named": len(names), "missing": missing[:20]}))


asyncio.run(main())
