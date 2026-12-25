"""Add, replace or remove a partner in the file PARTNERS_FILE names.

    python scripts/partner.py partners.json acme https://app.acme.example
    python scripts/partner.py partners.json acme https://app.acme.example --conversations 50 --per-day 5000
    python scripts/partner.py partners.json acme https://app.acme.example --result-url https://api.acme.example/saathi
    python scripts/partner.py partners.json acme --remove

Adding prints the partner's secret once; the file keeps only its hash. With --result-url it also prints the secret that
results are signed with, which the file has to keep. Running it again for the same partner makes a
new secret and ends the old one. A running server picks the change up by itself.
"""

import argparse
import hashlib
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.partners import CONVERSATIONS, PER_DAY, _parse  # noqa: E402


def save(path: Path, data: dict) -> None:
    """Checked, then swapped in whole, so a running server never reads half a file. Readable by its owner only."""
    text = json.dumps(data, indent=2) + "\n"
    _parse(text)
    handle, temporary = tempfile.mkstemp(dir=path.resolve().parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(text)
        if path.exists():  # Keep it readable by the server's own user, where root runs this.
            owner = path.stat()
            os.chmod(temporary, owner.st_mode & 0o777)
            if hasattr(os, "geteuid") and os.geteuid() == 0:
                os.chown(temporary, owner.st_uid, owner.st_gid)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("file", type=Path)
    parser.add_argument("name", help="lower-case letters, digits and hyphens")
    parser.add_argument("origins", nargs="*", help="sites that show the widget, like https://app.example.com")
    parser.add_argument("--conversations", type=int, default=CONVERSATIONS, help="open at once")
    parser.add_argument("--per-day", type=int, default=PER_DAY, help="started in one UTC day")
    parser.add_argument("--result-url", default="", help="where the partner's server hears that a form was submitted")
    parser.add_argument("--remove", action="store_true")
    args = parser.parse_args(argv)
    data = {"token_key": secrets.token_urlsafe(32), "partners": {}}
    if args.file.exists():
        data = json.loads(args.file.read_text(encoding="utf-8"))
    if args.remove:
        if data["partners"].pop(args.name, None) is None:
            print(f"No partner named {args.name}.")
            return 1
        save(args.file, data)
        print(f"Removed {args.name}. Conversations already open carry on until they end.")
        return 0
    if not args.origins:
        parser.error("give at least one site, like https://app.example.com")
    secret = f"us_{secrets.token_urlsafe(32)}"
    data["partners"][args.name] = {
        "secret_sha256": hashlib.sha256(secret.encode()).hexdigest(), "origins": args.origins,
        "conversations": args.conversations, "per_day": args.per_day,
    }
    if args.result_url:
        signing = f"sign_{secrets.token_urlsafe(32)}"
        data["partners"][args.name] |= {"result_url": args.result_url, "signing_secret": signing}
    try:
        save(args.file, data)
    except ValueError as exc:
        print(f"Not saved: {exc}. A site is written like https://app.example.com, with no path, and a result address "
              "like https://api.example.com/saathi.")
        return 1
    if args.result_url:
        print(f"Results are signed with this, for the partner's server to check them:\n{signing}")
    print(f"Saved {args.name}. Its secret, shown only now, belongs on the partner's server:\n{secret}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
