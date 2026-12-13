/* A refused or resent OTP, explained in the owner's language. The form keeps its own English message; the phone
   says what happened above the form and, in browser mode, brings the OTP sheet back with a Resend OTP button.
   The form tells the phone only which box refused a code and why. The code never comes back, and none of this
   goes to the server or the AI. */
(function () {
  "use strict";

  const S = (window.Udyam = window.Udyam || {}).strings = window.Udyam.strings || {};
  // otpResend keeps the form's own English words, so the owner can find the same button on the form.
  const ADD = {
    en: {
      otpWrong: "The form says this OTP is wrong. Check the SMS and type the 6 digits again.",
      otpExpired: "This OTP has expired. Tap Resend OTP to get a new one.",
      otpShort: "An OTP has 6 digits. Please check it and type it again.",
      otpResent: "A new OTP has been sent to your mobile. Type the new one.",
      otpResend: "Resend OTP"
    },
    hi: {
      otpWrong: "फ़ॉर्म के अनुसार यह OTP गलत है। SMS देखकर 6 अंक फिर से डालिए।",
      otpExpired: "इस OTP की समय-सीमा खत्म हो गई है। नया OTP पाने के लिए Resend OTP दबाइए।",
      otpShort: "OTP में 6 अंक होते हैं। देखकर फिर से डालिए।",
      otpResent: "आपके मोबाइल पर नया OTP भेजा गया है। नया OTP डालिए।",
      otpResend: "OTP फिर से भेजें (Resend OTP)"
    },
    gu: {
      otpWrong: "ફોર્મ કહે છે કે આ OTP ખોટો છે. SMS જોઈને 6 અંક ફરી લખો.",
      otpExpired: "આ OTP ની સમય મર્યાદા પૂરી થઈ ગઈ છે. નવો OTP મેળવવા Resend OTP દબાવો.",
      otpShort: "OTP માં 6 અંક હોય છે. તપાસીને ફરી લખો.",
      otpResent: "તમારા મોબાઇલ પર નવો OTP મોકલાયો છે. નવો OTP લખો.",
      otpResend: "OTP ફરી મોકલો (Resend OTP)"
    },
    bn: {
      otpWrong: "ফর্ম বলছে এই OTP ভুল। SMS দেখে 6টি অঙ্ক আবার লিখুন।",
      otpExpired: "এই OTP-র মেয়াদ শেষ হয়ে গেছে। নতুন OTP পেতে Resend OTP চাপুন।",
      otpShort: "OTP-তে 6টি অঙ্ক থাকে। দেখে আবার লিখুন।",
      otpResent: "আপনার মোবাইলে নতুন OTP পাঠানো হয়েছে। নতুন OTP লিখুন।",
      otpResend: "আবার OTP পাঠান (Resend OTP)"
    },
    mr: {
      otpWrong: "फॉर्मनुसार हा OTP चुकीचा आहे. SMS पाहून 6 अंक पुन्हा लिहा.",
      otpExpired: "या OTP ची मुदत संपली आहे. नवीन OTP मिळवण्यासाठी Resend OTP दाबा.",
      otpShort: "OTP मध्ये 6 अंक असतात. तपासून पुन्हा लिहा.",
      otpResent: "तुमच्या मोबाइलवर नवीन OTP पाठवला आहे. नवीन OTP लिहा.",
      otpResend: "OTP पुन्हा पाठवा (Resend OTP)"
    },
    pa: {
      otpWrong: "ਫ਼ਾਰਮ ਮੁਤਾਬਕ ਇਹ OTP ਗਲਤ ਹੈ। SMS ਦੇਖ ਕੇ 6 ਅੰਕ ਦੁਬਾਰਾ ਲਿਖੋ।",
      otpExpired: "ਇਸ OTP ਦੀ ਮਿਆਦ ਖਤਮ ਹੋ ਗਈ ਹੈ। ਨਵਾਂ OTP ਲੈਣ ਲਈ Resend OTP ਦਬਾਓ।",
      otpShort: "OTP ਵਿੱਚ 6 ਅੰਕ ਹੁੰਦੇ ਹਨ। ਜਾਂਚ ਕੇ ਦੁਬਾਰਾ ਲਿਖੋ।",
      otpResent: "ਤੁਹਾਡੇ ਮੋਬਾਈਲ 'ਤੇ ਨਵਾਂ OTP ਭੇਜਿਆ ਗਿਆ ਹੈ। ਨਵਾਂ OTP ਲਿਖੋ।",
      otpResend: "OTP ਦੁਬਾਰਾ ਭੇਜੋ (Resend OTP)"
    },
    kn: {
      otpWrong: "ಫಾರ್ಮ್ ಪ್ರಕಾರ ಈ OTP ತಪ್ಪಾಗಿದೆ. SMS ನೋಡಿ 6 ಅಂಕೆಗಳನ್ನು ಮತ್ತೆ ಬರೆಯಿರಿ.",
      otpExpired: "ಈ OTP ಅವಧಿ ಮುಗಿದಿದೆ. ಹೊಸ OTP ಪಡೆಯಲು Resend OTP ಒತ್ತಿರಿ.",
      otpShort: "OTP ಯಲ್ಲಿ 6 ಅಂಕೆಗಳಿರುತ್ತವೆ. ಪರಿಶೀಲಿಸಿ ಮತ್ತೆ ಬರೆಯಿರಿ.",
      otpResent: "ನಿಮ್ಮ ಮೊಬೈಲ್‌ಗೆ ಹೊಸ OTP ಕಳುಹಿಸಲಾಗಿದೆ. ಹೊಸ OTP ಬರೆಯಿರಿ.",
      otpResend: "OTP ಮತ್ತೆ ಕಳುಹಿಸಿ (Resend OTP)"
    },
    te: {
      otpWrong: "ఫారం ప్రకారం ఈ OTP తప్పు. SMS చూసి 6 అంకెలు మళ్ళీ రాయండి.",
      otpExpired: "ఈ OTP గడువు ముగిసింది. కొత్త OTP కోసం Resend OTP నొక్కండి.",
      otpShort: "OTP లో 6 అంకెలు ఉంటాయి. చూసి మళ్ళీ రాయండి.",
      otpResent: "మీ మొబైల్‌కు కొత్త OTP పంపబడింది. కొత్త OTP రాయండి.",
      otpResend: "OTP మళ్ళీ పంపండి (Resend OTP)"
    },
    ta: {
      otpWrong: "படிவத்தின்படி இந்த OTP தவறு. SMS பார்த்து 6 இலக்கங்களை மீண்டும் எழுதுங்கள்.",
      otpExpired: "இந்த OTP காலாவதியாகிவிட்டது. புதிய OTP பெற Resend OTP அழுத்துங்கள்.",
      otpShort: "OTP இல் 6 இலக்கங்கள் இருக்கும். சரிபார்த்து மீண்டும் எழுதுங்கள்.",
      otpResent: "உங்கள் மொபைலுக்கு புதிய OTP அனுப்பப்பட்டது. புதிய OTP ஐ எழுதுங்கள்.",
      otpResend: "OTP மீண்டும் அனுப்பவும் (Resend OTP)"
    },
    ml: {
      otpWrong: "ഫോം പ്രകാരം ഈ OTP തെറ്റാണ്. SMS നോക്കി 6 അക്കം വീണ്ടും എഴുതുക.",
      otpExpired: "ഈ OTP യുടെ കാലാവധി കഴിഞ്ഞു. പുതിയ OTP ലഭിക്കാൻ Resend OTP അമർത്തുക.",
      otpShort: "OTP യിൽ 6 അക്കം ഉണ്ട്. പരിശോധിച്ച് വീണ്ടും എഴുതുക.",
      otpResent: "നിങ്ങളുടെ മൊബൈലിലേക്ക് പുതിയ OTP അയച്ചു. പുതിയ OTP എഴുതുക.",
      otpResend: "OTP വീണ്ടും അയയ്ക്കുക (Resend OTP)"
    }
  };
  Object.keys(ADD).forEach((code) => {
    S[code] = Object.assign(S[code] || {}, ADD[code]);
  });
})();

