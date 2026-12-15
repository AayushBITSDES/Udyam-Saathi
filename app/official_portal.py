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
import secrets
import time
from collections.abc import Awaitable, Callable
from contextlib import suppress
from urllib.parse import urlsplit

from .browser_portal import TYPE_DELAY_MS, PortalDriver, PortalJob, SendBytes, portal_mode
from .official_review import official_review
from .recovery import notice_event
from .session import Send

LOG = logging.getLogger(__name__)
OFFICIAL_URL = "https://udyamregistration.gov.in/UdyamRegistration.aspx"
PREFIX = "ctl00_ContentPlaceHolder1_"
POSTBACK_TIMEOUT_MS = 20000
WATCH_EVERY = 1.0
RECEIPT_WINDOW = 120.0  # Seconds from the owner's Submit press within which the page it leads to is the receipt.
RECEIPT_STEP = 30.0  # And each load on the way must come within this long of the step before it.
Report = Callable[[str, bool], None]
Moved = Callable[[bool], Awaitable[None]]

# Our field: (the official control ID where the page's own scripts name it, its label's words). A heading matches
# only the English words or the whole bilingual label as written here (its number and a trailing "*", ":" or "?"
# aside); a label ending in "…" may also go on with more words (the ITR question names the year). Any other text
# after the label can name another box ("Confirmation", "(दोबारा दर्ज करें)"), so it never matches.
CONTROLS = {
    "aadhaar": ("txtadharno", "Aadhaar Number / आधार संख्या"),
    "name": ("txtownername", "Name of Entrepreneur / उद्यमी का नाम"),
    "organisation_type": ("ddlTypeofOrg", "Type of Organisation / संगठन के प्रकार"),
    "pan": ("txtPan", "PAN"),
    "pan_name": ("", "Name of PAN Holder"),
    "pan_dob": ("txtdob", "DOB or DOI as per PAN"),
    "itr_filed": ("", "Have you filed the ITR…"),
    "gstin": ("rblWhetherGstn", "Do you have GSTIN"),
    "business_name": ("", "Name of Enterprise / उद्यम का नाम"),
    "mobile": ("txtmobile", "Mobile Number / मोबाइल नंबर"),
    "email": ("txtemail", "Email"),
    "social_category": ("", "Social Category / सामाजिक श्रेणी"),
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
    "activity": ("", "Major Activity of Unit"),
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
    "add_other_plant": "Add Unit",
}

# Finds the control for one field, tags it data-saathi=tag, and says how to fill it. A radio group or a list
# is matched against the value by its visible text: the official options carry codes as values and
# bilingual text ("Proprietary / एकल स्वामित्व").
# Observe the owner's Generate OTP click before the site's postback. Only opaque tags from successfully
# placed, still-matching fields cross the browser binding. Direct edits have no matching tag.
CAPTURE_OTP_JS = """document.addEventListener('click', event => {
  const button = event.target.closest('input[type=submit],input[type=button],button,a');
  if (!button || !event.isTrusted) return;
  const caption = (button.value || button.textContent || '').trim().toLowerCase();
  if (!button.id.endsWith('_btnValidateAadhaar') && !caption.startsWith('validate & generate otp')) return;
  const revision = {};
  for (const el of document.querySelectorAll('[data-otp-field]')) {
    if (el.value === el.saathiOtpValue) revision[el.dataset.otpField] = el.dataset.otpRevision;
  }
  window.udyamOtpRequest(revision);
}, true);
// Every trusted tap says whether it was the form's Submit / Final Submit, so a receipt counts only on the page
// that press led to. Any other tap (a header link to the verification page, say) takes the press back.
document.addEventListener('click', event => {
  if (!event.isTrusted) return;
  const button = event.target.closest('input[type=submit],input[type=button],button,a');
  const caption = button ? (button.value || button.textContent || '').trim().toLowerCase() : '';
  window.udyamPress(!!button && (button.id.endsWith('_btnsubmit') || caption.startsWith('submit & get final otp') ||
    caption.startsWith('final submit')));
}, true);"""

