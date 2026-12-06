"""PORTAL_TARGET=official: the browser portal opens the real Udyam registration form instead of the practice one.

The official site is ASP.NET WebForms: every control is `ctl00_ContentPlaceHolder1_*`, each question is a
bold numbered label in a `.form-group`, and many changes post the page back (UpdatePanels) and redraw it.
So each fill finds its control by the official ID when we know it, or else by the label words (the
practice portal copies the official wording), types it as keystrokes, and waits for the postback to end.

What stays with the owner: the driver never ticks a declaration and never presses a button there.
Validate & Generate OTP, PAN Validate, Add Unit, Add Activity and Submit are the owner's own taps on the
screencast. The driver only scrolls the button into view. One exception: the owner types the Aadhaar OTP in
the phone's OTP sheet, and pressing Send there is their press of the form's Validate. The driver then types
that code and presses Validate, as it does on the practice portal. A field the form has not shown yet is held
and tried again once the owner gets past the next step; a field that is on screen but could not be
placed is reported (`report(name, False)`) so the model asks the owner to fill it there.

The steps are read off the page (the OTP box, the PAN section, the rest of the form, the Udyam number)
and relayed to the app the way the practice portal's events are. Nothing is logged except exception types.
"""

import asyncio
import logging
import os
import re
from collections.abc import Callable
from contextlib import suppress
from urllib.parse import urlsplit

from .browser_portal import PortalDriver, SendBytes, portal_mode
from .session import Send

LOG = logging.getLogger(__name__)
OFFICIAL_URL = "https://udyamregistration.gov.in/UdyamRegistration.aspx"
PREFIX = "ctl00_ContentPlaceHolder1_"
TYPE_DELAY_MS = 35
POSTBACK_TIMEOUT_MS = 20000
WATCH_EVERY = 1.0
Report = Callable[[str, bool], None]

# Our field: (the official control ID where the page's own scripts name it, the words its label starts with).
CONTROLS = {
    "aadhaar": ("txtadharno", "Aadhaar Number"),
    "name": ("txtownername", "Name of Entrepreneur"),
    "organisation_type": ("ddlTypeofOrg", "Type of Organisation"),
    "pan": ("txtPan", "PAN"),
    "pan_name": ("", "Name of PAN Holder"),
    "pan_dob": ("txtdob", "DOB or DOI"),
    "itr_filed": ("", "Have you filed the ITR"),
    "gstin": ("rblWhetherGstn", "Do you have GSTIN"),
    "business_name": ("", "Name of Enterprise"),
    "mobile": ("txtmobile", "Mobile Number"),
    "email": ("txtemail", "Email"),
    "social_category": ("", "Social Category"),
    "gender": ("", "Gender"),
    "divyang": ("", "Specially Abled"),
    "address_flat": ("", "Flat/Door/Block No"),
    "address_premises": ("", "Name of Premises/ Building"),
    "address_village": ("", "Village/Town"),
    "address_block": ("", "Block"),
    "address_road": ("", "Road/ Street/ Lane"),
    "address_city": ("", "City"),
    "pin": ("", "Pin"),
    "state": ("", "State"),
    "district": ("", "District"),
    "incorporation_date": ("txtdateIncorporation", "Date of Incorporation"),
    "start_date": ("txtcommencedate", "Date of Commencement"),
    "bank_name": ("", "Bank Name"),
    "ifsc": ("", "IFS Code"),
    "bank_account": ("", "Bank Account Number"),
    "activity": ("", "Major Activity"),
    "workers_male": ("txtNoofpersonMale", "Male"),
    "workers_female": ("txtNoofpersonFemale", "Female"),
    "workers_other": ("txtNoofpersonOthers", "Others"),
    "investment": ("txtDepCost", "Written Down Value"),
    "turnover": ("txtTotalTurnoverA", "Total Turnover (A)"),
}
# The step at which the official form shows each field: 1 at the start, 2 once the Aadhaar OTP is
# verified, 3 once PAN is validated. Before its step a field is held, not reported missing.
STEP = {name: 1 for name in ("aadhaar", "name")}
STEP.update({name: 2 for name in ("organisation_type", "pan", "pan_name", "pan_dob")})
# Picked through the form's own NIC search and Add Activity: the owner does it on screen.
ON_SCREEN = frozenset({"nic_code"})
DIGITS = frozenset({"aadhaar", "mobile", "pin", "bank_account", "workers_male", "workers_female", "workers_other",
                    "investment", "turnover"})
