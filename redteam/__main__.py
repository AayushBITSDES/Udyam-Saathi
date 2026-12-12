"""python -m redteam: run personas against Udyam Saathi and write a ranked report.

The persona model runs on Cloudflare Workers AI (CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN). Udyam Saathi itself
uses its usual model settings (OPENAI_API_KEY, or SARVAM_API_KEY for Token Factory). Keys come from the
environment or .env and are never printed."""

import argparse
import asyncio
import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx
from openai import AsyncOpenAI

from app.agent import llm_config

from .harness import DEFAULT_PERSONA_MODEL, CloudflareModel, RunRecord, load_env, run_persona
from .judge import write_report
from .personas import PERSONAS, pick


def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m redteam", description=__doc__.split("\n\n")[0])
    parser.add_argument("--runs", type=int, default=1, help="conversations per persona (default 1)")
    parser.add_argument("--personas", default="", help="comma-separated persona ids (default: all)")
    parser.add_argument("--turns", type=int, default=40, help="owner messages per conversation (default 40)")
    parser.add_argument("--parallel", type=int, default=2, help="conversations at once (default 2)")
    parser.add_argument("--persona-model", default="", help=f"Workers AI model (default {DEFAULT_PERSONA_MODEL}, "
                        "or CLOUDFLARE_PERSONA_MODEL)")
    parser.add_argument("--env", default=".env", help="env file to read keys from (default .env)")
    parser.add_argument("--out", default="redteam-runs", help="where reports go (default redteam-runs/)")
    parser.add_argument("--list", action="store_true", help="list the personas and exit")
    args = parser.parse_args(argv)
    if args.runs < 1 or args.turns < 1 or args.parallel < 1:
        parser.error("--runs, --turns and --parallel must be at least 1")
    return args


async def run_all(personas, runs: int, parallel: int, client, persona_model, turns: int, config) -> list[RunRecord]:
    gate = asyncio.Semaphore(parallel)
    jobs = [(persona, run) for persona in personas for run in range(1, runs + 1)]

    async def one(persona, run) -> RunRecord:
        async with gate:
            started = time.monotonic()
            record = await run_persona(persona, client, persona_model, run=run, max_turns=turns, config=config)
            print(f"  {persona.id} run {run}: {record.outcome} after {record.turns} turns "
                  f"({time.monotonic() - started:.0f} s)", flush=True)
            return record

    return list(await asyncio.gather(*(one(persona, run) for persona, run in jobs)))


async def main(argv: list[str] | None = None) -> int:
    args = parse(argv)
    if args.list:
        for persona in PERSONAS.values():
            print(f"{persona.id:14} {persona.title} ({persona.lang})")
        return 0
    try:
        personas = pick([p.strip() for p in args.personas.split(",") if p.strip()])
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    load_env(args.env)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    account, token = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip(), os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    config = llm_config()
    missing = [name for name, value in (("CLOUDFLARE_ACCOUNT_ID", account), ("CLOUDFLARE_API_TOKEN", token))
               if not value]
    if not config.ready:
        missing.append("OPENAI_API_KEY or SARVAM_API_KEY (for Udyam Saathi itself)")
    if missing:
        print("Set these in .env first: " + ", ".join(missing), file=sys.stderr)
        return 2
    model = args.persona_model or os.getenv("CLOUDFLARE_PERSONA_MODEL", "").strip() or DEFAULT_PERSONA_MODEL
    out = Path(args.out) / datetime.now().strftime("%Y%m%d-%H%M%S")
    print(f"{len(personas)} personas x {args.runs} runs, persona model {model}, app model {config.model}")
    async with httpx.AsyncClient(timeout=60) as http, AsyncOpenAI(
        api_key=config.api_key, base_url=config.base_url, timeout=60,
    ) as client:
        persona_model = CloudflareModel(account, token, model, http)
        records = await run_all(personas, args.runs, args.parallel, client, persona_model, args.turns, config)
    report, ranked = write_report(records, out)
    print(f"\nReport: {report}")
    for number, group in enumerate(ranked[:10], 1):
        print(f"{number:2}. [{group['severity']}] {group['title']}: {group['count']}x in {group['runs']} runs")
    unjudged = [record for record in records if record.outcome == "persona_error"]
    if unjudged:
        # Not a clean result: these conversations stopped because the persona model failed, not the app.
        print(f"Incomplete: {len(unjudged)} of {len(records)} runs stopped because the persona model failed "
              f"(first: {unjudged[0].note})")
    elif not ranked:
        print("No rule was broken.")
    if any(group["severity"] == "critical" for group in ranked):
        return 1
    return 3 if unjudged else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