LOCATE_JS = r"""({id, label, value, tag}) => {
  const seen = (el) => !!el && !el.disabled && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden";
  const norm = (s) => String(s || "").replace(/\s+/g, " ").replace(/\s*\/\s*/g, "/").replace(/^[\s\d.)]+(?=\S)/, "")
    .replace(/[\s*:?]+$/, "").trim().toLowerCase();
  // A heading is this field's when it is the label's English words or the whole bilingual label, nothing else.
  // Only a label ending in "…" may go on in any words.
  const open = String(label || "").trim().endsWith("…");
  const base = String(label || "").replace(/…\s*$/, "");
  const want = norm(base.split(" / ")[0]);
  const forms = [want, norm(base)];
  const named = (t) => forms.includes(t) || (open && t.startsWith(want));
  const word = (s) => norm(String(s || "").split(" / ")[0]);
  const canon = (s) => String(s || "").trim().toLowerCase().replace(/[-'’]/g, "").replace(/\s+/g, " ");
  const optionText = (s) => {
    // Only strip numbering on numbered labels and translations on bilingual labels. An English
    // alternative like "No / Not applicable" is not a translation and must match in full.
    const label = s.replace(/\/\s*[\u0900-\u097f][\u0900-\u097f\s()]*$/, "").trim();
    return canon(/^\d+[.)]\s*[a-z][^/]*$/i.test(label) ? word(label) : label);
  };
  const pick = (items, text) => {
    const want = canon(value);
    if (!want) return null;
    const exact = items.filter((i) => optionText(text(i)) === want);
    if (exact.length) return exact.length === 1 ? exact[0] : null;
    // The only allowed alias is singular/plural Other, and only when unambiguous.
    const alias = want === "others" ? "other" : want === "other" ? "others" : "";
    const hits = alias ? items.filter((i) => optionText(text(i)) === alias) : [];
    return hits.length === 1 ? hits[0] : null;
  };
  // What can be a field's heading: the same list both finds this field's label and spots another field's.
  const HEADS = "b, strong, label, span, td, th, legend, p, div";
  const CONTROL = "input:not([type]), input[type=text], input[type=tel], input[type=email], input[type=number], " +
    "input[type=date], input[type=radio], select, textarea";
  const find = () => {
    const own = id ? document.getElementById(id) : null;
    if (own && own.matches(CONTROL)) return seen(own) || own.type === "radio" ? own : null;
    if (own) { const radio = Array.from(own.querySelectorAll("input[type=radio]")).find(seen); if (radio) return radio; }
    if (!label) return null;
    const heads = Array.from(document.querySelectorAll(HEADS))
      .filter((h) => h.textContent.length < 160 && seen(h));
    for (const exact of [true, false]) {
      for (const h of heads) {
        const t = norm(h.textContent);
        if (!(exact ? forms.includes(t) : named(t))) continue;
        const c = boxFor(h);
        if (c) return c;
      }
    }
    return null;
  };
  // Only a box positively tied to this label, never one inferred from text nearby: its for=, a <label> that
  // wraps it, or the one field in the label's own .form-group when that group holds no other field's label.
  // A row whose text starts with this label can hold the next field's group, and its box is not this field's.
  // Anything less and the fill fails: the owner types it.
  // A radio or checkbox option's own text ("Yes", "OBC") is not another field's label.
  const option = (o) => !!o.querySelector("input[type=radio], input[type=checkbox]") ||
    (o.htmlFor && /^(radio|checkbox)$/.test((document.getElementById(o.htmlFor) || {}).type || ""));
  const usable = (c) => seen(c) || c.type === "radio";
  const boxFor = (h) => {
    if (h.htmlFor) { const c = document.getElementById(h.htmlFor); return c && seen(c) && c.matches(CONTROL) ? c : null; }
    if (h.tagName === "LABEL") return Array.from(h.querySelectorAll(CONTROL)).find(seen) || null;
    const group = h.closest(".form-group");
    if (!group) return null;
    const controls = Array.from(group.querySelectorAll(CONTROL)).filter(usable);
    // One field: a single box, or a single radio group (its options share a name).
    if (new Set(controls.map((c) => (c.type === "radio" && c.name ? "radio:" + c.name : c))).size !== 1) return null;
    const foreign = Array.from(group.querySelectorAll(HEADS)).some((o) => {
      const t = norm(o.textContent);
      return t && seen(o) && !o.contains(h) && !(h !== group && h.contains(o)) && !option(o) && !named(t);
    });
    if (foreign) return null;
    const c = controls[0];
    return c.type === "radio" ? controls.find(seen) || c : c;
  };
  const el = find();
  if (!el) return { kind: "" };
  if (el.type === "radio") {
    const group = el.name ? Array.from(document.getElementsByName(el.name)) : [el];
    const text = (r) => r.labels.length ? r.labels[0].innerText :
      (r.nextSibling?.nodeType === Node.TEXT_NODE ? r.nextSibling.textContent : "");
    const hit = pick(group.filter((r) => r.type === "radio" && r.form === el.form && seen(r)), text);
    if (hit) hit.setAttribute("data-saathi", tag);
    return { kind: "radio", found: !!hit };
  }
  el.setAttribute("data-saathi", tag);
  if (el.tagName === "SELECT") {
    const options = Array.from(el.options);
    const hit = pick(options.filter((o) => o.value && o.value !== "0"), (o) => o.label);
    // select_option acts by value, not by text. A duplicate value could select a different row.
    const safe = hit && !hit.matches(":disabled") && !hit.closest("[hidden]") &&
      options.filter((o) => o.value === hit.value).length === 1;
    return { kind: "select", option: safe ? hit.value : "" };
  }
  return { kind: "text", readonly: el.readOnly, max: el.maxLength > 0 ? el.maxLength : 0 };
}"""

