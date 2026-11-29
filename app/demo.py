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
        await sleep(max(1.8, len(text) / 12 + 0.6))

    async def owner(text: str) -> None:
        await send({"type": "transcript", "text": text})
        await send({"type": "ai_view", "text": f"{session.turn_state()}\n\n{text}"})
        await sleep(1.1)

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
        await sleep(1.25)
        await send(session.store_vault(kind, value))
        await owner(f"[{LABELS[kind]} ✓]")
        if fill:
            await runner.fill_portal([kind])

    await say("नमस्ते! मैं आपका उद्यम फ़ॉर्म तैयार करने में मदद करूँगी। यह बिल्कुल फ़्री है, इसके लिए किसी को पैसे मत दीजिए। आप क्या काम करती हैं?")
    await owner("मैं कल्याण में घर से टिफ़िन बनाकर भेजती हूँ।")
    await say("बढ़िया! बस आधार, पैन और बैंक की पासबुक पास रखिए — दस मिनट लगेंगे।")
    await owner("तीनों मेरे पास हैं।")
    await say("पहले आधार के लिए सुरक्षित बॉक्स खोलती हूँ, इसमें डेमो नंबर अपने आप भर जाएगा।")
    await secure("aadhaar", "000000000042", "डेमो का आधार नंबर सुरक्षित बॉक्स में भरा जा रहा है।", fill=False)

    await say("आधार पर आपका नाम कैसे लिखा है?")
    await owner("सुनीता देवी।")
    await draft(name="Sunita Devi")
    await say("नाम सुनीता देवी है। सही है?")
    await owner("हाँ, सही है।")
    await confirm("name")
    await runner.fill_portal(["aadhaar"])
    await runner.portal_action("generate_otp")
    await runner.portal_action("show_portal")
    await say("फ़ोन पर ओटीपी आया है। उसे पोर्टल के बॉक्स में खुद डालिए, मुझे मत बताइए।")
    # Chat returns when the portal posts otp_verified. A timer switches away while the OTP box is still on screen.

    await say("अब बताइए काम अकेले चलाती हैं या किसी पार्टनर के साथ, और पैन के लिए सुरक्षित बॉक्स खोलती हूँ।")
    await owner("मैं अकेली चलाती हूँ।")
    await secure("pan", "DEMOX0042Z", "डेमो का पैन सुरक्षित बॉक्स में भरा जा रहा है।")
    await say("पैन पर भी नाम SUNITA DEVI ही है ना, और जन्म की तारीख़ क्या लिखी है?")
    await owner("हाँ, SUNITA DEVI ही है और तारीख़ 12 अगस्त 1986।")
    await draft(organisation_type="Proprietary", pan_name="SUNITA DEVI", pan_dob="12/08/1986")
    await say("अकेले का बिज़नेस, पैन पर नाम SUNITA DEVI और तारीख़ बारह अगस्त उन्नीस सौ छियासी। ठीक है?")
    await owner("हाँ।")
    await confirm("organisation_type", "pan_name", "pan_dob")
    await runner.portal_action("validate_pan")

    await say("पैन वैलिडेट हो गया। पिछले साल आईटीआर भरा था? और मशीन या सामान में कितना लगाया, पिछले साल की कुल सेल कितनी थी?")
    await owner("आईटीआर नहीं भरा। पचास हज़ार लगाए और पिछले साल तीन लाख की सेल हुई।")
    await draft(itr_filed="No", investment="50000", turnover="300000")
    await say("आईटीआर नहीं, पचास हज़ार का निवेश और तीन लाख रुपये की सेल — आपका बिज़नेस माइक्रो श्रेणी में आता है। सही है?")
    await owner("जी, ठीक है।")
    await confirm("itr_filed", "investment", "turnover")

    await say("अब ईमेल, दुकान का नाम और कैटेगरी, जेंडर व दिव्यांग की जानकारी बताइए — डेमो का मोबाइल नंबर अपने आप भर जाएगा।")
    await owner("ईमेल sunita.tiffin@example.com है, काम का नाम सुनीता होम टिफ़िन। ओबीसी, महिला हूँ और कोई दिव्यांगता नहीं है।")
    await draft(
        mobile="0000000042",
        email="sunita.tiffin@example.com",
        social_category="OBC",
        gender="Female",
        divyang="No",
        business_name="Sunita Home Tiffin",
    )
    await say("सुनीता होम टिफ़िन, ईमेल sunita.tiffin@example.com, ओबीसी, महिला, दिव्यांग नहीं और डेमो मोबाइल। सब सही है?")
    await owner("हाँ।")
    await confirm("mobile", "email", "social_category", "gender", "divyang", "business_name")

    await say("काम का पूरा पता और पिन कोड बताइए।")
    await owner("12, स्टेशन रोड, कल्याण, ठाणे ज़िला, महाराष्ट्र, पिन 421301।")
    await draft(
        address_flat="12",
        address_road="Station Road",
        address_village="Kalyan",
        address_city="Kalyan",
        pin="421301",
        state="Maharashtra",
        district="Thane",
    )
    await say("बारह, स्टेशन रोड, कल्याण, ठाणे, महाराष्ट्र, पिन चार दो एक तीन शून्य एक। सही है?")
    await owner("जी, सही है।")
    await confirm("address_flat", "address_road", "address_village", "address_city", "pin", "state", "district")

    await say("काम कब शुरू किया? अकेले का काम है तो रजिस्ट्रेशन और शुरुआत की तारीख़ एक ही रखती हूँ।")
    await owner("15 मार्च 2024 को शुरू किया।")
    await draft(incorporation_date="15/03/2024", start_date="15/03/2024")
    await say("दोनों तारीख़ें पंद्रह मार्च दो हज़ार चौबीस। ठीक है?")
    await owner("हाँ।")
    await confirm("incorporation_date", "start_date")

    await say("अब बैंक खाते के लिए सुरक्षित बॉक्स खोलती हूँ।")
    await secure("bank_account", "0000000000042", "डेमो का खाता नंबर सुरक्षित बॉक्स में भरा जा रहा है।")
    await say("पासबुक से बैंक का नाम और आईएफ़एससी कोड बताइए।")
    await owner("स्टेट बैंक ऑफ़ इंडिया, आईएफ़एससी DEMO0504020।")
    await draft(bank_name="State Bank of India", ifsc="DEMO0504020")
    await say("State Bank of India और आईएफ़एससी डी ई एम ओ शून्य पाँच शून्य चार शून्य दो शून्य। सही है?")
    await owner("हाँ।")
    await confirm("bank_name", "ifsc")

    await draft(activity="Services", nic_code="56210 Event catering")
    await say("टिफ़िन के लिए Services में कैटरिंग कोड पाँच छह दो एक शून्य मिला। यही काम है?")
    await owner("हाँ, सही है।")
    await confirm("activity", "nic_code")

    await say("आपके यहाँ कितनी महिलाएँ, पुरुष या बाकी लोग काम करते हैं?")
    await owner("दो महिलाएँ हैं, बाकी कोई नहीं।")
    await draft(workers_male="0", workers_female="2", workers_other="0")
    await say("दो महिलाएँ, शून्य पुरुष और शून्य बाकी। सही है?")
    await owner("हाँ।")
    await confirm("workers_male", "workers_female", "workers_other")

    await say("एक बार देख लीजिए: सुनीता होम टिफ़िन, कल्याण, दो महिला कर्मचारी, पचास हज़ार का निवेश और तीन लाख की सेल। सब सही है?")
    await owner("हाँ, सब सही है।")
    session.demo_ready = True
    await say(
        "फ़ॉर्म तैयार है। पोर्टल पर सारी जानकारी देख लीजिए, नीचे दोनों डिक्लेरेशन बॉक्स पर टिक कीजिए, "
        "Submit & Get Final OTP दबाइए, ओटीपी डालिए और Final Submit खुद दबाइए।"
    )
    await runner.portal_action("show_portal")