CODES = frozenset({"pan", "ifsc"})
BUTTONS = {  # What the owner presses for each portal action, matched against the button's text.
    "generate_otp": "Validate & Generate OTP",
    "validate_pan": "PAN Validate",
    "add_plant": "Add Unit",
}

# Finds the control for one field, tags it data-saathi=tag, and says how to fill it. A radio group or a list
# is matched against the value by its visible text: the official options carry codes as values and
# bilingual text ("Proprietary / एकल स्वामित्व").
LOCATE_JS = r"""({id, label, value, tag}) => {
  const seen = (el) => !!el && !el.disabled && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden";
  const norm = (s) => String(s || "").replace(/\s+/g, " ").replace(/^[\s\d.)]+(?=\S)/, "").replace(/[\s*:]+$/, "").trim().toLowerCase();
  const word = (s) => norm(String(s || "").split(" / ")[0]);
  const pick = (items, text) => {
    const want = word(value);
    if (!want) return null;
    return items.find((i) => word(text(i)) === want) ||
      items.find((i) => { const t = word(text(i)); return t && (t.startsWith(want) || want.startsWith(t)); }) || null;
  };
  const CONTROL = "input:not([type]), input[type=text], input[type=tel], input[type=email], input[type=number], " +
    "input[type=date], input[type=radio], select, textarea";
  const find = () => {
    const own = id ? document.getElementById(id) : null;
    if (own && own.matches(CONTROL)) return seen(own) || own.type === "radio" ? own : null;
    if (own) { const radio = Array.from(own.querySelectorAll("input[type=radio]")).find(seen); if (radio) return radio; }
    if (!label) return null;
    const want = norm(label);
    const heads = Array.from(document.querySelectorAll("b, strong, label, span, td, th, legend, p, div"))
      .filter((h) => h.textContent.length < 160 && seen(h));
    for (const exact of [true, false]) {
      for (const h of heads) {
        const t = norm(h.textContent);
        if (!(exact ? t === want : t.startsWith(want))) continue;
        const c = boxFor(h);
        if (c) return c;
      }
    }
    return null;
  };
  // Only a box tied to this label: its for=, one inside it, or the next box in the label's own field group
  // (.form-group, else its parent) with no other label in between. Never a neighbour's box.
  const after = (a, b) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
  const boxFor = (h) => {
    if (h.htmlFor) { const c = document.getElementById(h.htmlFor); return c && seen(c) && c.matches(CONTROL) ? c : null; }
    const inside = Array.from(h.querySelectorAll(CONTROL)).find(seen);
    if (inside) return inside;
    const group = h.closest(".form-group") || h.parentElement;
    if (!group) return null;
    const c = Array.from(group.querySelectorAll(CONTROL)).find((c) => seen(c) && after(h, c));
    if (!c) return null;
    const other = Array.from(group.querySelectorAll("b, strong, label")).some((o) => o !== h && !h.contains(o) &&
      !o.contains(c) && !o.contains(h) && norm(o.textContent) && after(h, o) && after(o, c));
    return other ? null : c;
  };
  const el = find();
  if (!el) return { kind: "" };
  if (el.type === "radio") {
    const group = el.name ? Array.from(document.getElementsByName(el.name)) : [el];
    const text = (r) => (r.labels && r.labels[0] ? r.labels[0].textContent : "") ||
      (r.nextSibling ? r.nextSibling.textContent : "") || r.value;
    const hit = pick(group.filter(seen), text);
    if (hit) hit.setAttribute("data-saathi", tag);
    return { kind: "radio", found: !!hit };
  }
  el.setAttribute("data-saathi", tag);
  if (el.tagName === "SELECT") {
    const hit = pick(Array.from(el.options).filter((o) => o.value && o.value !== "0"), (o) => o.text);
    return { kind: "select", option: hit ? hit.value : "" };
  }
  return { kind: "text", readonly: el.readOnly, max: el.maxLength > 0 ? el.maxLength : 0 };
}"""