# Where the owner has got to, read off the page. A Udyam number is read on every page, the form included (there it
# is an "already registered" notice or other text): one seen anywhere before is never this submission's. Whether
# a page is the receipt is the driver's call (`receipt_load`), not the page's.
STEPS_JS = r"""({prefix, form}) => {
  const seen = (el) => !!el && el.getClientRects().length > 0;
  const shown = (name) => seen(document.getElementById(prefix + name));
  const otp = Array.from(document.querySelectorAll("input")).some((e) =>
    e.type !== "hidden" && /otp/i.test(e.id + " " + e.name + " " + (e.placeholder || "")) && seen(e));
  const text = document.body ? document.body.innerText : "";
  const notices = [...document.querySelectorAll(
    '[role="alert"], .alert-danger, .validation-summary-errors, .field-validation-error, .text-danger, span[id*="Error" i], span[id*="lblmsg" i]'
  )].filter(el => seen(el) && getComputedStyle(el).visibility === 'visible')
    .map(el => el.innerText.trim().slice(0, 600)).filter(Boolean).slice(0, 12);
  return {
    notices,
    otp_sent: otp,
    otp_verified: shown("ddlTypeofOrg") || shown("txtPan"),
    pan_validated: shown("txtmobile") || shown("txtemail"),
    number: (text.match(/UDYAM-[A-Z]{2}-\d{2}-\d{7}/) || [""])[0],
    on_form: location.pathname.toLowerCase() === form,
  };
}"""

