"""A local Hindi walkthrough with fictional portal data."""

import asyncio
from collections.abc import Awaitable, Callable

from .redact import LABELS
from .session import Send, Session, assistant_event
from .tools import ToolRunner


async def run_demo(
    session: Session, send: Send, *,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> None:
    session.history.clear()
    session.facts.clear()
    session.vault.clear()
    session.vault_pending.clear()
    session.read_back.clear()
    session.filled.clear()
    session.awaiting_otp = False
    session.otp_verified = False
    session.demo_ready = False
    session.lang = "hi"
    session.demo = True
    await send({"type": "show_tab", "tab": "chat"})
    runner = ToolRunner(session, send, {})

    async def say(text: str) -> None:
        await send(assistant_event(text, "hi"))
        # Roughly how long the browser takes to speak it, so the screen never runs ahead of the voice.
        await sleep(max(1.4, len(text) / 13 + 0.4))

    async def owner(text: str) -> None:
        await send({"type": "transcript", "text": text})
        await send({"type": "ai_view", "text": f"{session.turn_state()}\n\n{text}"})
        await sleep(0.75)

    async def draft(**fields: str) -> None:
        for name, value in fields.items():
            await runner.save_field(name, value)
        await runner.read_back(list(fields))

    async def confirm(*fields: str) -> None:
        runner.confirmable = dict(session.facts)
        await runner.confirm_fields(list(fields))
        await runner.fill_portal(list(fields))

    async def secure(kind: str, value: str, prompt: str, *, fill: bool = True) -> None:
        await runner.ask_secure(kind, prompt)
        await sleep(0.9)
        await send(session.store_vault(kind, value))
        await owner(f"[{LABELS[kind]} ✓]")
        if fill:
            await runner.fill_portal([kind])

    await say("नमस्ते! यह फ़्री उद्यम फ़ॉर्म है, किसी को पैसे मत दीजिए। आप क्या काम करती हैं?")
    await owner("घर से टिफ़िन बनाकर भेजती हूँ, कल्याण में।")
    await say("बढ़िया! आधार, पैन और पासबुक पास रखिए। पहले आधार सुरक्षित बॉक्स में भरते हैं।")
    await secure("aadhaar", "000000000042", "डेमो का आधार नंबर सुरक्षित बॉक्स में भरा जा रहा है।", fill=False)

    await say("आधार पर आपका नाम क्या लिखा है?")
    await owner("सुनीता देवी।")
    await draft(name="Sunita Devi")
    await say("नाम सुनीता देवी, सही है?")
    await owner("हाँ, सही है।")
    await confirm("name")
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
    await draft(organisation_type="Proprietary", pan_name="SUNITA DEVI", pan_dob="12/08/1986")
    await say("अकेले का काम, SUNITA DEVI, तारीख़ 12 अगस्त 1986। ठीक है?")
    await owner("हाँ।")
    await confirm("organisation_type", "pan_name", "pan_dob")
    await runner.portal_action("validate_pan")

    await say("पिछले वित्त वर्ष में आईटीआर भरा? मशीनों की मौजूदा क़ीमत (WDV) और कुल सेल कितनी थी?")
    await owner("आईटीआर नहीं। पचास हज़ार निवेश और तीन लाख की कुल सेल।")
    await draft(itr_filed="No", investment="50000", turnover="300000")
    await say("आईटीआर नहीं, पचास हज़ार निवेश, तीन लाख सेल — माइक्रो श्रेणी। सही है?")
    await owner("जी, ठीक है।")
    await confirm("itr_filed", "investment", "turnover")

    await say("अब उद्यम का नाम, ईमेल, कैटेगरी, जेंडर और दिव्यांग की जानकारी बताइए — डेमो मोबाइल अपने आप भरेगा।")
    await owner("सुनीता होम टिफ़िन, ईमेल sunita.tiffin@example.com, ओबीसी, महिला, दिव्यांग नहीं।")
    await draft(
        business_name="Sunita Home Tiffin",
        mobile="0000000042",
        email="sunita.tiffin@example.com",
        social_category="OBC",
        gender="Female",
        divyang="No",
    )
    await say("सुनीता होम टिफ़िन, sunita.tiffin@example.com, ओबीसी, महिला, दिव्यांग नहीं। सही है?")
    await owner("हाँ।")
    await confirm("business_name", "mobile", "email", "social_category", "gender", "divyang")

    await say("काम का पूरा पता और पिन कोड बताइए।")
    await owner("12, स्टेशन रोड, कल्याण, ठाणे, महाराष्ट्र, 421301।")
    await draft(
        address_flat="12",
        address_road="Station Road",
        address_village="Kalyan",
        address_city="Kalyan",
        pin="421301",
        state="Maharashtra",
        district="Thane",
    )
    await say("12 स्टेशन रोड, कल्याण, ठाणे, महाराष्ट्र, पिन 421301। सही है?")
    await owner("जी।")
    await confirm("address_flat", "address_road", "address_village", "address_city", "pin", "state", "district")

    await say("काम कब शुरू किया? अकेले का काम है तो दोनों तारीख़ें एक ही रखती हूँ।")
    await owner("15 मार्च 2024।")
    await draft(incorporation_date="15/03/2024", start_date="15/03/2024")
    await say("दोनों तारीख़ें 15 मार्च 2024। ठीक है?")
    await owner("हाँ।")
    await confirm("incorporation_date", "start_date")

    await say("अब बैंक खाते के लिए सुरक्षित बॉक्स खोलती हूँ।")
    await secure("bank_account", "0000000000042", "डेमो का खाता नंबर सुरक्षित बॉक्स में भरा जा रहा है।")
    await say("बैंक का नाम और आईएफ़एससी कोड बताइए।")
    await owner("स्टेट बैंक ऑफ़ इंडिया, DEMO0504020।")
    await draft(bank_name="State Bank of India", ifsc="DEMO0504020")
    await say("State Bank of India, आईएफ़एससी DEMO0504020। सही है?")
    await owner("हाँ।")
    await confirm("bank_name", "ifsc")

    await draft(activity="Services", nic_code="56210 Event catering")
    await say("Services में कैटरिंग कोड 56210 मिला। यही काम है?")
    await owner("हाँ, सही है।")
    await confirm("activity", "nic_code")

    await say("यहाँ कितनी महिलाएँ, पुरुष या बाकी लोग काम करते हैं?")
    await owner("दो महिलाएँ, बाकी शून्य।")
    await draft(workers_male="0", workers_female="2", workers_other="0")
    await say("दो महिलाएँ, शून्य पुरुष और शून्य बाकी। सही है?")
    await owner("हाँ।")
    await confirm("workers_male", "workers_female", "workers_other")

    await say("देख लीजिए: सुनीता होम टिफ़िन, कल्याण, दो महिला कर्मचारी, ₹50,000 निवेश, ₹3,00,000 सेल। सब सही?")
    await owner("हाँ, सब सही है।")
    session.demo_ready = True
    await say(
        "फ़ॉर्म तैयार है। पोर्टल जांचिए, दोनों बॉक्स टिक कर Submit दबाइए और पोर्टल का ओटीपी खुद डालिए।"
    )
    await runner.portal_action("show_portal")
