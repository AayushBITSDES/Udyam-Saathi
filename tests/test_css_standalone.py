"""CSS guards for the installable phone app: no accidental reloads, safe-area padding, focus kept visible."""

import re
from pathlib import Path

CSS_DIR = Path(__file__).resolve().parents[1] / "web" / "css"


def read_css(name):
    return (CSS_DIR / name).read_text(encoding="utf-8")


def all_css():
    return "\n".join(path.read_text(encoding="utf-8") for path in sorted(CSS_DIR.glob("*.css")))


def test_html_and_body_stop_pull_to_refresh():
    rule = re.search(r"html,\s*body\s*\{(?P<body>[^}]*)\}", read_css("base.css"))
    assert rule, "base.css should style html and body together"
    assert re.search(r"overscroll-behavior-y:\s*none", rule.group("body"))


def test_safe_area_insets_are_used():
    css = all_css()
    assert "env(safe-area-inset-top)" in css
    assert "env(safe-area-inset-bottom)" in css


def test_no_focus_visible_outline_is_removed():
    removed = []
    for path in sorted(CSS_DIR.glob("*.css")):
        for selector, body in re.findall(r"([^{}]*:focus-visible[^{}]*)\{([^}]*)\}", path.read_text(encoding="utf-8")):
            if re.search(r"outline:\s*none", body):
                removed.append(f"{path.name}: {selector.strip()}")
    assert not removed, "focus-visible outlines were removed: " + ", ".join(removed)
