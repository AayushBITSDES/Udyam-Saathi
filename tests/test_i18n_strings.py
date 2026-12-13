"""Every word the phone shows, in all 10 languages: the string tables in web/, the code that must use them, and
every error text the server can send, each with a translation the browser can find."""

import ast
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
UI_LANGS = ("en", "hi", "gu", "bn", "mr", "pa", "kn", "te", "ta", "ml")
SAME_AS_ENGLISH = {"f_pan", "f_gstin", "f_ifsc", "pan", "gstin", "ifsc"}  # Official terms, written the same in every language.
TABLE_FILES = ("i18n-strings.js", "i18n-fields.js", "i18n-notices.js", "i18n-errors.js", "i18n-review.js", "base.js")
# Only a broken client gets these: the phone never sends such a message, so the owner never sees them.
PROTOCOL_ERRORS = {"Send a JSON message.", "Unrecognized message type.", "Unrecognized portal event.",
                   "PAN validation event is missing ok."}


def string_tables():
    """Every table of UI strings in the web scripts, as (file, {lang: {key: text}}). Reads the JS source directly."""
    tables = []
    for name in TABLE_FILES:
        source = (WEB / name).read_text()
        table = {}
        for match in re.finditer(r"\b(en|hi|gu|bn|mr|pa|kn|te|ta|ml): \{", source):
            depth, i, quoted = 0, match.end() - 1, False
            while True:  # Find the closing brace, skipping braces inside strings.
                ch = source[i]
                if quoted:
                    if ch == "\\":
                        i += 1
                    elif ch == '"':
                        quoted = False
                elif ch == '"':
                    quoted = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        break
                i += 1
            block = source[match.end():i]
            pairs = re.findall(r'(?:^|[,{])\s*([A-Za-z_]+): ("(?:[^"\\]|\\.)*")', block, re.M)
            if match.group(1) == "en" and table:
                tables.append((name, table))
                table = {}
            table[match.group(1)] = {key: json.loads(text) for key, text in pairs}
        if table:
            tables.append((name, table))
    return tables


def english_errors():
    """{English text: key} for every err* string, across all the tables."""
    found = {}
    for _, table in string_tables():
        for key, text in table["en"].items():
            if key.startswith("err"):
                assert text not in found, (text, key, found.get(text))  # app.js finds the first key with this text.
                found[text] = key
    return found


def server_error_texts():
    """Every text app/ can put in an {"type": "error"} event, read from the source with ast, so no way of writing one
    is missed: a literal or a constant in the event itself, or str(exc) of an exception the handler catches, which
    means every text that class is raised with anywhere in app/ (or its default text when raised bare).
    Returns (texts, caught classes, places the text is built at run time and so can't be translated)."""
    trees = {path.name: ast.parse(path.read_text()) for path in sorted((ROOT / "app").glob("*.py"))}
    constants = {}
    for tree in trees.values():
        for node in tree.body:
            value = getattr(node, "value", None)
            if isinstance(node, ast.Assign) and isinstance(value, ast.Constant) and isinstance(value.value, str):
                names = [target.id for target in node.targets if isinstance(target, ast.Name)]
                constants.update(dict.fromkeys(names, value.value))

    def error_message(node):
        """The message node of an {"type": "error", "message": ...} dict, else None."""
        if not isinstance(node, ast.Dict):
            return None
        items = {key.value: value for key, value in zip(node.keys, node.values) if isinstance(key, ast.Constant)}
        kind = items.get("type")
        return items.get("message") if isinstance(kind, ast.Constant) and kind.value == "error" else None

    texts, classes, unknown, raised_from = set(), set(), [], set()

    def text_of(node, where):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            texts.add(node.value)
        elif isinstance(node, ast.Name) and node.id in constants:
            texts.add(constants[node.id])
        else:
            unknown.append(f"{where}:{node.lineno} {ast.unparse(node)}")

    for name, tree in trees.items():
        for handler in ast.walk(tree):
            if not isinstance(handler, ast.ExceptHandler) or handler.name is None:
                continue
            for node in ast.walk(handler):
                message = error_message(node)
                if (isinstance(message, ast.Call) and isinstance(message.func, ast.Name) and message.func.id == "str"
                        and len(message.args) == 1 and isinstance(message.args[0], ast.Name)
                        and message.args[0].id == handler.name):
                    caught = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
                    classes |= {item.id for item in caught}
                    raised_from.add(id(message))
        for node in ast.walk(tree):
            message = error_message(node)
            if message is not None and id(message) not in raised_from:
                text_of(message, name)

    for name, tree in trees.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and isinstance(node.exc.func, ast.Name):
                if node.exc.func.id in classes and node.exc.args:
                    text_of(node.exc.args[0], name)
            if isinstance(node, ast.ClassDef) and node.name in classes:
                for call in ast.walk(node):  # A default text: super().__init__("...").
                    if (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                            and call.func.attr == "__init__" and call.args):
                        text_of(call.args[0], name)
    return texts, classes, unknown


@pytest.mark.parametrize("code", UI_LANGS)
def test_every_ui_string_is_written_in_each_language(code):
    tables = string_tables()
    assert len(tables) >= 7  # i18n-strings, fields, notices, errors, and the three blocks in base.js.
    for name, table in tables:
        english = table["en"]
        assert code in table, (name, code)
        words = table[code]
        assert set(words) == set(english), (name, code, set(english) ^ set(words))
        assert all(text.strip() for text in words.values()), (name, code)
        if code != "en":  # Nothing falls back to English, apart from official terms.
            assert {key for key in english if words[key] == english[key]} <= SAME_AS_ENGLISH, (name, code)


