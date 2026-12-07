"""Property tests for Demo audio cache (P3), Demo interruptions (P5), locked Aadhaar/OTP (P6), PAN (P7), and problems() (P8)."""

import asyncio
import os
from types import SimpleNamespace

import pytest
from hypothesis import HealthCheck, example, given, settings, strategies as st

from app import demo, demo_script
from app.browser_portal import PortalDriver
from app.demo import NOT_READY, DemoControl, run_demo
from app.fields import confirm_card
from app.session import AadhaarLocked, Fact, Session
from app.turns import demo_message


async def _instant(_seconds):
    return None


def _run_collector():
    events = []

    async def send(event):
        events.append(event)

    return events, send


# ------------------------------------------------------------------------------------------------------------
# P3. Only valid prewarmed fictional lines are cached in memory; the cache stays bounded and deduplicated.


@settings(max_examples=70, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@example([
    ("shared", "line-a", "hi", "fail"),
    ("shared", "line-a", "hi", "empty"),
    ("shared", "line-a", "hi", "ok"),
    ("shared", "line-a", "hi", "ok"),
    ("custom", "user Ravi", "hi", "ok"),
    ("custom", "user Ravi", "hi", "ok"),
], 2)
@given(
    ops=st.lists(
        st.tuples(
            st.sampled_from(["shared", "custom"]),
            st.sampled_from(["line-a", "line-b", "line-c", "user Ravi"]),
            st.sampled_from(["hi", "en"]),
            st.sampled_from(["ok", "empty", "fail"]),
        ),
        min_size=1,
        max_size=12,
    ),
    parallel=st.integers(1, 3),
)
def test_demo_audio_cache_only_shares_valid_prewarmed_lines(monkeypatch, ops, parallel):
    audio_cache, pending = {}, {}
    shared_lines = set()
    monkeypatch.setattr(demo_script, "_AUDIO", audio_cache)
    monkeypatch.setattr(demo_script, "_PENDING", pending)
    monkeypatch.setattr(demo_script, "SHARED_LINES", shared_lines)

    for scope, text, lang, _ in ops:
        if scope == "shared":
            shared_lines.add((text, lang))
        else:
            shared_lines.discard((text, lang))

    calls = []
    outcome_by_pair = {}

    class ScriptSpeech:
        async def tts(self, text, lang):
            calls.append((text, lang))
            await asyncio.sleep(0)
            outcome = outcome_by_pair[(text, lang)]
            if outcome == "fail":
                raise RuntimeError("tts down")
            if outcome == "empty":
                return b""
            return f"mp3:{text}:{lang}:{len(calls)}".encode()

    async def go():
        speech = ScriptSpeech()
        cached_values = {}

        for _, text, lang, outcome in ops:
            is_shared = (text, lang) in shared_lines
            outcome_by_pair[(text, lang)] = outcome
            before_calls = len(calls)

            results = await asyncio.gather(*(demo_script.line_audio(speech, text, lang) for _ in range(parallel)))
            after_calls = len(calls)

            if not is_shared:
                assert after_calls - before_calls == parallel
                assert all((text, lang) != k[:2] for k in audio_cache)
                if outcome == "ok":
                    assert all(r and r.startswith(f"mp3:{text}:{lang}:".encode()) for r in results)
                else:
                    assert results == [None] * parallel
                continue

            if (text, lang) in cached_values:
                assert after_calls == before_calls
                assert results == [cached_values[(text, lang)]] * parallel
            elif outcome == "ok":
                assert 1 <= after_calls - before_calls <= parallel
                assert len(set(results)) == 1 and results[0] is not None
                cached_values[(text, lang)] = results[0]
            else:
                assert results == [None] * parallel
                assert all((text, lang) != k[:2] for k in audio_cache)

            assert len(audio_cache) == len(cached_values) <= 300

    asyncio.run(go())


def test_demo_audio_cache_never_exceeds_300_entries(monkeypatch):
    audio_cache, pending = {}, {}
    shared_lines = {(f"shared-{i}", "hi") for i in range(325)}
    monkeypatch.setattr(demo_script, "_AUDIO", audio_cache)
    monkeypatch.setattr(demo_script, "_PENDING", pending)
    monkeypatch.setattr(demo_script, "SHARED_LINES", shared_lines)

    class FastSpeech:
        async def tts(self, text, _lang):
            return text.encode()

    async def go():
        speech = FastSpeech()
        for i in range(325):
            assert await demo_script.line_audio(speech, f"shared-{i}", "hi") == f"shared-{i}".encode()
            assert len(audio_cache) <= 300
        assert len(audio_cache) == 300

    asyncio.run(go())


# ------------------------------------------------------------------------------------------------------------
# P7. Demo PAN validation answers credit only the FIFO request's revision; stale approvals fail check_pan.


@settings(max_examples=70, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@example([
    ("fill", "pan_name", "SUNITA DEVI"),
    ("validate",),
    ("fill", "pan_dob", "13/08/1986"),
    ("result", True),
])
@example([
    ("fill", "pan_dob", "12/08/1986"),
    ("validate",),
    ("result", True),
    ("fill", "mobile", "9876543210"),
])
@given(
    ops=st.lists(
        st.one_of(
            st.tuples(
                st.just("fill"),
                st.sampled_from(["organisation_type", "pan", "pan_name", "pan_dob", "mobile", "gender"]),
                st.sampled_from(["A", "B", "12/08/1986", "13/08/1986"]),
            ),
            st.tuples(st.just("validate")),
            st.tuples(st.just("result"), st.booleans()),
        ),
        min_size=1,
        max_size=12,
    )
)
def test_demo_pan_approval_tracks_fifo_requests_and_current_revision(monkeypatch, ops):
    monkeypatch.setattr(demo_script, "PAN_WAIT", 0.01)

    async def go():
        session = Session(demo=True)
        session.vault["pan"] = "ABCDE1234F"
        session.mark_filled("pan")
        for req_name, req_val in (
            ("organisation_type", "Proprietary"),
            ("pan_name", "SUNITA DEVI"),
            ("pan_dob", "12/08/1986"),
        ):
            session.facts[req_name] = Fact(req_val, "confirmed")
            session.mark_filled(req_name, req_val)
        events, send = _run_collector()
        ctl = DemoControl(session, send, sleep=_instant)
        session.demo_ctl = ctl

        in_flight = []
        approved_rev = None
        curr_rev = 4
        validated_once = False
        asked_rev = None

        for op in ops:
            if op[0] == "fill":
                _, field, value = op
                if field == "pan":
                    session.vault["pan"] = "ABCDE1234F" if value == "A" else "XYZAB5678C"
                    session.mark_filled("pan")
                else:
                    session.facts[field] = Fact(value, "confirmed")
                    session.mark_filled(field, value)
                if field in {"organisation_type", "pan", "pan_name", "pan_dob"}:
                    curr_rev += 1
            elif op[0] == "validate":
                await ctl.portal("validate_pan")
                ctl.actions.add("validate_pan")
                validated_once = True
                asked_rev = curr_rev
                in_flight.append(curr_rev)
            elif op[0] == "result":
                ok = op[1]
                ctl.pan_result(ok)
                if ok and in_flight:
                    approved_rev = in_flight.pop(0)
                elif not ok:
                    if in_flight:
                        in_flight.pop(0)
                    approved_rev = None

            assert ctl.pan_revision() == curr_rev
            assert ctl.pan_approved == approved_rev
            pan_problems = [p for p in ctl.problems() if "PAN" in p]
            if validated_once and approved_rev != curr_rev:
                assert len(pan_problems) == 1
            else:
                assert pan_problems == []

        asks_before = sum(1 for e in events if e.get("action") == "validate_pan")
        await ctl.check_pan()
        asks_after = sum(1 for e in events if e.get("action") == "validate_pan")
        if validated_once and approved_rev != curr_rev and asked_rev != curr_rev:
            assert asks_after == asks_before + 1
        else:
            assert asks_after == asks_before

    asyncio.run(go())


# ------------------------------------------------------------------------------------------------------------
# P8. Demo finish() and follow-up note() announce ready if and only if problems() finds no blockers.


@settings(max_examples=70, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@example("en", False, None, False, True, False)
@example("hi", True, None, False, True, False)
@example("en", False, None, True, True, False)
@example("en", False, None, False, False, False)
@given(
    lang=st.sampled_from(["hi", "en"]),
    has_pending=st.booleans(),
    skipped_step=st.sampled_from([None, "generate_otp", "validate_pan", "add_plant"]),
    otp_cleared=st.booleans(),
    pan_ok=st.sampled_from([True, False, None]),  # None = pending answer
    unfilled_confirmed=st.booleans(),
)
def test_demo_problems_finish_and_note_agree_on_every_blocker(
    monkeypatch, lang, has_pending, skipped_step, otp_cleared, pan_ok, unfilled_confirmed,
):
    monkeypatch.setattr(demo_script, "PAN_WAIT", 0.0)
    monkeypatch.setattr(demo_script, "OTP_WAIT", 0.0)

    async def go():
        session = Session(demo=True)
        events, send = _run_collector()
        ctl = DemoControl(session, send, sleep=_instant)
        ctl.lang = lang
        session.demo_ctl = ctl

        session.facts["name"] = Fact("Sunita Devi", "pending" if has_pending else "confirmed")
        session.facts["pan_name"] = Fact("SUNITA DEVI", "confirmed")
        session.filled.add("pan_name")
        if not has_pending:
            session.filled.add("name")
        if unfilled_confirmed:
            session.facts["mobile"] = Fact("9876543210", "confirmed")

        ctl.actions.update(["generate_otp", "validate_pan", "add_plant"])
        ctl.pan_asked = ctl.pan_revision()
        if pan_ok is True:
            ctl.pan_approved = ctl.pan_revision()
        elif pan_ok is False:
            ctl.pan_rejected = True

        if skipped_step:
            ctl.skipped.add(skipped_step)
        if otp_cleared:
            session.otp_cleared = True

        expect_blocked = any([
            has_pending,
            skipped_step is not None,
            otp_cleared,
            skipped_step != "validate_pan" and pan_ok is not True,
            unfilled_confirmed,
        ])

        await ctl.finish()
        ctl.done = True
        problems = ctl.problems()
        assert bool(problems) is expect_blocked

        said = [e["text"] for e in events if e.get("type") == "assistant"]
        shown_portal = {"type": "show_tab", "tab": "portal"} in events
        note = ctl.note()
        if expect_blocked:
            assert said[-1] == NOT_READY[lang]
            assert not shown_portal
            assert "NOT ready" in note
        else:
            assert said[-1].startswith("The form is ready")
            assert shown_portal
            assert "ready for her to submit" in note

    asyncio.run(go())


# ------------------------------------------------------------------------------------------------------------
# P5 (Demo half). Interruptions never let scripted lines overwrite viewer/AI edits or stale-fill them.


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@example("workers_female", "confirmed", True, True, 2)
@example("activity", "pending", False, False, 0)
@example("activity", "pending", True, True, 1)
@example(None, "confirmed", True, True, 1)
@given(
    edit_field=st.sampled_from([None, "workers_female", "activity"]),
    field_status=st.sampled_from(["pending", "confirmed"]),
    dismiss_pending=st.booleans(),
    edit_aadhaar_after_otp=st.booleans(),
    otp_answers=st.sampled_from([0, 1, 2]),
)
def test_demo_interruption_edits_are_preserved_and_need_fresh_confirm_or_otp(
    monkeypatch, edit_field, field_status, dismiss_pending, edit_aadhaar_after_otp, otp_answers,
):
    monkeypatch.setattr(demo_script, "PAN_WAIT", 0.05)
    monkeypatch.setattr(demo_script, "OTP_WAIT", 0.05)
    monkeypatch.setattr(demo, "AUTO_RESUME", 0.02)
    monkeypatch.setattr(demo, "POLL", 0.01)

    viewer_vals = {"workers_female": ("7", "2"), "activity": ("Trading", "Services")}

    async def go():
        session, events = Session(), []
        no_ai = SimpleNamespace(client=None)
        injected_field = False
        corrected_aadhaar = False
        otp_left = otp_answers

        async def send(event):
            nonlocal otp_left
            events.append(event)
            if event == {"type": "demo_state", "state": "waiting"} and session.readback_card is not None:
                if dismiss_pending:
                    asyncio.ensure_future(session.demo_ctl.resume())
                else:
                    asyncio.ensure_future(confirm_card(session, send, card_id=session.readback_card.id, fill=True))
            elif event.get("action") == "generate_otp" and otp_left > 0:
                otp_left -= 1
                rev = session.otp_revisions.copy()
                asyncio.ensure_future(demo_message(
                    session, send, no_ai, None, {"type": "portal_event", "event": "otp_verified", "revision": rev},
                ))
            elif event.get("action") == "validate_pan":
                asyncio.ensure_future(demo_message(
                    session, send, no_ai, None, {"type": "portal_event", "event": "pan_validated", "ok": True},
                ))

        async def sleep(_seconds):
            nonlocal injected_field, corrected_aadhaar
            await asyncio.sleep(0)
            said = [e["text"] for e in events if e.get("type") == "assistant"]
            if edit_field and not injected_field and said and "ITR" in said[-1]:
                injected_field = True
                viewer_val, _ = viewer_vals[edit_field]
                if field_status == "confirmed":
                    session.facts[edit_field] = Fact(viewer_val, "confirmed")
                    await send({"type": "portal_fill", "name": edit_field, "value": viewer_val})
                    session.mark_filled(edit_field, viewer_val)
                else:
                    session.facts[edit_field] = Fact(viewer_val, "pending")
            if edit_aadhaar_after_otp and not corrected_aadhaar and "gender" in session.facts and (
                otp_answers == 0 or session.otp_verified
            ):
                corrected_aadhaar = True
                await demo_message(
                    session, send, no_ai, None, {"type": "secure_value", "kind": "aadhaar", "value": "234567890199"},
                )

        await run_demo(session, send, sleep=sleep)
        fills = [(e["name"], e["value"]) for e in events if e.get("type") == "portal_fill"]
        said = [e["text"] for e in events if e.get("type") == "assistant"]
        otps = [e for e in events if e.get("action") == "generate_otp"]

        if edit_field:
            viewer_val, canned_val = viewer_vals[edit_field]
            if field_status == "confirmed":
                assert session.facts[edit_field] == Fact(viewer_val, "confirmed")
                assert (edit_field, canned_val) not in fills
            elif dismiss_pending:
                assert session.facts[edit_field] == Fact(viewer_val, "pending")
                assert (edit_field, canned_val) not in fills and (edit_field, viewer_val) not in fills
                assert said[-1] == NOT_READY["en"]
            else:
                assert session.facts[edit_field] == Fact(viewer_val, "confirmed")
                assert (edit_field, viewer_val) in fills and (edit_field, canned_val) not in fills

        if edit_aadhaar_after_otp:
            assert session.vault["aadhaar"] == "234567890199"
            assert len(otps) == 2
            if otp_answers >= 2 and not (edit_field and field_status == "pending" and dismiss_pending):
                assert session.otp_verified and said[-1].startswith("The form is ready")
            elif otp_answers < 2:
                assert not session.otp_verified and said[-1] == NOT_READY["en"]

    asyncio.run(go())


# ------------------------------------------------------------------------------------------------------------
# P6 (Demo / locked-field half). Aadhaar lock and OTP revision invariants on server and real Chromium.


@settings(max_examples=80, deadline=None)
@example(False, [
    ("store", "234567890124", True),
    ("fill_aadhaar", "234567890124"),
    ("fill_name", "Sunita Devi"),
    ("verify", "current"),
    ("store", "234567890125", True),
])
@example(True, [
    ("store", "234567890124", True),
    ("fill_aadhaar", "234567890124"),
    ("fill_name", "Sunita Devi"),
    ("verify", "current"),
    ("store", "234567890125", True),
    ("verify", "stale"),
])
@given(
    demo_mode=st.booleans(),
    steps=st.lists(
        st.one_of(
            st.tuples(st.just("store"), st.sampled_from(["234567890124", "234567890125"]), st.booleans()),
            st.tuples(st.just("fill_aadhaar"), st.sampled_from(["234567890124", "234567890125"])),
            st.tuples(st.just("fill_name"), st.sampled_from(["Sunita Devi", " Sunita Devi ", "Sunita Patil"])),
            st.tuples(st.just("fill_other"), st.sampled_from(["13/08/1986", "14/08/1986"])),
            st.tuples(st.just("request_otp")),
            st.tuples(st.just("verify"), st.sampled_from(["current", "stale", "empty", "none"])),
        ),
        min_size=1,
        max_size=14,
    ),
)
def test_session_aadhaar_lock_and_otp_revision_invariants(demo_mode, steps):
    session = Session(demo=demo_mode)
    stale_rev = None

    for step in steps:
        kind = step[0]
        if kind == "store":
            _, num, confirmed = step
            prev_num = session.vault.get("aadhaar")
            was_verified = session.otp_verified
            if was_verified and not demo_mode and prev_num != num:
                with pytest.raises(AadhaarLocked):
                    session.store_vault("aadhaar", num, confirmed=confirmed)
                assert session.vault.get("aadhaar") == prev_num and session.otp_verified
            else:
                if session.otp_revisions:
                    stale_rev = session.otp_revisions.copy()
                session.store_vault("aadhaar", num, confirmed=confirmed)
                assert session.vault["aadhaar"] == num
                if prev_num != num and (was_verified or session.otp_requested):
                    assert not session.otp_verified and session.otp_cleared
        elif kind == "fill_aadhaar":
            val = step[1]
            if "aadhaar" in session.otp_details and session.otp_details["aadhaar"] != val and (
                session.otp_verified or session.otp_requested
            ):
                was_active = True
            else:
                was_active = False
            cleared = session.mark_filled("aadhaar", val)
            assert cleared is was_active
            if was_active:
                assert not session.otp_verified and session.otp_cleared
        elif kind == "fill_name":
            raw = step[1]
            session.portal_fill("name", raw)
            trimmed = raw.strip()
            was_active = "name" in session.otp_details and session.otp_details["name"] != trimmed and (
                session.otp_verified or session.otp_requested
            )
            cleared = session.mark_filled("name", raw)
            assert cleared is was_active
            if was_active:
                assert not session.otp_verified and session.otp_cleared
        elif kind == "fill_other":
            was_verified = session.otp_verified
            assert session.mark_filled("pan_dob", step[1]) is False
            assert session.otp_verified == was_verified
        elif kind == "request_otp":
            if not session.otp_verified:
                session.otp_requested = True
        elif kind == "verify":
            which = step[1]
            proof = {
                "current": session.otp_revisions.copy(),
                "stale": stale_rev if stale_rev and stale_rev != session.otp_revisions else {"aadhaar": "old"},
                "empty": {},
                "none": None,
            }[which]
            should_verify = (
                which == "current"
                and "aadhaar" in session.vault
                and "aadhaar" not in session.vault_pending
                and "aadhaar" in session.otp_revisions
            )
            ok = session.verify_otp(proof)
            assert ok is should_verify
            if should_verify:
                assert session.otp_verified and not session.otp_cleared


@settings(max_examples=4, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@example("edit_aadhaar_while_pending", "234567890125", "Sunita Devi Patil")
@example("edit_name_while_pending", "234567890125", "Sunita Devi Patil")
@given(
    mode=st.sampled_from(["edit_aadhaar_while_pending", "edit_name_while_pending"]),
    next_aadhaar=st.sampled_from(["234567890125", "234567890127"]),
    next_name=st.sampled_from(["Sunita Devi Patil", "Kavita Rao"]),
)
def test_real_chromium_aadhaar_lock_unlock_and_stale_otp_rejection(live_server, monkeypatch, mode, next_aadhaar, next_name):
    playwright = pytest.importorskip("playwright.async_api")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    async def run():
        sent = []

        async def send(event):
            sent.append(event)

        async def send_bytes(_frame):
            return None

        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await PortalDriver.open(browser, live_server, send, send_bytes=send_bytes)
            page = driver.page
            page.set_default_timeout(5000)

            await driver.apply({"type": "portal_fill", "name": "aadhaar", "value": "234567890124", "revision": "r1"})
            await driver.apply({"type": "portal_fill", "name": "name", "value": "Sunita Devi", "revision": "n1"})
            await driver.action("generate_otp", demo=False)
            await page.wait_for_selector("#otp-box:not([hidden])")
            await driver.owner_input({"kind": "otp", "box": "aadhaar", "value": "482913"})
            await page.wait_for_selector("#aadhaar-ok:not([hidden])")
            assert await page.is_disabled("#f-aadhaar")

            # Controlled correction unlocks the verified Aadhaar block and wipes verification.
            await driver.apply({"type": "portal_fill", "name": "aadhaar", "value": next_aadhaar, "revision": "r2"})
            await page.wait_for_selector("#aadhaar-ok", state="hidden")
            assert await page.evaluate("document.getElementById('f-aadhaar').dataset.raw") == next_aadhaar
            assert await page.evaluate("panValidationError().code") == "no_otp"

            # Changing Aadhaar or Name while a pending OTP is open drops it and rejects stale OTP submission.
            await driver.action("generate_otp", demo=False)
            await page.wait_for_selector("#otp-box:not([hidden])")
            if mode == "edit_aadhaar_while_pending":
                await driver.apply({"type": "portal_fill", "name": "aadhaar", "value": "234567890129", "revision": "r3"})
                expected_second = {"aadhaar": "r3", "name": "n1"}
            else:
                await driver.apply({"type": "portal_fill", "name": "name", "value": next_name, "revision": "n2"})
                expected_second = {"aadhaar": "r2", "name": "n2"}
            await page.wait_for_selector("#otp-box", state="hidden")
            await page.evaluate("() => { document.getElementById('otp').value = '482913'; return validateOtp(); }")
            assert await page.evaluate("otpVerified") is False

            # Only a fresh OTP for the latest details verifies them.
            await driver.action("generate_otp", demo=False)
            await page.wait_for_selector("#otp-box:not([hidden])")
            await driver.owner_input({"kind": "otp", "box": "aadhaar", "value": "482913"})
            await page.wait_for_selector("#aadhaar-ok:not([hidden])")
            for _ in range(50):
                if sum(1 for e in sent if e.get("data", {}).get("type") == "otp_verified") == 2:
                    break
                await asyncio.sleep(0.05)
            await driver.close()
            await browser.close()

        verified_revs = [e["data"]["revision"] for e in sent if e.get("data", {}).get("type") == "otp_verified"]
        return verified_revs, expected_second

    revs, expected_second = asyncio.run(run())
    assert revs == [{"aadhaar": "r1", "name": "n1"}, expected_second]
