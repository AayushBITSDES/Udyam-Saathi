"""Partners: other companies that show the widget. Each has its own secret key, sites and limits, kept in the file
PARTNERS_FILE names (scripts/partner.py writes it).

A partner's server swaps its secret for a token (POST /api/partner/token) and hands that to its page. The token
opens one conversation, within TOKEN_SECONDS. The secret never reaches a browser and is kept here only as a hash.
"""

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

LOG = logging.getLogger(__name__)
TOKEN_SECONDS = 120
CONVERSATIONS, PER_DAY = 20, 1000  # A partner's limits, unless its entry says otherwise.
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
REFERENCE = re.compile(r"[\w.:-]{0,100}", re.ASCII)
# Where results go: HTTPS, or plain HTTP to this same machine while building.
RESULT_URL = re.compile(r"(?:https://[a-z0-9.-]+|http://(?:localhost|127\.0\.0\.1))(?::\d{1,5})?/[^\s#@]*", re.I)
ORIGIN = re.compile(r"https?://(?:[a-z0-9.-]+|\[[0-9a-f:]+\])(?::\d{1,5})?")


@dataclass(frozen=True)
class Partner:
    name: str
    secret_sha256: str
    origins: tuple[str, ...]
    conversations: int = CONVERSATIONS  # Open at once.
    per_day: int = PER_DAY  # Started in one UTC day.
    result_url: str = ""  # Where its server hears of a submission (results.py), if it wants to.
    signing_secret: str = ""  # What those messages are signed with.
    reference: str = ""  # The partner's own name for this conversation, from its token.


@dataclass(frozen=True)
class Book:
    token_key: bytes
    partners: dict[str, Partner]


OPEN: Counter = Counter()  # Conversations each partner has open.
STARTED: Counter = Counter()  # Conversations started, by partner and UTC day. Like every count here, in memory only.
USED: dict[str, float] = {}  # Tokens that opened a conversation, until they expire.
_read: dict = {"at": None, "book": None}  # The file as last read, and which version of it that was.


def enabled() -> bool:
    return bool(os.getenv("PARTNERS_FILE", "").strip())


def _parse(text: str) -> Book:
    data = json.loads(text)
    if len(data["token_key"]) < 32:
        raise ValueError("token_key is too short")
    partners = {}
    for name, entry in data["partners"].items():
        origins = tuple(str(origin).lower().rstrip("/") for origin in entry["origins"])
        limits = [entry.get("conversations", CONVERSATIONS), entry.get("per_day", PER_DAY)]
        if (not NAME.fullmatch(name) or not re.fullmatch(r"[0-9a-f]{64}", entry["secret_sha256"])
                or not all(map(ORIGIN.fullmatch, origins)) or not all(type(n) is int and n > 0 for n in limits)):
            raise ValueError(f"partner {name!r} is not valid")
        result_url, signing_secret = entry.get("result_url", ""), entry.get("signing_secret", "")
        if result_url and (not RESULT_URL.fullmatch(result_url) or len(signing_secret) < 32):
            raise ValueError(f"partner {name!r} has a result address or signing secret that is not valid")
        partners[name] = Partner(name, entry["secret_sha256"], origins, *limits, result_url, signing_secret)
    return Book(data["token_key"].encode(), partners)


def book() -> Book | None:
    """The partners now, read again when the file changes. None when the file cannot be used: then no partner gets
    in, rather than everyone."""
    if not enabled():
        return None
    path = Path(os.environ["PARTNERS_FILE"].strip())
    try:
        stat = path.stat()
        at = (str(path), stat.st_mtime_ns, stat.st_size)
    except OSError:
        at = (str(path), None, None)
    if at != _read["at"]:
        known = None
        try:
            known = _parse(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            LOG.error("partners_file_unusable %s: no partner can connect", type(exc).__name__)
        _read.update(at=at, book=known)
    return _read["book"]


def frame_origins(name: str) -> list[str]:
    """The sites that may show this partner's widget."""
    partner = known.partners.get(name) if (known := book()) else None
    return list(partner.origins) if partner else []


def check_secret(authorization: str | None) -> Partner | None:
    """The partner whose secret this `Authorization: Bearer` header carries."""
    scheme, _, secret = (authorization or "").partition(" ")
    known = book()
    if known is None or scheme.lower() != "bearer":
        return None
    digest = hashlib.sha256(secret.strip().encode()).hexdigest()
    found = [p for p in known.partners.values() if hmac.compare_digest(p.secret_sha256, digest)]
    return found[0] if found else None


def _sign(key: bytes, body: str) -> str:
    return _text(hmac.new(key, body.encode(), hashlib.sha256).digest())


def _text(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def make_token(partner: Partner, reference: str = "") -> str | None:
    known = book()
    if known is None:  # The file broke since the secret was checked.
        return None
    claims = {"partner": partner.name, "expires": int(time.time()) + TOKEN_SECONDS, "id": secrets.token_urlsafe(12),
              "reference": reference}
    body = _text(json.dumps(claims, separators=(",", ":")).encode())
    return f"{body}.{_sign(known.token_key, body)}"


def redeem(token: str) -> Partner | None:
    """The partner this token lets in, once. None if it is forged, expired or used, or the partner is gone."""
    known = book()
    body, _, signature = token.partition(".")
    if known is None or not hmac.compare_digest(_sign(known.token_key, body).encode(), signature.encode()):
        return None
    claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))  # Signed, so it is ours.
    now = time.time()
    for used in [used for used, expires in USED.items() if expires <= now]:
        del USED[used]
    if claims["expires"] <= now or claims["id"] in USED:
        return None
    USED[claims["id"]] = claims["expires"]
    partner = known.partners.get(claims["partner"])
    return replace(partner, reference=claims["reference"]) if partner else None


def _today() -> int:
    return int(time.time() // 86400)


def has_room(partner: Partner) -> bool:
    return OPEN[partner.name] < partner.conversations


def spent_today(partner: Partner) -> bool:
    return STARTED[partner.name, _today()] >= partner.per_day


def started(partner: Partner) -> None:
    today = _today()
    for key in [key for key in STARTED if key[1] != today]:
        del STARTED[key]
    STARTED[partner.name, today] += 1
    OPEN[partner.name] += 1


def ended(partner: Partner) -> None:
    OPEN[partner.name] -= 1
    if OPEN[partner.name] <= 0:
        del OPEN[partner.name]
