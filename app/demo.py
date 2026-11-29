"""A local Hindi walkthrough with fictional portal data."""

import asyncio
from collections.abc import Awaitable, Callable

from .readback import confirm_card
from .redact import LABELS
from .session import Send, Session, assistant_event
from .inputs import apply_input, build_box
from .tools import NO_CARD, ToolRunner


async def run_demo(
    session: Session, send: Send, *,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> None:
    session.history.clear()
    session.facts.clear()
    session.vault.clear()
    session.vault_pending.clear()
    session.readback_card = None
    session.last_sent = ""
    session.filled.clear()
    session.demo_ready = False
    session.lang = "hi"
    session.demo = True
    await send({"type": "show_tab", "tab": "chat"})
    runner = ToolRunner(session, send)

    async def say(text: str) -> None:
        session.note_sent("assistant")
        await send(assistant_event(text, "hi"))
        # Roughly how long the browser takes to speak it, so the screen never runs ahead of the voice.
        await sleep(max(1.3, len(text) / 13.5 + 0.35))

    async def owner(text: str) -> None:
        await send({"type": "transcript", "text": text})
        await send({"type": "ai_view", "text": f"{session.turn_state()}\n\n{text}"})
        await sleep(0.65)

    async def check_step(prompt: str, reply: str = "", *, tap: bool = False, **fields: str) -> None:
        for name, value in fields.items():
            await runner.save_field(name, value)
        await say(prompt)
        await runner.read_back([name for name in fields if name not in NO_CARD])
        if tap and session.readback_card is not None:
            card_id = session.readback_card.id
            await sleep(0.55)
            await send({"type": "demo_tap_readback", "id": card_id})
            await sleep(0.55)
            # Headless tests have no browser to echo readback_yes back; confirm if still pending.
            if session.readback_card is not None and session.readback_card.id == card_id:
                await confirm_card(session, send, card_id=card_id, fill=True)
            return
        await sleep(0.45)
        await owner(reply)
        await confirm_card(session, send, require_last=True, fill=True)

    async def tap(name: str, prompt: str, value: str) -> None:
        """Reply buttons under the message; the owner's tap is the confirmation, so no card follows."""
        await say(prompt)
        box = build_box(session, name, prompt, [])
        await runner.send_input(box)
        await sleep(0.6)
        await send({"type": "demo_tap_input", "id": box.id, "value": value})
        await sleep(0.35)
        shown, _ = await apply_input(session, send, box, value)
        await send({"type": "transcript", "text": shown, "input": name})

    async def secure(kind: str, value: str, prompt: str, *, fill: bool = True) -> None:
        await runner.ask_secure(kind, prompt)
        await sleep(0.9)
        await send(session.store_vault(kind, value))
        await owner(f"[{LABELS[kind]} ✓]")
        if fill:
            await runner.fill_portal([kind])

    await say("नमस्ते! यह फ़्री उद्यम फ़ॉर्म है, किसी को पैसे मत दीजिए। आप क्या काम करती हैं?")
    await owner("कल्याण में शादियों और पार्टियों के लिए खाना बनाती हूँ।")
    await say("बढ़िया! आधार, पैन और पासबुक पास रखिए। पहले आधार सुरक्षित बॉक्स में भरते हैं।")
    await secure("aadhaar", "000000000042", "डेमो का आधार नंबर सुरक्षित बॉक्स में भरा जा रहा है।", fill=False)

    await say("आधार पर आपका नाम क्या लिखा है?")
    await owner("सुनीता देवी।")
    await check_step("नाम सुनीता देवी, सही है?", tap=True, name="Sunita Devi")
    await runner.fill_portal(["aadhaar"])
    await runner.portal_action("generate_otp")
    await runner.portal_action("show_portal")
    await say("पोर्टल के बॉक्स में ओटीपी खुद डालिए, मुझे मत बताइए।")
    # Chat returns when the portal posts otp_verified. A timer switches away while the OTP box is still on screen.

    await say("काम अकेले चलाती हैं या पार्टनर के साथ? पैन बॉक्स खोलती हूँ।")
    await owner("मैं अकेली चलाती हूँ।")
    await secure("pan", "DEMOX0042Z", "डेमो का पैन सुरक्षित बॉक्स में भरा जा रहा है।")
    await say("पैन पर नाम SUNITA DEVI ही है ना, और जन्म तारीख़?")
    await owner("हाँ, SUNITA DEVI और 12 अगस्त 1986।")
    await check_step(
        "अकेले का काम, SUNITA DEVI, तारीख़ 12 अगस्त 1986। ठीक है?",
        tap=True,
        organisation_type="Proprietary", pan_name="SUNITA DEVI", pan_dob="12/08/1986",
    )
    await runner.portal_action("validate_pan")

    await tap("itr_filed", "पिछले साल ITR भरा था?", "No")
    await tap("gstin", "GST नंबर है?", "No")
    await say("मशीनों की मौजूदा क़ीमत और पिछले साल की कुल सेल?")
    await owner("पचास हज़ार निवेश और तीन लाख की कुल सेल।")
    await check_step(
        "पचास हज़ार निवेश, तीन लाख सेल, यानी माइक्रो श्रेणी। सही है?",
        "जी, ठीक है।",
        investment="50000", turnover="300000",
    )

    await tap("gender", "Gender बता दीजिए।", "Female")
    await say("उद्यम का नाम, मोबाइल, ईमेल, कैटेगरी और दिव्यांग की जानकारी बताइए।")
    await owner("सुनीता कैटरिंग, मोबाइल 0000000042, ईमेल sunita.catering@example.com, ओबीसी, दिव्यांग नहीं।")
    await check_step(
        "सुनीता कैटरिंग, 0000000042, यह ईमेल। सही है? कैटेगरी भर दी।",
        "हाँ।",
        business_name="Sunita Catering",
        mobile="0000000042",
        email="sunita.catering@example.com",
        social_category="OBC",
        divyang="No",
    )

    await say("काम का पूरा पता और पिन कोड बताइए।")
    await owner("12, स्टेशन रोड, कल्याण, ठाणे, महाराष्ट्र, 421301।")
    await check_step(
        "12 स्टेशन रोड, कल्याण, ठाणे, पिन 421301। सही है?",
        "जी।",
        address_flat="12",
        address_road="Station Road",
        address_village="Kalyan",
        address_city="Kalyan",
        pin="421301",
        state="Maharashtra",
        district="Thane",
    )
    # She cooks at this address (said at the start), so it is also the first unit, typed in on screen.
    await runner.portal_action("add_plant")

    await say("काम कब शुरू किया? अकेले का काम है तो दोनों तारीख़ें एक ही रखती हूँ।")
    await owner("15 मार्च 2024।")
    await check_step(
        "दोनों तारीख़ें 15 मार्च 2024। ठीक है?",
        "हाँ।",
        incorporation_date="15/03/2024", start_date="15/03/2024",
    )

    await say("अब बैंक खाते के लिए सुरक्षित बॉक्स खोलती हूँ।")
    await secure("bank_account", "0000000000042", "डेमो का खाता नंबर सुरक्षित बॉक्स में भरा जा रहा है।")
    await say("बैंक का नाम और आईएफ़एससी कोड बताइए।")
    await owner("स्टेट बैंक ऑफ़ इंडिया, DEMO0504020।")
    await check_step(
        "State Bank of India, आईएफ़एससी DEMO0504020। सही है?",
        "हाँ।",
        bank_name="State Bank of India", ifsc="DEMO0504020",
    )

    await check_step(
        "शादियों और पार्टियों की कैटरिंग का कोड 56210 है। सही है?",
        "हाँ, सही है।",
        activity="Services", nic_code="56210 Event catering",
    )

    await say("यहाँ कितनी महिलाएँ, पुरुष या बाकी लोग काम करते हैं?")
    await owner("दो महिलाएँ, बाकी शून्य।")
    await check_step(
        "दो महिलाएँ, शून्य पुरुष और शून्य बाकी। सही है?",
        "हाँ।",
        workers_male="0", workers_female="2", workers_other="0",
    )

    await say("सुनीता कैटरिंग, कल्याण, दो महिलाएँ, ₹50,000 निवेश, ₹3,00,000 सेल। सब सही?")
    await owner("हाँ, सब सही है।")
    session.demo_ready = True
    await say(
        "फ़ॉर्म तैयार है। पोर्टल जांचिए, Submit दबाकर दोनों बार OK कीजिए और ओटीपी खुद डालिए।"
    )
    await runner.portal_action("show_portal")