(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const REASONS = { format: "otpShort", wrong: "otpWrong", expired: "otpExpired" };
  const note = document.getElementById("portal-otp-note");
  const notice = document.getElementById("otp-notice");
  const resend = document.getElementById("btn-otp-resend");

  // data-i18n lets a language change while it shows translate it again (screens.js applyLang).
  function render(node, key, isError) {
    node.dataset.i18n = key;
    node.textContent = U.tr(key);
    node.classList.toggle("is-error", isError);
    node.setAttribute("role", isError ? "alert" : "status");
    node.hidden = false;
  }

  function hide(node) {
    delete node.dataset.i18n;
    node.hidden = true;
    node.textContent = "";
  }

  // Every portal event: the note above the form says why the last code was refused, or that a new one was sent,
  // until the next code goes through or is no longer wanted.
  function update(data) {
    if (data.type === "otp_rejected") render(note, REASONS[data.reason] || "otpWrong", true);
    else if (data.type === "otp_sent" && data.resent === true) render(note, "otpResent", false);
    else if (["otp_sent", "otp_verified", "otp_cleared", "final_otp_cleared", "submitted"].includes(data.type)) hide(note);
  }

  // The note takes room from the browser-mode view, so whenever its height changes (shown, hidden, new
  // words, another language) the server's page is told its new size.
  if (window.ResizeObserver) {
    new ResizeObserver(() => {
      if (U.portalView && U.portalView.isOn()) requestAnimationFrame(U.portalView.resize);
    }).observe(note);
  }

  // When the owner used the OTP sheet (browser mode, or chat tab in iframe mode), bring it back with the reason.
  function rejected(data) {
    if (state.portalMode !== "browser" && state.activeTab === "portal") return;
    U.secure.openOtpSheet(data.box, state.otpTicket);
    render(notice, REASONS[data.reason] || "otpWrong", true);
  }

  // The owner asked for it, so the sheet shows even in the Demo (which stopped typing) unless they are on the portal tab.
  function resent(data) {
    if ((state.portalMode === "browser" || state.activeTab !== "portal") && state.currentSecureKind !== "otp") {
      U.secure.openOtpSheet(data.box, data.ticket);
    } else if (state.currentSecureKind === "otp" && U.secure && U.secure.bindOtpChallenge) {
      U.secure.bindOtpChallenge(data.box, data.ticket);
    }
    if (state.currentSecureKind !== "otp") return;
    if (U.secure && U.secure.clearBoxes) U.secure.clearBoxes();
    else U.el.secureInput.value = "";  // Anything typed while the form was resending was for the old code.
    render(notice, "otpResent", false);
    resend.disabled = false;
    waited();
  }

  // Called by the secure sheet: Resend OTP shows on the OTP sheet only, and only for the practice form, whose
  // button it presses. On the official site the owner taps the site's own button.
  function onOpen(kind) {
    hide(notice);
    resend.dataset.i18n = "otpResend";
    resend.textContent = U.tr("otpResend");
    resend.hidden = !(kind === "otp" && state.portalTarget !== "official");
    resend.disabled = false;  // Each answer from the form (a new code, or a refusal) opens the sheet again.
    waited();
  }

  function onClose() {
    hide(notice);
    resend.hidden = true;
    waited();
  }

  // While the form is resending, the old code is gone from the sheet and Send waits, so it can't race the new one.
  let waiting = 0;
  function waited() {
    if (!waiting) return;
    clearTimeout(waiting);
    waiting = 0;
    if (U.secure && U.secure.updateValidity) U.secure.updateValidity();
    else if (state.currentSecureKind !== "otp") U.el.btnSecureSubmit.disabled = false;
  }

  resend.addEventListener("click", () => {
    if (state.currentSecureKind !== "otp" || state.portalTarget === "official") return;
    hide(notice);
    const box = state.otpBox === "final" ? "final" : "aadhaar";
    const sent = state.portalMode === "iframe"
      ? U.portal.sendIframeResend(box)
      : U.ws.send({ type: "portal_input", kind: "otp_resend", box });
    if (!sent) return;
    // One press, one new code. The form's answer opens the sheet again, which turns both buttons back on;
    // so does this timer, in case the form had nothing to resend.
    resend.disabled = true;
    if (U.secure && U.secure.clearBoxes) U.secure.clearBoxes();
    else U.el.secureInput.value = "";
    U.el.btnSecureSubmit.disabled = true;
    clearTimeout(waiting);
    waiting = setTimeout(() => { resend.disabled = false; waited(); }, 4000);
  });

  // Send pressed again: the sheet's own check speaks now, so the last refusal goes.
  U.el.secureForm.addEventListener("submit", () => {
    if (state.currentSecureKind === "otp") hide(notice);
  });

  // Typing a new code clears the last refusal, so the sheet never shows two red messages.
  U.el.secureInput.addEventListener("input", () => {
    if (state.currentSecureKind === "otp") hide(notice);
  });
  if (U.el.secureBoxes) {
    U.el.secureBoxes.addEventListener("input", () => {
      if (state.currentSecureKind === "otp") hide(notice);
    });
  }

  // A reset, a reopened form or a closed one: the last note no longer applies.
  function clear() {
    hide(note);
  }

  const resetPortal = U.portal.resetPortal;
  U.portal.resetPortal = function () {
    clear();
    return resetPortal.apply(this, arguments);
  };

  U.otpRetry = { update, rejected, resent, onOpen, onClose, clear, isWaiting: () => Boolean(waiting) };
})();
