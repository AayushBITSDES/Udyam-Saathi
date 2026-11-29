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

    await say("नमस्ते! मैं आपका उद्यम फ़ॉर्म तैयार करने में मदद करूँगी। यह बिल्कुल मुफ़्त है, इसके लिए किसी को पैसे मत दीजिए। आप क्या काम करती हैं?")
    await owner("मैं कल्याण में घर से टिफ़िन बनाकर भेजती हूँ।")
    await say("उद्यम पंजीकरण मुफ़्त है। आधार, पैन और बैंक की पासबुक पास रखिए।")
    await owner("तीनों मेरे पास हैं।")
    await say("आधार के लिए सुरक्षित बॉक्स खोलती हूँ। इसमें डेमो का नंबर अपने आप भर जाएगा।")
    await secure("aadhaar", "000000000042", "डेमो का आधार नंबर सुरक्षित बॉक्स में भरा जा रहा है।", fill=False)

    await say("आधार पर आपका नाम कैसे लिखा है?")
    await owner("सुनीता देवी।")
    await draft(name="Sunita Devi", mobile="0000000042")
    await say("नाम सुनीता देवी है। डेमो के मोबाइल नंबर के आख़िरी दो अंक चार और दो हैं। दोनों सही हैं?")
    await owner("हाँ, सही है।")
    await confirm("name", "mobile")
    await runner.fill_portal(["aadhaar"])
    await runner.portal_action("generate_otp")
    await runner.portal_action("show_portal")
    await say("आपके मोबाइल पर ओटीपी आया है। उसे पोर्टल के बॉक्स में खुद डालिए, मुझे मत बताइए।")
    # Chat returns when the portal posts otp_verified. A timer switches away while the OTP box is still on screen.

    await say("अब पैन के लिए सुरक्षित बॉक्स खोलती हूँ।")
    await secure("pan", "DEMOX0042Z", "डेमो का पैन सुरक्षित बॉक्स में भरा जा रहा है।")
    await say("टिफ़िन का कारोबार आप अकेले चलाती हैं या कोई साझेदार भी है?")
    await owner("मैं अकेली मालिक हूँ। नाम सुनीता होम टिफ़िन है।")
    await draft(organisation_type="Proprietary", business_name="Sunita Home Tiffin")
    await say("एकल स्वामित्व और कारोबार का नाम सुनीता होम टिफ़िन। ठीक है?")
    await owner("हाँ।")
    await confirm("organisation_type", "business_name")

    await say("काम का पता और शुरू करने की तारीख़ बताइए।")
    await owner("बारह, स्टेशन रोड, कल्याण, ठाणे ज़िला, महाराष्ट्र। पिन 421301। शुरू किया 15 मार्च 2024 को।")
    await draft(address="12 Station Road, Kalyan", district="Thane", state="Maharashtra",
                pin="421301", start_date="15/03/2024")
    await say("बारह स्टेशन रोड, कल्याण, ठाणे ज़िला, महाराष्ट्र। पिन चार दो एक तीन शून्य एक। शुरुआत पंद्रह मार्च दो हज़ार चौबीस। सही है?")
    await owner("जी, सही है।")
    await confirm("address", "district", "state", "pin", "start_date")

    await draft(activity="Services", nic_code="56210 Event catering")
    await say("टिफ़िन सेवा के लिए कैटरिंग का कोड पाँच छह दो एक शून्य मिला। यही काम है?")
    await owner("हाँ, सही है।")
    await confirm("activity", "nic_code")

    await say("आपके यहाँ कितनी महिलाएँ और कितने पुरुष काम करते हैं?")
    await owner("दो महिलाएँ हैं। कोई पुरुष नहीं है।")
    await draft(workers_female="2", workers_male="0")
    await say("दो महिलाएँ और शून्य पुरुष। सही है?")
    await owner("हाँ।")
    await confirm("workers_female", "workers_male")

    await say("उपकरणों में कितना लगाया? पिछले साल की कुल बिक्री कितनी थी?")
    await owner("पचास हज़ार लगाए। पिछले साल तीन लाख की बिक्री हुई।")
    await draft(investment="50000", turnover="300000")
    await say("उपकरणों में पचास हज़ार रुपये और पिछले साल की बिक्री तीन लाख रुपये। ठीक है?")
    await owner("जी, ठीक है।")
    await confirm("investment", "turnover")

    await say("इन रक़मों के हिसाब से आपका उद्यम माइक्रो श्रेणी में आता है। अब बैंक खाते का सुरक्षित बॉक्स खोलती हूँ।")
    await secure("bank_account", "0000000000042", "डेमो का खाता नंबर सुरक्षित बॉक्स में भरा जा रहा है।")
    await say("पासबुक पर दिया आईएफ़एससी बताइए।")
    await owner("डी, ई, एम, ओ, और उसके बाद 0000042।")
    await draft(ifsc="DEMO0000042")
    await say("आईएफ़एससी डी ई एम ओ, फिर पाँच शून्य, चार, दो। सही है?")
    await owner("हाँ।")
    await confirm("ifsc")

    await say("एक बार देख लेते हैं। सुनीता होम टिफ़िन, कल्याण। दो कर्मचारी, पचास हज़ार का निवेश और तीन लाख की बिक्री। सब सही है?")
    await owner("हाँ, सब सही है।")
    session.demo_ready = True
    await say("फ़ॉर्म तैयार है। पोर्टल में नीचे घोषणा वाले बॉक्स पर टिक कीजिए, फिर सबमिट बटन आप खुद दबाइए।")
    await runner.portal_action("show_portal")