def test_the_fixed_spots_have_their_keys_in_every_language():
    tables = {}
    for name, table in string_tables():
        if name == "base.js":
            continue
        merged = tables.setdefault(name, {})
        for code, words in table.items():
            merged.setdefault(code, {}).update(words)
    fields = ["f_" + field for field in ("aadhaar", "name", "mobile", "email", "social_category", "gender", "divyang",
              "organisation_type", "pan", "pan_name", "pan_dob", "itr_filed", "gstin", "investment", "turnover",
              "business_name", "incorporation_date", "start_date", "activity", "nic_code", "workers_male",
              "workers_female", "workers_other", "address_flat", "address_premises", "address_village",
              "address_block", "address_road", "address_city", "pin", "state", "district", "bank_name", "ifsc",
              "bank_account")]
    assert {"otpTitle", "otpHint", "otpErr"} <= set(tables["i18n-strings.js"]["ta"])
    assert set(fields) <= set(tables["i18n-fields.js"]["kn"])
    for code in UI_LANGS:
        for name in ("i18n-notices.js", "i18n-errors.js"):
            assert set(tables[name][code]) == set(tables[name]["en"]), (name, code)


@pytest.mark.parametrize("code", UI_LANGS)
def test_each_language_names_all_twelve_months(code):
    fields = next(table for name, table in string_tables() if name == "i18n-fields.js" and "months" in table["en"])
    months = fields[code]["months"].split(", ")  # progress.js splits on ", " when a browser has no date data.
    assert len(months) == 12 and len(set(months)) == 12 and all(month.strip() == month for month in months), code


def test_every_static_ui_key_has_all_ten_languages():
    html = (WEB / "index.html").read_text()
    strings_js = (
        (WEB / "i18n-strings.js").read_text()
        + (WEB / "i18n-redesign.js").read_text()
        + (WEB / "i18n-redesign-south.js").read_text()
        + (WEB / "i18n-notices.js").read_text()
        + (WEB / "i18n-errors.js").read_text()
        + (WEB / "i18n-review.js").read_text()
    )
    base_js = (WEB / "base.js").read_text()
    keys = set(re.findall(r'data-i18n(?:-(?:ph|aria|title))?="([^"]+)"', html))
    assert {"pickerTitle", "pickerSub", "welcomeHello", "welcomeSub", "watchDemo", "llmBanner", "pressMic"} <= keys
    for lang in UI_LANGS:
        for key in keys:
            pattern = rf"\b{re.escape(key)}:"
            assert re.search(pattern, strings_js) or re.search(pattern, base_js), (lang, key)
    for key in ("portalClosedNotice", "reopenForm"):
        assert len(re.findall(rf"\b{key}:", strings_js)) == 10


def test_every_string_file_is_loaded_before_the_scripts_that_use_it():
    html = (WEB / "index.html").read_text()
    scripts = re.findall(r'<script src="([^"]+)"></script>', html)
    for name in TABLE_FILES[:-1]:
        assert scripts.index(name) < scripts.index("base.js"), name


def test_no_pop_up_or_label_is_written_in_english_in_the_code():
    for name in ("app.js", "cards.js", "chat.js", "live.js", "portal.js", "recorder.js", "review.js", "screens.js",
                 "sheets.js", "speech.js"):
        source = (WEB / name).read_text()
        assert not re.search(r'showToast\(\s*["\'`]', source), name
        assert not re.search(r'appendErrorBubble\(\s*["\'`]', source), name
        assert not re.search(r'setAttribute\("aria-label",\s*["\'`]', source), name


def test_the_error_finder_sees_every_way_an_error_is_written():
    texts, classes, unknown = server_error_texts()
    from app.main import LOCKED
    from app.session import AadhaarLocked
    from app.turns import DEMO_DEAF

    assert {"BadMessage", "SarvamError", "AadhaarLocked"} <= classes
    assert {
        "No speech was detected. Try recording again.",  # raise BadMessage("...")
        DEMO_DEAF,  # raise BadMessage(CONSTANT)
        str(AadhaarLocked()),  # raise AadhaarLocked(), its text set in __init__
        "Sarvam could not read the photo.",  # raise SarvamError("...") in sarvam.py
        "Demo is off on this server.",  # raise BadMessage("...") in main.py
        LOCKED,  # {"type": "error", "message": CONSTANT}
        "Sarvam key not set",  # {"type": "error", "message": "..."}
    } <= texts
    assert len(texts) >= 30
    assert unknown == []  # An f-string or a joined text can't match a translation: give it a fixed text.


def test_every_server_error_message_has_a_translation_key():
    texts, _, _ = server_error_texts()
    translated = english_errors()
    missing = sorted(texts - PROTOCOL_ERRORS - set(translated))
    assert missing == [], f"Add these to web/i18n-errors.js in all 10 languages: {missing}"
    assert PROTOCOL_ERRORS <= texts  # Still sent as written, so the list above stays true.


@pytest.mark.parametrize("code", UI_LANGS)
def test_each_server_error_reads_in_each_language(code):
    """What app.js does with an error event: the English text names the key, the owner's language gives the words."""
    texts, _, _ = server_error_texts()
    translated = english_errors()
    words = {}
    for _, table in string_tables():
        words.update(table[code])
    for text in sorted(texts - PROTOCOL_ERRORS):
        shown = words[translated[text]]
        assert shown.strip(), (code, text)
        assert (shown == text) == (code == "en"), (code, text, shown)
