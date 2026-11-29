/* UI strings for hands-free mode (Phase D), all 10 languages. */
(function () {
  "use strict";

  const S = (window.Udyam = window.Udyam || {}).strings = window.Udyam.strings || {};
  const ADD = {
    en: { liveToggle: "Hands-free", liveListening: "Listening. Just talk.", livePaused: "Paused. Tap the mic to listen.",
      liveHearing: "Hearing you…", liveUnavailable: "Hands-free isn't available. Press the mic to talk.",
      livePrivate: "Mic paused while you type a private number." },
    hi: { liveToggle: "बिना हाथ लगाए", liveListening: "सुन रही हूँ, बस बोलिए।", livePaused: "रुका है। सुनने के लिए माइक दबाइए।",
      liveHearing: "सुन रही हूँ…", liveUnavailable: "हैंड्स-फ़्री अभी नहीं चल रहा। बोलने के लिए माइक दबाइए।",
      livePrivate: "निजी नंबर डालते समय माइक रुका है।" },
    gu: { liveToggle: "હેન્ડ્સ-ફ્રી", liveListening: "સાંભળું છું, બસ બોલો.", livePaused: "થોભાવ્યું છે. સાંભળવા માટે માઇક દબાવો.",
      liveHearing: "સાંભળું છું…", liveUnavailable: "હેન્ડ્સ-ફ્રી ઉપલબ્ધ નથી. બોલવા માટે માઇક દબાવો.",
      livePrivate: "ખાનગી નંબર લખતી વખતે માઇક બંધ છે." },
    bn: { liveToggle: "হ্যান্ডস-ফ্রি", liveListening: "শুনছি, শুধু বলুন।", livePaused: "থামানো আছে। শুনতে মাইক চাপুন।",
      liveHearing: "শুনছি…", liveUnavailable: "হ্যান্ডস-ফ্রি চালু নেই। বলতে মাইক চাপুন।",
      livePrivate: "গোপন নম্বর লেখার সময় মাইক থামানো।" },
    mr: { liveToggle: "हँड्स-फ्री", liveListening: "ऐकते आहे, फक्त बोला.", livePaused: "थांबवले आहे. ऐकण्यासाठी माइक दाबा.",
      liveHearing: "ऐकते आहे…", liveUnavailable: "हँड्स-फ्री उपलब्ध नाही. बोलण्यासाठी माइक दाबा.",
      livePrivate: "खाजगी नंबर टाकताना माइक थांबला आहे." },
    pa: { liveToggle: "ਹੈਂਡਸ-ਫ੍ਰੀ", liveListening: "ਸੁਣ ਰਹੀ ਹਾਂ, ਬੱਸ ਬੋਲੋ।", livePaused: "ਰੁਕਿਆ ਹੈ। ਸੁਣਨ ਲਈ ਮਾਈਕ ਦੱਬੋ।",
      liveHearing: "ਸੁਣ ਰਹੀ ਹਾਂ…", liveUnavailable: "ਹੈਂਡਸ-ਫ੍ਰੀ ਉਪਲਬਧ ਨਹੀਂ। ਬੋਲਣ ਲਈ ਮਾਈਕ ਦੱਬੋ।",
      livePrivate: "ਨਿੱਜੀ ਨੰਬਰ ਲਿਖਦੇ ਸਮੇਂ ਮਾਈਕ ਰੁਕਿਆ ਹੈ।" },
    kn: { liveToggle: "ಹ್ಯಾಂಡ್ಸ್-ಫ್ರೀ", liveListening: "ಕೇಳುತ್ತಿದ್ದೇನೆ, ಮಾತನಾಡಿ.", livePaused: "ನಿಲ್ಲಿಸಲಾಗಿದೆ. ಕೇಳಲು ಮೈಕ್ ಒತ್ತಿ.",
      liveHearing: "ಕೇಳುತ್ತಿದ್ದೇನೆ…", liveUnavailable: "ಹ್ಯಾಂಡ್ಸ್-ಫ್ರೀ ಲಭ್ಯವಿಲ್ಲ. ಮಾತನಾಡಲು ಮೈಕ್ ಒತ್ತಿ.",
      livePrivate: "ಖಾಸಗಿ ಸಂಖ್ಯೆ ಬರೆಯುವಾಗ ಮೈಕ್ ನಿಂತಿದೆ." },
    te: { liveToggle: "హ్యాండ్స్-ఫ్రీ", liveListening: "వింటున్నాను, మాట్లాడండి.", livePaused: "ఆపబడింది. వినడానికి మైక్ నొక్కండి.",
      liveHearing: "వింటున్నాను…", liveUnavailable: "హ్యాండ్స్-ఫ్రీ అందుబాటులో లేదు. మాట్లాడటానికి మైక్ నొక్కండి.",
      livePrivate: "ప్రైవేట్ నంబర్ రాసేటప్పుడు మైక్ ఆగింది." },
    ta: { liveToggle: "ஹேண்ட்ஸ்-ஃப்ரீ", liveListening: "கேட்கிறேன், பேசுங்கள்.", livePaused: "நிறுத்தப்பட்டது. கேட்க மைக்கை அழுத்துங்கள்.",
      liveHearing: "கேட்கிறேன்…", liveUnavailable: "ஹேண்ட்ஸ்-ஃப்ரீ கிடைக்கவில்லை. பேச மைக்கை அழுத்துங்கள்.",
      livePrivate: "தனிப்பட்ட எண்ணை எழுதும்போது மைக் நிறுத்தப்பட்டுள்ளது." },
    ml: { liveToggle: "ഹാൻഡ്സ്-ഫ്രീ", liveListening: "കേൾക്കുന്നു, സംസാരിക്കൂ.", livePaused: "നിർത്തി. കേൾക്കാൻ മൈക്ക് അമർത്തുക.",
      liveHearing: "കേൾക്കുന്നു…", liveUnavailable: "ഹാൻഡ്സ്-ഫ്രീ ലഭ്യമല്ല. സംസാരിക്കാൻ മൈക്ക് അമർത്തുക.",
      livePrivate: "സ്വകാര്യ നമ്പർ എഴുതുമ്പോൾ മൈക്ക് നിർത്തിയിരിക്കുന്നു." }
  };
  Object.keys(ADD).forEach((code) => {
    S[code] = Object.assign(S[code] || {}, ADD[code]);
  });
})();