# Where the owner has got to, read off the page. The Udyam number counts only on a page other than the form
# (the receipt after Final Submit): on the form itself one is an "already registered" notice or other text.
STEPS_JS = r"""({prefix, form}) => {
  const seen = (el) => !!el && el.getClientRects().length > 0;
  const shown = (name) => seen(document.getElementById(prefix + name));
  const otp = Array.from(document.querySelectorAll("input")).some((e) =>
    e.type !== "hidden" && /otp/i.test(e.id + " " + e.name + " " + (e.placeholder || "")) && seen(e));
  const text = document.body ? document.body.innerText : "";
  return {
    otp_sent: otp,
    otp_verified: shown("ddlTypeofOrg") || shown("txtPan"),
    pan_validated: shown("txtmobile") || shown("txtemail"),
    number: location.pathname.toLowerCase() === form ? "" : (text.match(/UDYAM-[A-Z]{2}-\d{2}-\d{7}/) || [""])[0],
  };
}"""

# The Aadhaar OTP box and its Validate button: by their official IDs, else any shown box named for an OTP and
# the button that reads exactly "Validate" (never "Validate & Generate OTP" or "PAN Validate").
OTP_JS = r"""({prefix, tag}) => {
  const seen = (el) => !!el && !el.disabled && el.getClientRects().length > 0;
  const box = [document.getElementById(prefix + "txtOtp1")].concat(Array.from(document.querySelectorAll("input"))
    .filter((e) => e.type !== "hidden" && /otp/i.test(e.id + " " + e.name + " " + (e.placeholder || "")))).find(seen);
  const button = [document.getElementById(prefix + "btnValidate")].concat(
    Array.from(document.querySelectorAll("input[type=submit], input[type=button], button"))
      .filter((e) => (e.value || e.textContent || "").trim().toLowerCase() === "validate")).find(seen);
  if (!box || !button) return false;
  box.dataset.saathi = tag + "-box";
  button.dataset.saathi = tag + "-button";
  return true;
}"""

IDLE_JS = """() => document.readyState === "complete" && !(window.Sys && Sys.WebForms && Sys.WebForms.PageRequestManager
  && Sys.WebForms.PageRequestManager.getInstance().get_isInAsyncPostBack())"""

SCROLL_JS = """(words) => {
  const want = words.toLowerCase();
  const b = Array.from(document.querySelectorAll("input[type=submit], input[type=button], button, a"))
    .find((e) => e.getClientRects().length > 0 && (e.value || e.textContent || "").trim().toLowerCase().startsWith(want));
  if (b) b.scrollIntoView({ block: "center" });
  return !!b;
}"""


def portal_target() -> str:
    return "official" if os.getenv("PORTAL_TARGET", "").strip().lower() == "official" else "practice"


def official_configured() -> bool:
    """Browser mode on the real form. Demo is off then: its made-up identity must never reach the real site."""
    return portal_mode() == "browser" and portal_target() == "official"


def official_url() -> str:
    return os.getenv("PORTAL_OFFICIAL_URL", "").strip() or OFFICIAL_URL


def typed(name: str, value: str) -> str:
    """The value as the official box accepts it: number boxes filter out spaces and commas."""
    value = value.strip()
    if name in DIGITS:
        return re.sub(r"\D", "", value)
    if name in CODES:
        return re.sub(r"[^A-Za-z0-9]", "", value).upper()
    return value