# The Aadhaar OTP box and its Validate button, by their official IDs only: a guessed box or button could belong
# to another step. Both must be shown and enabled, or the owner types the code on the form.
OTP_BOX, OTP_BUTTON = PREFIX + "txtOtp1", PREFIX + "btnValidate"
OTP_SHOWN_JS = """({ids, tag}) => {
  const els = ids.map((id) => document.getElementById(id));
  if (!els.every((el) => !!el && !el.disabled && el.getClientRects().length > 0)) return false;
  for (const el of els) el.dataset.saathi = tag;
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


def origin(url: str) -> tuple:
    """Scheme, host and port: a page is the configured form only on exactly its origin."""
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    try:
        port = parts.port
    except ValueError:
        port = None
    return scheme, parts.hostname, port or {"http": 80, "https": 443}.get(scheme)


def typed(name: str, value: str) -> str:
    """The value as the official box accepts it: number boxes filter out spaces and commas."""
    value = value.strip()
    if name in DIGITS:
        return re.sub(r"\D", "", value)
    if name in CODES:
        return re.sub(r"[^A-Za-z0-9]", "", value).upper()
    return value


def kept(name: str, typed_value: str, raw: object) -> bool:
    """Whether the box, after the postback settled, still holds the value typed into it. Number boxes may
    regroup digits (commas, spaces) and code boxes upper-case, which typed() already canonicalizes;
    anything else must read back exactly. An empty box never counts, even for a value of all zeroes
    typed as digits that regroup to nothing."""
    if raw is None:
        return False
    raw = str(raw)
    if name in DIGITS:
        digits = re.sub(r"\D", "", raw)
        return digits != "" and digits == typed_value
    if name in CODES:
        return re.sub(r"[^A-Za-z0-9]", "", raw).upper() == typed_value and typed_value != ""
    return raw.strip() == typed_value.strip()


class OfficialDriver(PortalDriver):
    """The real form. Fills are keystrokes; every button and declaration is left to the owner."""

    def __init__(self, page, cdp, send: Send, context=None, send_bytes: SendBytes | None = None):
        super().__init__(page, cdp, send, context, send_bytes)
        self.url = official_url()
        self.form = urlsplit(self.url).path.lower()
        self.report: Report = lambda _name, _placed: None
        self.applied_revisions: dict[str, str] = {}
        self.challenge_revision: dict | None = None
        # Only PORTAL_OFFICIAL_URL's origin is ever the form. Playwright's route check sees only the first URL of
        # a redirect, so a load, Reset or postback can land elsewhere: nothing is typed and no tap reaches the page
        # there, and `moved` locks the session's input. Every change of origin, the way back included, clears the
        # phone's acknowledgement, so nothing goes in until the phone acknowledges the form afresh.
        self.acknowledged = False
        self.moved: Moved | None = None
        self.at = origin(page.url)
        self.navigations = 0  # Main-frame loads, so a read that a load interrupted can be told apart.
        # The owner's own Submit press on the form (when it began, and when the chain it started last moved), and
        # the latest load off the form since: the only pages whose Udyam number can be this submission's. The press
        # stays armed across loads (a "processing" page, then the receipt) while each comes within RECEIPT_STEP of
        # the step before (the press, an accepted "are you sure?", the previous load) and all within
        # RECEIPT_WINDOW. Another tap, any alert (a refusal, say), a declined confirm or a load off the site takes it
        # back. And the site must have answered the Submit by sending the page on (`answered`): its postback as a
        # page load from the form, through any redirects, or an async postback that redirects (ASP.NET's
        # pageRedirect). The postback coming back as the form itself is a refusal. A verification page or an old
        # receipt reached any other way never counts.
        self.submit_started: float | None = None
        self.answered: float | None = None  # When the form's own postback last sent the page on.
        self.submit_pressed: float | None = None
        self.receipt_load: int | None = None
        self.seen_numbers: set[str] = set()  # Udyam numbers any page showed that were not this submission's.
        self.step = 1
        self.relayed: set[str] = set()
        self.generation = 0  # Bumped by each reset: the server takes results only from the page it expects.
        self.job_stop: asyncio.Event | None = None
        self.job_on_skip = None
        self.held: dict[str, dict] = {}  # A held field's portal_fill job, its identity revision included.
        # The newest value sent for each field. A held or queued older one is dropped when it comes up, so a
        # correction can never be overwritten by the value it replaced.
        self.latest: dict[str, str] = {}
        self.dialog = None
        self.last_issue: dict | None = None
        # Each lookup tags its control afresh, so a redraw can't leave a stale match; the count starts at random,
        # so a page on another host can't carry a matching tag.
        self.tags = secrets.randbelow(1 << 30)
        self.inputs: asyncio.Queue = asyncio.Queue()
        self.typist = asyncio.create_task(self._type())
        self.watcher = asyncio.create_task(self._watch())

    @classmethod
    async def start(cls, context, base_url: str, send: Send, send_bytes: SendBytes | None):
        allowed = origin(official_url())

        async def official_only(route):
            # The form and its own scripts only: no analytics, social widgets or translation plugins.
            if origin(route.request.url) == allowed:
                await route.continue_()
            else:
                await route.abort()

        await context.route("**/*", official_only)
        page = await context.new_page()
        await page.add_init_script(CAPTURE_OTP_JS)
        await page.goto(official_url(), wait_until="load")
        cdp = await context.new_cdp_session(page)
        driver = cls(page, cdp, send, context, send_bytes)
        await page.expose_binding("udyamOtpRequest", driver.capture_challenge)
        await page.expose_binding("udyamPress", driver.capture_press)
        page.on("dialog", lambda dialog: asyncio.ensure_future(driver.on_dialog(dialog)))
        page.on("framenavigated", driver.on_navigated)
        page.on("request", driver.on_request)
        page.on("response", lambda response: asyncio.ensure_future(driver.on_response(response)))
        return driver

    def on_origin(self) -> bool:
        return origin(self.page.url) == origin(official_url())

    def on_acknowledged_host(self) -> bool:
        return self.acknowledged and self.on_origin()

    def on_navigated(self, frame) -> None:
        if frame is not self.page.main_frame:
            return
        self.navigations += 1
        # A load off the form while the owner's Submit press is armed may be the receipt; any other load is not.
        self.receipt_load = None
        if self.submit_armed():
            now = time.monotonic()
            if now - self.submit_pressed > RECEIPT_STEP or origin(frame.url) != origin(official_url()):
                self.submit_pressed = None
            elif urlsplit(frame.url).path.lower() == self.form:
                if self.answered_submit():
                    self.submit_pressed = None  # The postback came back as the form: the site refused it.
                else:
                    self.submit_pressed = now
            else:
                self.submit_pressed = now  # The chain moved on: the next load has its own RECEIPT_STEP.
                self.receipt_load = self.navigations
        if (at := origin(frame.url)) == self.at:
            return
        self.at, self.acknowledged = at, False
        if self.moved is not None:
            asyncio.ensure_future(self.moved(at == origin(official_url())))

    def from_form(self, url: str) -> bool:
        return origin(url) == origin(official_url()) and urlsplit(url).path.lower() == self.form

    def on_request(self, request) -> None:
        """A page load that began as a POST from the form, through any redirects: the site answering a postback."""
        with suppress(Exception):
            if request.frame != self.page.main_frame or not request.is_navigation_request():
                return
            first = request
            while first.redirected_from is not None:
                first = first.redirected_from
            if first.method == "POST" and self.from_form(first.url):
                self.answered = time.monotonic()

    async def on_response(self, response) -> None:
        """An async postback from the form that sends the page elsewhere (ASP.NET's pageRedirect). Only while a
        Submit is armed; the reply is searched for that marker and nothing else is read or kept."""
        if not self.submit_armed():
            return
        with suppress(Exception):
            request = response.request
            if request.resource_type in ("xhr", "fetch") and request.method == "POST" and self.from_form(request.url) \
                    and "|pageRedirect|" in await response.text():
                self.answered = time.monotonic()

    def answered_submit(self) -> bool:
        """The site answered the owner's armed Submit by sending the page on (a second of slack for event order)."""
        return self.answered is not None and self.submit_started is not None and \
            self.answered >= self.submit_started - 1.0

    def submit_armed(self) -> bool:
        """The owner's Submit press still stands, within RECEIPT_WINDOW of when they made it."""
        if self.submit_pressed is None or self.submit_started is None:
            return False
        if time.monotonic() - self.submit_started > RECEIPT_WINDOW:
            self.submit_pressed = None
            return False
        return True

    async def on_dialog(self, dialog) -> None:
        """The site's own alert or "are you sure?" goes to the owner's phone; their answer comes back."""
        if dialog.type != "confirm":
            self.submit_pressed = None  # An alert after Submit is a refusal or a message, not the receipt.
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
            if kind != "scroll":
                self._review_generation += 1
            self.inputs.put_nowait(message)
        elif kind in ("show_submit", "otp_resend"):  # Practice-form-only messages; the official site gets nothing.
            return
        elif kind != "dialog":
            await super().owner_input(message)
        elif (dialog := self.dialog) is not None:
            self.dialog = None
            if message.get("ok") is not True:
                self.submit_pressed = None  # "Are you sure?" declined: whatever loads next is no receipt.
            elif self.submit_armed():
                self.submit_pressed = time.monotonic()  # Accepted: the site's response starts from now.
            issue = notice_event(dialog.message, self.step) if dialog.type == 'alert' else None
            loads, generation = self.navigations, self.page_generation()
            with suppress(Exception):
                await (dialog.accept() if message.get("ok") is True else dialog.dismiss())
                if issue and self.on_acknowledged_host() and self.navigations == loads:
                    await self.report_issue(issue, generation)

    def capture_press(self, source: dict, submit) -> None:
        """A trusted tap on the page: Submit on the form arms the receipt check, any other tap disarms it."""
        frame = source["frame"]
        on_form = (frame == self.page.main_frame and self.on_acknowledged_host()
                   and urlsplit(frame.url).path.lower() == self.form)
        self.submit_pressed = self.submit_started = time.monotonic() if submit is True and on_form else None

    def capture_challenge(self, source: dict, revision: dict) -> None:
        if source["frame"] != self.page.main_frame or not isinstance(revision, dict):
            return
        revision = {name: token for name, token in self.applied_revisions.items() if revision.get(name) == token}
        # A press is seen before the site acts on it, and nothing on the page proves the site dropped it: even a
        # press it refused could still send later. So once two presses differ, the site's success cannot say
        # which details its OTP was for. That stays ambiguous until Reset, and the conversation asks the owner
        # to start a New conversation instead of accepting it.
        if self.challenge_revision is None:
            self.challenge_revision = revision
        elif self.challenge_revision != revision:
            self.challenge_revision = {}

    async def _type(self) -> None:
        while True:
            message = await self.inputs.get()
            try:
                if message.get("kind") == "otp":
                    await self.enter_otp(message)  # Checks the form's origin itself, and tells the phone if not.
                elif self.on_acknowledged_host():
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
            if not self.on_acknowledged_host() or not await self.page.evaluate(
                    OTP_SHOWN_JS, {"ids": [OTP_BOX, OTP_BUTTON], "tag": tag}):
                raise LookupError("no OTP box")
            box, button = (f'#{OTP_BOX}[data-saathi="{tag}"]', f'#{OTP_BUTTON}[data-saathi="{tag}"]')
            await self.page.fill(box, "")
            for key in value:  # As with fills: each key goes to the tagged box, which a page elsewhere lacks.
                if not self.on_acknowledged_host():
                    raise LookupError("left the form")
                await self.page.type(box, key)
                await asyncio.sleep(TYPE_DELAY_MS / 1000)
            if not self.on_acknowledged_host():
                raise LookupError("left the form")
            await self.page.click(button)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            LOG.info("portal_otp_failed %s", type(exc).__name__)
            await self.send({"type": "portal_relay", "data": {"type": "otp_unplaced"}})
            return
        await self.settle()

    async def apply(self, event: dict) -> None:
        kind = event.get("type")
        # The driver runs one job at a time. A hold must keep that job's cancellation flag and skip hook.
        self.job_stop = event.interrupted if isinstance(event, PortalJob) else None
        self.job_on_skip = event.on_skip if isinstance(event, PortalJob) else None
        if kind == "portal_fill":
            await self.fill(str(event.get("name", "")), str(event.get("value", "")), event.get("revision"),
                            event.get("fill"))
        elif kind == "portal_action":
            if event.get("action") == "review_form":
                await self.review_form(event.get("request"))
            else:
                await self.action(str(event.get("action", "")), False)
        elif kind == "portal_reset":
            for job in self.held.values():
                self._fill_done(job.get("fill"), False)
            self.step, self.held, self.latest = 1, {}, {}
            self.challenge_revision = None
            self.submit_pressed = self.submit_started = self.receipt_load = self.answered = None
            self.seen_numbers.clear()
            self.applied_revisions.clear()
            self.relayed.clear()
            generation = event.get("generation")
            self.generation = generation if isinstance(generation, int) else self.generation + 1
            self.last_issue = None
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
        if isinstance(event, PortalJob) and event.interrupted.is_set():
            event.queued = True
            event.skip()
            return
        if event.get("type") == "portal_fill":
            self.latest[str(event.get("name", ""))] = str(event.get("value", ""))
        super().enqueue(event)

    async def fill(self, name: str, value: str, revision: str | None = None, fill_id: object = None) -> None:
        if name == "aadhaar" and self.step >= 2:
            self._fill_done(fill_id, False)
            return
        if self.latest.get(name, value) != value:
            return  # Superseded by a newer value for this field: that attempt's answer settles it.
        if name in ON_SCREEN or name not in CONTROLS:
            self.report(name, False)
            self._fill_done(fill_id, False)
            return
        try:
            placed = await self.place(name, value)
        except Exception:
            if self.on_acknowledged_host():
                raise
            placed = False
        if not self.on_acknowledged_host():
            self.hold(name, value, revision, fill_id)  # Typed once the phone acknowledges the form again.
            return
        if placed and revision and name in ("aadhaar", "name"):
            placed = await self.page.eval_on_selector(
                f'[data-saathi="{name}-{self.tags}"]',
                """(el, [name, value, revision]) => {
                  if (el.value !== value) return false;
                  el.dataset.otpField = name;
                  el.dataset.otpRevision = revision;
                  el.saathiOtpValue = value;
                  el.addEventListener('input', () => { delete el.dataset.otpField; }, { once: true });
                  return true;
                }""", [name, typed(name, value), revision],
            )
            if placed:
                self.applied_revisions[name] = revision
        if placed:
            self.held.pop(name, None)
            self.report(name, True)
            self._fill_done(fill_id, True)
        elif STEP.get(name, 3) > self.step:
            self.hold(name, value, revision, fill_id)  # The form shows it after a later step: try again then.
        else:
            self.held.pop(name, None)
            self.report(name, False)
            self._fill_done(fill_id, False)

    def hold(self, name: str, value: str, revision: str | None, fill_id: object = None) -> None:
        job = {"type": "portal_fill", "name": name, "value": value}
        if self.job_stop is not None:
            job = PortalJob(job, self.job_stop, self.job_on_skip)
        if revision:
            job["revision"] = revision
        if isinstance(fill_id, str):
            job["fill"] = fill_id
        self.held[name] = job

    async def place(self, name: str, value: str) -> bool:
        control, label = CONTROLS[name]
        value = typed(name, value)
        await self.idle()
        if not self.on_acknowledged_host():
            return False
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
            if found.get("readonly") and name == "aadhaar":
                return False
            if found.get("readonly"):  # A calendar box: set it the way its picker does.
                await self.page.eval_on_selector(target, "(el, v) => { el.value = v; "
                                                 "el.dispatchEvent(new Event('change', { bubbles: true })); }", value)
            else:
                await self.page.fill(target, "")
                for key in value:  # Each key goes to the tagged box, which a page on another host lacks.
                    if not self.on_acknowledged_host():
                        return False
                    await self.page.type(target, key)
                    await asyncio.sleep(TYPE_DELAY_MS / 1000)
                await self.page.press(target, "Tab")
        else:
            return False
        await self.settle()
        # Positive readback before this counts as placed: a postback may have redrawn the form without the
        # value, so re-locate the same control on the settled page and make it prove it still holds it.
        if not self.on_acknowledged_host():
            return False  # fill() holds the attempt for when the acknowledged form is back.
        self.tags += 1
        tag = f"{name}-{self.tags}"
        again = await self.page.evaluate(LOCATE_JS, {"id": PREFIX + control if control else "", "label": label,
                                                     "value": value, "tag": tag})
        if again.get("kind") != kind or not self.on_acknowledged_host():
            return False
        target = f'[data-saathi="{tag}"]'
        if kind == "radio":
            return again.get("found") is True and await self.page.is_checked(target) is True
        if kind == "select":
            return again.get("option") == found["option"] and await self.page.input_value(target) == found["option"]
        return kept(name, value, await self.page.input_value(target))

    async def review_form(self, request: str | None = None) -> None:
        result = await official_review(self, typed)
        await self.send({"type": "review_images", "request": request, **result})

    async def action(self, action: str, demo: bool) -> None:
        """Never a click: the owner presses it. The button is brought into view for them."""
        if action == "review_form":
            await self.review_form()
        elif words := BUTTONS.get(action):
            with suppress(Exception):
                await self.page.evaluate(SCROLL_JS, words)

    async def click(self, selector: str) -> None:
        raise PermissionError("On the official portal the owner presses every button.")

    async def post(self, message: dict) -> None:
        return None  # The official page has no message hooks.

    async def _watch(self) -> None:
        while True:
            await asyncio.sleep(WATCH_EVERY)
            loads, generation = self.navigations, self.page_generation()
            if not self.on_acknowledged_host():
                continue
            try:
                steps = await self.page.evaluate(STEPS_JS, {"prefix": PREFIX, "form": self.form})
            except asyncio.CancelledError:
                raise
            except Exception:  # Mid-navigation: read it next time.
                continue
            # Only what the acknowledged form itself showed counts: never a page on another host, and never a
            # read a load cut across.
            if self.navigations == loads and self.on_acknowledged_host():
                await self.advance(steps or {}, generation)

    def page_generation(self) -> int:
        return getattr(self, "generation", 0)

    async def report_issue(self, issue: dict | None, generation: int | None = None) -> None:
        # An inline error may stay visible through many polls. Speak once per appearance.
        generation = self.page_generation() if generation is None else generation
        if issue == self.last_issue or generation != self.page_generation():
            return
        self.last_issue = issue
        if issue:
            await self.send({"type": "portal_relay", "data": issue, "page": (self, generation)})

    async def advance(self, steps: dict, generation: int | None = None) -> None:
        """What one read of the page showed. A Reset during any await below makes the rest of it stale: the
        read was of the page that Reset replaced."""
        generation = self.page_generation() if generation is None else generation
        stale = lambda: generation != self.page_generation()  # noqa: E731
        if not self.on_acknowledged_host() or stale():
            return
        if steps.get("otp_sent"):
            await self.once("otp_sent", {"type": "otp_sent"}, generation)
        if steps.get("otp_verified") and not stale():
            self.step = max(self.step, 2)
            await self.once("otp_verified", {"type": "otp_verified", "revision": self.challenge_revision}, generation)
        if steps.get("pan_validated") and not stale():
            self.step = 3
            await self.once("pan_validated", {"type": "pan_validated", "ok": True}, generation)
        if stale():
            return
        number = steps.get("number")
        # Only after the whole form was reached, only on a page the owner's own Submit led to, and only a number
        # no page showed before: never text on the form itself, a verification page or an old receipt.
        if number and not steps.get("on_form") and self.step == 3 and self.receipt_load is not None \
                and self.receipt_load == self.navigations and number not in self.seen_numbers \
                and self.submit_armed() and self.answered_submit():
            # Still only likely this submission's: the chat shows it as a number to check on the site, not as
            # done, and the press stays armed so a later page in the same chain with another number gets through.
            await self.once(f"submitted:{number}", {"type": "submitted", "official": True, "urn": number}, generation)
        if stale():
            return
        if number:
            self.seen_numbers.add(number)
        else:
            issues = (notice_event(text, self.step) for text in steps.get("notices", []))
            await self.report_issue(next(filter(None, issues), None), generation)
        if stale():
            return
        for name in list(self.held):
            if STEP.get(name, 3) <= self.step:
                self.jobs.put_nowait(self.held.pop(name))

    async def once(self, key: str, data: dict, generation: int | None = None) -> None:
        """Relay a result once, tagged with the page it was read off (by default, the page there now)."""
        generation = self.page_generation() if generation is None else generation
        if key not in self.relayed and generation == self.page_generation():
            self.relayed.add(key)
            await self.send({"type": "portal_relay", "data": data, "page": (self, generation)})

    def side_tasks(self) -> tuple[asyncio.Task, ...]:
        return self.watcher, self.typist