class OfficialDriver(PortalDriver):
    """The real form. Fills are keystrokes; every button and declaration is left to the owner."""

    def __init__(self, page, cdp, send: Send, context=None, send_bytes: SendBytes | None = None):
        super().__init__(page, cdp, send, context, send_bytes)
        self.url = official_url()
        self.form = urlsplit(self.url).path.lower()
        self.report: Report = lambda _name, _placed: None
        self.step = 1
        self.relayed: set[str] = set()
        self.held: dict[str, str] = {}
        # The newest value sent for each field. A held or queued older one is dropped when it comes up, so a
        # correction can never be overwritten by the value it replaced.
        self.latest: dict[str, str] = {}
        self.dialog = None
        self.tags = 0  # Each lookup tags its control afresh, so a redraw can't leave a stale match.
        self.inputs: asyncio.Queue = asyncio.Queue()
        self.typist = asyncio.create_task(self._type())
        self.watcher = asyncio.create_task(self._watch())

    @classmethod
    async def start(cls, context, base_url: str, send: Send, send_bytes: SendBytes | None):
        parts = urlsplit(official_url())
        origin = f"{parts.scheme}://{parts.netloc}/"

        async def official_only(route):
            # The form and its own scripts only: no analytics, social widgets or translation plugins.
            if route.request.url.startswith(origin):
                await route.continue_()
            else:
                await route.abort()

        await context.route("**/*", official_only)
        page = await context.new_page()
        await page.goto(official_url(), wait_until="load")
        cdp = await context.new_cdp_session(page)
        driver = cls(page, cdp, send, context, send_bytes)
        page.on("dialog", lambda dialog: asyncio.ensure_future(driver.on_dialog(dialog)))
        return driver

    async def on_dialog(self, dialog) -> None:
        """The site's own alert or "are you sure?" goes to the owner's phone; their answer comes back."""
        if dialog.type not in ("alert", "confirm") or self.dialog is not None:
            with suppress(Exception):
                await dialog.dismiss()
            return
        self.dialog = dialog
        await self.send({"type": "portal_relay", "data": {
            "type": "dialog", "kind": dialog.type, "text": " ".join(dialog.message.split())[:300],
        }})

    async def owner_input(self, message: dict) -> None:
        """Taps and keys run in order on their own task: one that opens a dialog does not return until the
        owner answers it, and the answer has to get through meanwhile."""
        kind = message.get("kind")
        if kind in ("click", "key", "text", "scroll", "otp"):
            self.inputs.put_nowait(message)
        elif kind != "dialog":
            await super().owner_input(message)
        elif (dialog := self.dialog) is not None:
            self.dialog = None
            with suppress(Exception):
                await (dialog.accept() if message.get("ok") is True else dialog.dismiss())

    async def _type(self) -> None:
        while True:
            message = await self.inputs.get()
            try:
                if message.get("kind") == "otp":
                    await self.enter_otp(message)
                else:
                    await PortalDriver.owner_input(self, message)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                LOG.info("portal_input_failed %s", type(exc).__name__)
            finally:
                self.inputs.task_done()

    async def enter_otp(self, message: dict) -> None:
        """The owner's Send in the phone's OTP sheet: their six digits go into the form's OTP box and Validate is
        pressed. If the form shows no OTP box or button, or typing fails, the phone hears so (never the digits)."""
        value = str(message.get("value", ""))
        if message.get("box") != "aadhaar" or not re.fullmatch(r"\d{6}", value):
            return
        try:
            await self.idle()
            self.tags += 1
            tag = f"otp-{self.tags}"
            if not await self.page.evaluate(OTP_JS, {"prefix": PREFIX, "tag": tag}):
                raise LookupError("no OTP box")
            box = f'[data-saathi="{tag}-box"]'
            await self.page.fill(box, "")
            await self.page.type(box, value, delay=TYPE_DELAY_MS)
            await self.page.click(f'[data-saathi="{tag}-button"]')
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            LOG.info("portal_otp_failed %s", type(exc).__name__)
            await self.send({"type": "portal_relay", "data": {"type": "otp_unplaced"}})
            return
        await self.settle()

    async def apply(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "portal_fill":
            await self.fill(str(event.get("name", "")), str(event.get("value", "")))
        elif kind == "portal_action":
            await self.action(str(event.get("action", "")), False)
        elif kind == "portal_reset":
            self.step, self.held, self.latest = 1, {}, {}
            self.relayed.clear()
            await self.page.goto(self.url, wait_until="load")

    async def idle(self) -> None:
        """Wait out a page load or postback in flight (the driver's own, or one the owner's tap started)."""
        with suppress(Exception):
            await self.page.wait_for_load_state("load", timeout=POSTBACK_TIMEOUT_MS)
        with suppress(Exception):
            await self.page.wait_for_function(IDLE_JS, timeout=POSTBACK_TIMEOUT_MS)

    async def settle(self) -> None:
        """Give a change handler its turn to start a postback, then wait for the page to come back."""
        await asyncio.sleep(0.15)
        await self.idle()

    def enqueue(self, event: dict) -> None:
        if event.get("type") == "portal_fill":
            self.latest[str(event.get("name", ""))] = str(event.get("value", ""))
        super().enqueue(event)

    async def fill(self, name: str, value: str) -> None:
        if self.latest.get(name, value) != value:
            return  # Superseded by a newer value for this field.
        if name in ON_SCREEN or name not in CONTROLS:
            self.report(name, False)
            return
        placed = await self.place(name, value)
        if placed:
            self.held.pop(name, None)
            self.report(name, True)
        elif STEP.get(name, 3) > self.step:
            self.held[name] = value  # The form shows it after a later step: try again then.
        else:
            self.held.pop(name, None)
            self.report(name, False)

    async def place(self, name: str, value: str) -> bool:
        control, label = CONTROLS[name]
        value = typed(name, value)
        await self.idle()
        self.tags += 1
        tag = f"{name}-{self.tags}"
        found = await self.page.evaluate(LOCATE_JS, {"id": PREFIX + control if control else "", "label": label,
                                                     "value": value, "tag": tag})
        target = f'[data-saathi="{tag}"]'
        kind = found.get("kind")
        if kind == "radio":
            if not found.get("found"):
                return False
            await self.page.check(target)
        elif kind == "select":
            if not found.get("option"):
                return False
            await self.page.select_option(target, value=found["option"])
        elif kind == "text":
            if not value or (found.get("max") and len(value) > found["max"]):
                return False
            if found.get("readonly"):  # A calendar box: set it the way its picker does.
                await self.page.eval_on_selector(target, "(el, v) => { el.value = v; "
                                                 "el.dispatchEvent(new Event('change', { bubbles: true })); }", value)
            else:
                await self.page.fill(target, "")
                await self.page.type(target, value, delay=TYPE_DELAY_MS)
                await self.page.press(target, "Tab")
        else:
            return False
        await self.settle()
        return True

    async def action(self, action: str, demo: bool) -> None:
        """Never a click: the owner presses it. The button is brought into view for them."""
        if words := BUTTONS.get(action):
            with suppress(Exception):
                await self.page.evaluate(SCROLL_JS, words)

    async def click(self, selector: str) -> None:
        raise PermissionError("On the official portal the owner presses every button.")

    async def post(self, message: dict) -> None:
        return None  # The official page has no message hooks.

    async def _watch(self) -> None:
        while True:
            await asyncio.sleep(WATCH_EVERY)
            try:
                steps = await self.page.evaluate(STEPS_JS, {"prefix": PREFIX, "form": self.form})
            except asyncio.CancelledError:
                raise
            except Exception:  # Mid-navigation: read it next time.
                continue
            await self.advance(steps or {})

    async def advance(self, steps: dict) -> None:
        if steps.get("otp_sent"):
            await self.once("otp_sent", {"type": "otp_sent"})
        if steps.get("otp_verified"):
            self.step = max(self.step, 2)
            await self.once("otp_verified", {"type": "otp_verified"})
        if steps.get("pan_validated"):
            self.step = 3
            await self.once("pan_validated", {"type": "pan_validated", "ok": True})
        number = steps.get("number")
        # Only after the whole form was reached and on its receipt page: never from text on the form itself.
        if number and self.step == 3:
            await self.once("submitted", {"type": "submitted", "official": True, "urn": number})
        if self.held and any(STEP.get(name, 3) <= self.step for name in self.held):
            for name, value in list(self.held.items()):
                if STEP.get(name, 3) <= self.step:
                    self.jobs.put_nowait({"type": "portal_fill", "name": name, "value": value})
                    del self.held[name]

    async def once(self, key: str, data: dict) -> None:
        if key not in self.relayed:
            self.relayed.add(key)
            await self.send({"type": "portal_relay", "data": data})

    async def close(self) -> None:
        for task in (self.watcher, self.typist):
            task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await task
        await super().close()
