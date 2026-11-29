/* Single UI translation table for all 10 languages, falling back to English. */
(function () {
  "use strict";

  const LANG_NAMES = {
    en: "English", hi: "हिंदी", kn: "ಕನ್ನಡ", gu: "ગુજરાતી", bn: "বাংলা",
    mr: "मराठी", te: "తెలుగు", ta: "தமிழ்", pa: "ਪੰਜਾਬੀ", ml: "മലയാളം"
  };

  const PROCEED = {
    en: "Proceed in English", hi: "हिंदी में आगे बढ़ें", kn: "ಕನ್ನಡದಲ್ಲಿ ಮುಂದುವರಿಯಿರಿ",
    gu: "ગુજરાતીમાં આગળ વધો", bn: "বাংলায় এগিয়ে যান", mr: "मराठीत पुढे जा",
    te: "తెలుగులో కొనసాగండి", ta: "தமிழில் தொடரவும்", pa: "ਪੰਜਾਬੀ ਵਿੱਚ ਅੱਗੇ ਵਧੋ",
    ml: "മലയാളത്തിൽ തുടരുക"
  };

  const STRINGS = {
    en: {
      appTitle: "Udyam Saathi", portal: "Portal", chat: "Chat", form: "Form",
      aiView: "What the AI sees", welcomeHello: "Namaste!",
      welcomeSub: "Welcome to Udyam Saathi!\nFeel free to ask me about anything related to your business needs.",
      watchDemo: "Watch the demo", llmBanner: "AI key not set. Press Demo to see it work.",
      pressMic: "Press the microphone to speak", typeLabel: "Type", audioLabel: "Audio",
      typePlaceholder: "Type here...", uploadDoc: "Upload document photo",
      newChat: "New conversation", menuFoot: "Free · open source · nothing is saved",
      docSheetTitle: "Which document is this?", cancel: "Cancel", listenAgain: "Listen again",
      pleaseCheck: "Please check", correctBtn: "Correct ✓", confirmedBtn: "✓ Correct",
      secureOtpLabel: "We have sent a 6-digit verification code to:-",
      secureResend: "Request OTP Again", secureOtpResent: "OTP requested again",
      secureTrust: "Goes straight to the form. The AI never sees it.",
      secureFooter: "Nothing is stored. Only used for your form in this session.",
      secureSend: "Send", secureOtpSubmit: "Submit OTP",
      aadhaarTitle: "Enter your Aadhaar number", aadhaarHint: "12 digits (e.g. 2345 6789 1234)",
      aadhaarErr: "Please enter exactly 12 digits", panTitle: "Enter your PAN",
      panHint: "Format: ABCDE1234F (5 letters, 4 digits, 1 letter)",
      panErr: "Enter valid 10-character PAN (ABCDE1234F)",
      bankTitle: "Enter your bank account", bankHint: "9 to 18 digits",
      bankErr: "Enter 9 to 18 digits", otpTitle: "Enter OTP",
      otpHint: "Enter the 6-digit code", otpErr: "Please enter all 6 digits",
      markerAadhaar: "Aadhaar ✓ sent securely", markerPan: "PAN ✓ sent securely",
      markerBank: "Bank account ✓ sent securely", markerOtp: "OTP ✓ sent securely"
    },
    hi: {
      appTitle: "उद्यम साथी", portal: "पोर्टल", chat: "चैट", form: "फ़ॉर्म",
      aiView: "AI को क्या दिखता है", welcomeHello: "नमस्ते!",
      welcomeSub: "उद्यम साथी में आपका स्वागत है!\nअपने व्यवसाय से जुड़े किसी भी सवाल के लिए मुझसे पूछिए।",
      watchDemo: "Demo देखें", llmBanner: "AI कुंजी सेट नहीं है। देखने के लिए Demo दबाइए।",
      pressMic: "बोलने के लिए माइक दबाएं", typeLabel: "लिखें", audioLabel: "ऑडियो",
      typePlaceholder: "यहाँ लिखिए...", uploadDoc: "दस्तावेज़ फ़ोटो अपलोड करें",
      newChat: "नई बातचीत", menuFoot: "मुफ़्त · open source · कुछ भी सेव नहीं होता",
      docSheetTitle: "यह कौन-सा दस्तावेज़ है?", cancel: "रद्द करें", listenAgain: "फिर से सुनें",
      pleaseCheck: "कृपया जाँचें", correctBtn: "सही है ✓", confirmedBtn: "✓ सही है",
      secureOtpLabel: "हमने 6 अंकों का कोड भेजा है:-",
      secureResend: "दोबारा OTP भेजें", secureOtpResent: "दोबारा OTP भेजा गया",
      secureTrust: "सीधे फ़ॉर्म में जाएगा। AI इसे कभी नहीं देखता।",
      secureFooter: "आपका नंबर सिर्फ़ इसी सत्र के लिए रहता है और कहीं सेव नहीं होता।",
      secureSend: "भेजें", secureOtpSubmit: "OTP जमा करें",
      aadhaarTitle: "अपना आधार नंबर डालें", aadhaarHint: "12 अंक (उदा. 2345 6789 1234)",
      aadhaarErr: "कृपया 12 अंकों का आधार नंबर डालें", panTitle: "अपना पैन नंबर डालें",
      panHint: "प्रारूप: ABCDE1234F", panErr: "सही 10-अक्षरों वाला PAN डालें",
      bankTitle: "अपना बैंक खाता नंबर डालें", bankHint: "9 से 18 अंक",
      bankErr: "कृपया 9 से 18 अंकों का खाता नंबर डालें", otpTitle: "OTP डालें",
      otpHint: "6 अंकों का कोड डालें", otpErr: "कृपया सभी 6 अंक डालें",
      markerAadhaar: "आधार ✓ सुरक्षित भेजा", markerPan: "पैन ✓ सुरक्षित भेजा",
      markerBank: "बैंक खाता ✓ सुरक्षित भेजा", markerOtp: "OTP ✓ सुरक्षित भेजा"
    },
    kn: {
      appTitle: "ಉದ್ಯಮ ಸಾಥಿ", portal: "ಪೋರ್ಟಲ್", chat: "ಚಾಟ್", form: "ಫಾರ್ಮ್",
      aiView: "AI ಗೆ ಏನು ಕಾಣಿಸುತ್ತದೆ", welcomeHello: "ನಮಸ್ಕಾರ!",
      welcomeSub: "ಉದ್ಯಮ ಸಾಥಿಗೆ ಸುಸ್ವಾಗತ!\nನಿಮ್ಮ ವ್ಯಾಪಾರಕ್ಕೆ ಸಂಬಂಧಿಸಿದ ಯಾವುದೇ ಪ್ರಶ್ನೆಯನ್ನು ನನಗೆ ಕೇಳಿ.",
      watchDemo: "Demo ನೋಡಿ", llmBanner: "AI ಕೀ ಸೆಟ್ ಆಗಿಲ್ಲ. ಕೆಲಸ ನೋಡಲು Demo ಒತ್ತಿ.",
      pressMic: "ಮಾತನಾಡಲು ಮೈಕ್ ಒತ್ತಿ", typeLabel: "ಟೈಪ್", audioLabel: "ಆಡಿಯೋ",
      typePlaceholder: "ಇಲ್ಲಿ ಟೈಪ್ ಮಾಡಿ...", uploadDoc: "ದಾಖಲೆ ಫೋಟೋ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ",
      newChat: "ಹೊಸ ಮಾತುಕತೆ", menuFoot: "ಉಚಿತ · open source · ಏನನ್ನೂ ಸೇವ್ ಮಾಡುವುದಿಲ್ಲ",
      docSheetTitle: "ಇದು ಯಾವ ದಾಖಲೆ?", cancel: "ರದ್ದುಮಾಡಿ", listenAgain: "ಮತ್ತೆ ಕೇಳಿ",
      pleaseCheck: "ದಯವಿಟ್ಟು ಪರಿಶೀಲಿಸಿ", correctBtn: "ಸರಿ ಇದೆ ✓", confirmedBtn: "✓ ಸರಿ ಇದೆ",
      secureOtpLabel: "ನಾವು 6 ಅಂಕಿಗಳ ಕೋಡ್ ಕಳುಹಿಸಿದ್ದೇವೆ:-",
      secureResend: "ಮತ್ತೆ OTP ಕಳುಹಿಸಿ", secureOtpResent: "ಮತ್ತೆ OTP ಕಳುಹಿಸಲಾಗಿದೆ",
      secureTrust: "ನೇರವಾಗಿ ಫಾರ್ಮ್‌ಗೆ ಹೋಗುತ್ತದೆ. AI ಇದನ್ನು ನೋಡುವುದಿಲ್ಲ.",
      secureFooter: "ಏನನ್ನೂ ಸೇವ್ ಮಾಡುವುದಿಲ್ಲ. ಈ ಸೆಷನ್‌ನಲ್ಲಿ ನಿಮ್ಮ ಫಾರ್ಮ್‌ಗೆ ಮಾತ್ರ ಬಳಸಲಾಗುತ್ತದೆ.",
      secureSend: "ಕಳುಹಿಸಿ", secureOtpSubmit: "OTP ಸಲ್ಲಿಸಿ",
      aadhaarTitle: "ನಿಮ್ಮ ಆಧಾರ್ ಸಂಖ್ಯೆ ಹಾಕಿ", aadhaarHint: "12 ಅಂಕಿಗಳು (ಉದಾ. 2345 6789 1234)",
      aadhaarErr: "ದಯವಿಟ್ಟು 12 ಅಂಕಿಗಳನ್ನು ಹಾಕಿ", panTitle: "ನಿಮ್ಮ PAN ಸಂಖ್ಯೆ ಹಾಕಿ",
      panHint: "ಮಾದರಿ: ABCDE1234F (5 ಅಕ್ಷರ, 4 ಅಂಕಿ, 1 ಅಕ್ಷರ)",
      panErr: "ಸರಿಯಾದ 10 ಅಕ್ಷರಗಳ PAN ಹಾಕಿ (ABCDE1234F)",
      bankTitle: "ನಿಮ್ಮ ಬ್ಯಾಂಕ್ ಖಾತೆ ಸಂಖ್ಯೆ ಹಾಕಿ", bankHint: "9 ರಿಂದ 18 ಅಂಕಿಗಳು",
      bankErr: "9 ರಿಂದ 18 ಅಂಕಿಗಳನ್ನು ಹಾಕಿ", otpTitle: "OTP ಹಾಕಿ",
      otpHint: "6 ಅಂಕಿಗಳ ಕೋಡ್ ಹಾಕಿ", otpErr: "ದಯವಿಟ್ಟು ಎಲ್ಲಾ 6 ಅಂಕಿಗಳನ್ನು ಹಾಕಿ",
      markerAadhaar: "ಆಧಾರ್ ✓ ಸುರಕ್ಷಿತವಾಗಿ ಕಳುಹಿಸಲಾಗಿದೆ", markerPan: "PAN ✓ ಸುರಕ್ಷಿತವಾಗಿ ಕಳುಹಿಸಲಾಗಿದೆ",
      markerBank: "ಬ್ಯಾಂಕ್ ಖಾತೆ ✓ ಸುರಕ್ಷಿತವಾಗಿ ಕಳುಹಿಸಲಾಗಿದೆ", markerOtp: "OTP ✓ ಸುರಕ್ಷಿತವಾಗಿ ಕಳುಹಿಸಲಾಗಿದೆ"
    },
    gu: {
      appTitle: "ઉદ્યમ સાથી", portal: "પોર્ટલ", chat: "ચેટ", form: "ફોર્મ",
      aiView: "AI ને શું દેખાય છે", welcomeHello: "નમસ્તે!",
      welcomeSub: "ઉદ્યમ સાથીમાં આપનું સ્વાગત છે!\nતમારા વ્યવસાયને લગતા કોઈપણ સવાલ માટે મને પૂછો.",
      watchDemo: "Demo જુઓ", llmBanner: "AI કી સેટ નથી. જોવા માટે Demo દબાવો.",
      pressMic: "બોલવા માટે માઇક દબાવો", typeLabel: "લખો", audioLabel: "ઓડિયો",
      typePlaceholder: "અહીં લખો...", uploadDoc: "દસ્તાવેજનો ફોટો અપલોડ કરો",
      newChat: "નવી વાતચીત", menuFoot: "મફત · open source · કંઈ સેવ થતું નથી",
      docSheetTitle: "આ કયો દસ્તાવેજ છે?", cancel: "રદ કરો", listenAgain: "ફરી સાંભળો",
      pleaseCheck: "કૃપા કરીને તપાસો", correctBtn: "સાચું છે ✓", confirmedBtn: "✓ સાચું છે",
      secureOtpLabel: "અમે 6 અંકનો કોડ મોકલ્યો છે:-",
      secureResend: "ફરીથી OTP મોકલો", secureOtpResent: "ફરીથી OTP મોકલ્યો",
      secureTrust: "સીધું ફોર્મમાં જશે. AI આને ક્યારેય જોતું નથી.",
      secureFooter: "કંઈ પણ સેવ થતું નથી. ફક્ત આ સત્રમાં તમારા ફોર્મ માટે વપરાય છે.",
      secureSend: "મોકલો", secureOtpSubmit: "OTP મોકલો",
      aadhaarTitle: "તમારો આધાર નંબર નાખો", aadhaarHint: "12 અંકો (દા.ત. 2345 6789 1234)",
      aadhaarErr: "કૃપા કરીને 12 અંકો નાખો", panTitle: "તમારો PAN નંબર નાખો",
      panHint: "ફોર્મેટ: ABCDE1234F (5 અક્ષર, 4 અંક, 1 અક્ષર)",
      panErr: "સાચો 10-અક્ષરનો PAN નાખો (ABCDE1234F)",
      bankTitle: "તમારો બેંક ખાતા નંબર નાખો", bankHint: "9 થી 18 અંકો",
      bankErr: "9 થી 18 અંકો નાખો", otpTitle: "OTP નાખો",
      otpHint: "6 અંકનો કોડ નાખો", otpErr: "કૃપા કરીને બધા 6 અંકો નાખો",
      markerAadhaar: "આધાર ✓ સુરક્ષિત મોકલ્યો", markerPan: "PAN ✓ સુરક્ષિત મોકલ્યો",
      markerBank: "બેંક ખાતું ✓ સુરક્ષિત મોકલ્યું", markerOtp: "OTP ✓ સુરક્ષિત મોકલ્યો"
    },
    bn: {
      appTitle: "উদ্যম সাথী", portal: "পোর্টাল", chat: "চ্যাট", form: "ফর্ম",
      aiView: "AI কী দেখতে পায়", welcomeHello: "নমস্কার!",
      welcomeSub: "উদ্যম সাথীতে আপনাকে স্বাগতম!\nআপনার ব্যবসা সংক্রান্ত যেকোনো প্রশ্নের জন্য আমাকে জিজ্ঞাসা করুন।",
      watchDemo: "Demo দেখুন", llmBanner: "AI কী সেট করা নেই। দেখতে Demo চাপুন।",
      pressMic: "কথা বলতে মাইক চাপুন", typeLabel: "লিখুন", audioLabel: "অডিও",
      typePlaceholder: "এখানে লিখুন...", uploadDoc: "নথির ছবি আপলোড করুন",
      newChat: "নতুন কথোপকথন", menuFoot: "বিনামূল্যে · open source · কিছুই সেভ হয় না",
      docSheetTitle: "এটি কোন নথি?", cancel: "বাতিল করুন", listenAgain: "আবার শুনুন",
      pleaseCheck: "দয়া করে দেখে নিন", correctBtn: "সঠিক ✓", confirmedBtn: "✓ সঠিক",
      secureOtpLabel: "আমরা ৬ সংখ্যার কোড পাঠিয়েছি:-",
      secureResend: "আবার OTP পাঠান", secureOtpResent: "আবার OTP পাঠানো হয়েছে",
      secureTrust: "সরাসরি ফর্মে যাবে। AI এটি কখনো দেখে না।",
      secureFooter: "কিছুই সেভ হয় না। শুধু এই সেশনে আপনার ফর্মের জন্য ব্যবহৃত হয়।",
      secureSend: "পাঠান", secureOtpSubmit: "OTP জমা দিন",
      aadhaarTitle: "আপনার আধার নম্বর দিন", aadhaarHint: "১২ সংখ্যা (যেমন 2345 6789 1234)",
      aadhaarErr: "দয়া করে ঠিক ১২টি সংখ্যা দিন", panTitle: "আপনার PAN নম্বর দিন",
      panHint: "ফরম্যাট: ABCDE1234F (৫ অক্ষর, ৪ সংখ্যা, ১ অক্ষর)",
      panErr: "সঠিক ১০-অক্ষরের PAN দিন (ABCDE1234F)",
      bankTitle: "আপনার ব্যাংক অ্যাকাউন্ট নম্বর দিন", bankHint: "৯ থেকে ১৮ সংখ্যা",
      bankErr: "৯ থেকে ১৮টি সংখ্যা দিন", otpTitle: "OTP দিন",
      otpHint: "৬ সংখ্যার কোড দিন", otpErr: "দয়া করে সব ৬টি সংখ্যা দিন",
      markerAadhaar: "আধার ✓ সুরক্ষিতভাবে পাঠানো হয়েছে", markerPan: "PAN ✓ সুরক্ষিতভাবে পাঠানো হয়েছে",
      markerBank: "ব্যাংক অ্যাকাউন্ট ✓ সুরক্ষিতভাবে পাঠানো হয়েছে", markerOtp: "OTP ✓ সুরক্ষিতভাবে পাঠানো হয়েছে"
    },
    mr: {
      appTitle: "उद्यम साथी", portal: "पोर्टल", chat: "चॅट", form: "फॉर्म",
      aiView: "AI ला काय दिसते", welcomeHello: "नमस्कार!",
      welcomeSub: "उद्यम साथीमध्ये तुमचे स्वागत आहे!\nतुमच्या व्यवसायाबद्दल काहीही विचारायचे असल्यास मला विचारा.",
      watchDemo: "Demo पहा", llmBanner: "AI की सेट नाही. पाहण्यासाठी Demo दाबा.",
      pressMic: "बोलण्यासाठी माइक दाबा", typeLabel: "लिहा", audioLabel: "ऑडिओ",
      typePlaceholder: "येथे लिहा...", uploadDoc: "कागदपत्राचा फोटो अपलोड करा",
      newChat: "नवीन संवाद", menuFoot: "मोफत · open source · काहीही सेव्ह होत नाही",
      docSheetTitle: "हे कोणते कागदपत्र आहे?", cancel: "रद्द करा", listenAgain: "पुन्हा ऐका",
      pleaseCheck: "कृपया तपासा", correctBtn: "बरोबर आहे ✓", confirmedBtn: "✓ बरोबर आहे",
      secureOtpLabel: "आम्ही 6 अंकी कोड पाठवला आहे:-",
      secureResend: "पुन्हा OTP पाठवा", secureOtpResent: "पुन्हा OTP पाठवला",
      secureTrust: "थेट फॉर्ममध्ये जाईल. AI हे कधीच पाहत नाही.",
      secureFooter: "काहीही सेव्ह होत नाही. फक्त या सत्रात तुमच्या फॉर्मसाठी वापरले जाते.",
      secureSend: "पाठवा", secureOtpSubmit: "OTP सबमिट करा",
      aadhaarTitle: "तुमचा आधार क्रमांक टाका", aadhaarHint: "12 अंक (उदा. 2345 6789 1234)",
      aadhaarErr: "कृपया नेमके 12 अंक टाका", panTitle: "तुमचा PAN क्रमांक टाका",
      panHint: "नमुना: ABCDE1234F (5 अक्षरे, 4 अंक, 1 अक्षर)",
      panErr: "योग्य 10-अक्षरी PAN टाका (ABCDE1234F)",
      bankTitle: "तुमचा बँक खाते क्रमांक टाका", bankHint: "9 ते 18 अंक",
      bankErr: "9 ते 18 अंक टाका", otpTitle: "OTP टाका",
      otpHint: "6 अंकी कोड टाका", otpErr: "कृपया सर्व 6 अंक टाका",
      markerAadhaar: "आधार ✓ सुरक्षित पाठवले", markerPan: "PAN ✓ सुरक्षित पाठवले",
      markerBank: "बँक खाते ✓ सुरक्षित पाठवले", markerOtp: "OTP ✓ सुरक्षित पाठवले"
    },
    te: {
      appTitle: "ఉద్యమ్ సాథి", portal: "పోర్టల్", chat: "చాట్", form: "ఫారమ్",
      aiView: "AI కి ఏమి కనిపిస్తుంది", welcomeHello: "నమస్కారం!",
      welcomeSub: "ఉద్యమ్ సాథికి స్వాగతం!\nమీ వ్యాపారానికి సంబంధించిన ఏ ప్రశ్నైనా నన్ను అడగండి.",
      watchDemo: "Demo చూడండి", llmBanner: "AI కీ సెట్ చేయలేదు. చూడటానికి Demo నొక్కండి.",
      pressMic: "మాట్లాడటానికి మైక్ నొక్కండి", typeLabel: "టైప్", audioLabel: "ఆడియో",
      typePlaceholder: "ఇక్కడ టైప్ చేయండి...", uploadDoc: "పత్రం ఫోటో అప్‌లోడ్ చేయండి",
      newChat: "కొత్త సంభాషణ", menuFoot: "ఉచితం · open source · ఏదీ సేవ్ కాదు",
      docSheetTitle: "ఇది ఏ పత్రం?", cancel: "రద్దు చేయండి", listenAgain: "మళ్ళీ వినండి",
      pleaseCheck: "దయచేసి తనిఖీ చేయండి", correctBtn: "సరైనదే ✓", confirmedBtn: "✓ సరైనదే",
      secureOtpLabel: "మేము 6 అంకెల కోడ్ పంపాము:-",
      secureResend: "మళ్ళీ OTP పంపండి", secureOtpResent: "మళ్ళీ OTP పంపబడింది",
      secureTrust: "నేరుగా ఫారమ్‌లోకి వెళుతుంది. AI దీనిని ఎప్పుడూ చూడదు.",
      secureFooter: "ఏదీ సేవ్ చేయబడదు. ఈ సెషన్‌లో మీ ఫారమ్ కోసం మాత్రమే ఉపయోగించబడుతుంది.",
      secureSend: "పంపండి", secureOtpSubmit: "OTP సమర్పించండి",
      aadhaarTitle: "మీ ఆధార్ నంబర్ నమోదు చేయండి", aadhaarHint: "12 అంకెలు (ఉదా. 2345 6789 1234)",
      aadhaarErr: "దయచేసి సరిగ్గా 12 అంకెలు నమోదు చేయండి", panTitle: "మీ PAN నంబర్ నమోదు చేయండి",
      panHint: "ఫార్మాట్: ABCDE1234F (5 అక్షరాలు, 4 అంకెలు, 1 అక్షరం)",
      panErr: "సరైన 10-అక్షరాల PAN నమోదు చేయండి (ABCDE1234F)",
      bankTitle: "మీ బ్యాంక్ ఖాతా నంబర్ నమోదు చేయండి", bankHint: "9 నుండి 18 అంకెలు",
      bankErr: "9 నుండి 18 అంకెలు నమోదు చేయండి", otpTitle: "OTP నమోదు చేయండి",
      otpHint: "6 అంకెల కోడ్ నమోదు చేయండి", otpErr: "దయచేసి మొత్తం 6 అంకెలు నమోదు చేయండి",
      markerAadhaar: "ఆధార్ ✓ సురక్షితంగా పంపబడింది", markerPan: "PAN ✓ సురక్షితంగా పంపబడింది",
      markerBank: "బ్యాంక్ ఖాతా ✓ సురక్షితంగా పంపబడింది", markerOtp: "OTP ✓ సురక్షితంగా పంపబడింది"
    },
    ta: {
      appTitle: "உத்யம் சாத்தி", portal: "போர்டல்", chat: "அரட்டை", form: "படிவம்",
      aiView: "AI பார்ப்பது என்ன", welcomeHello: "வணக்கம்!",
      welcomeSub: "உத்யம் சாத்திக்கு நல்வரவு!\nஉங்கள் தொழில் தொடர்பான எந்தக் கேள்வியையும் என்னிடம் கேளுங்கள்.",
      watchDemo: "Demo பார்க்கவும்", llmBanner: "AI விசை அமைக்கப்படவில்லை. பார்க்க Demo அழுத்தவும்.",
      pressMic: "பேச மைக்கை அழுத்தவும்", typeLabel: "டைப்", audioLabel: "ஆடியோ",
      typePlaceholder: "இங்கே தட்டச்சு செய்யவும்...", uploadDoc: "ஆவணப் படத்தை பதிவேற்றவும்",
      newChat: "புதிய உரையாடல்", menuFoot: "இலவசம் · open source · எதுவும் சேமிக்கப்படாது",
      docSheetTitle: "இது எந்த ஆவணம்?", cancel: "ரத்து செய்", listenAgain: "மீண்டும் கேளுங்கள்",
      pleaseCheck: "தயவுசெய்து சரிபார்க்கவும்", correctBtn: "சரி ✓", confirmedBtn: "✓ சரி",
      secureOtpLabel: "6 இலக்கக் குறியீட்டை அனுப்பியுள்ளோம்:-",
      secureResend: "மீண்டும் OTP கேட்கவும்", secureOtpResent: "மீண்டும் OTP அனுப்பப்பட்டது",
      secureTrust: "நேரடியாக படிவத்திற்குச் செல்லும். AI இதை ஒருபோதும் பார்க்காது.",
      secureFooter: "எதுவும் சேமிக்கப்படாது. இந்த அமர்வில் உங்கள் படிவத்திற்கு மட்டுமே பயன்படும்.",
      secureSend: "அனுப்பு", secureOtpSubmit: "OTP சமர்ப்பிக்கவும்",
      aadhaarTitle: "உங்கள் ஆதார் எண்ணை உள்ளிடவும்", aadhaarHint: "12 இலக்கங்கள் (எ.கா. 2345 6789 1234)",
      aadhaarErr: "சரியாக 12 இலக்கங்களை உள்ளிடவும்", panTitle: "உங்கள் PAN எண்ணை உள்ளிடவும்",
      panHint: "வடிவம்: ABCDE1234F (5 எழுத்து, 4 எண், 1 எழுத்து)",
      panErr: "சரியான 10-எழுத்து PAN ஐ உள்ளிடவும் (ABCDE1234F)",
      bankTitle: "உங்கள் வங்கிக் கணக்கு எண்ணை உள்ளிடவும்", bankHint: "9 முதல் 18 இலக்கங்கள்",
      bankErr: "9 முதல் 18 இலக்கங்களை உள்ளிடவும்", otpTitle: "OTP உள்ளிடவும்",
      otpHint: "6 இலக்கக் குறியீட்டை உள்ளிடவும்", otpErr: "அனைத்து 6 இலக்கங்களையும் உள்ளிடவும்",
      markerAadhaar: "ஆதார் ✓ பாதுகாப்பாக அனுப்பப்பட்டது", markerPan: "PAN ✓ பாதுகாப்பாக அனுப்பப்பட்டது",
      markerBank: "வங்கிக் கணக்கு ✓ பாதுகாப்பாக அனுப்பப்பட்டது", markerOtp: "OTP ✓ பாதுகாப்பாக அனுப்பப்பட்டது"
    },
    pa: {
      appTitle: "ਉਦਯਮ ਸਾਥੀ", portal: "ਪੋਰਟਲ", chat: "ਚੈਟ", form: "ਫਾਰਮ",
      aiView: "AI ਨੂੰ ਕੀ ਦਿਖਦਾ ਹੈ", welcomeHello: "ਸਤ ਸ੍ਰੀ ਅਕਾਲ!",
      welcomeSub: "ਉਦਯਮ ਸਾਥੀ ਵਿੱਚ ਤੁਹਾਡਾ ਸੁਆਗਤ ਹੈ!\nਆਪਣੇ ਕਾਰੋਬਾਰ ਨਾਲ ਜੁੜਿਆ ਕੋਈ ਵੀ ਸਵਾਲ ਮੈਨੂੰ ਪੁੱਛੋ।",
      watchDemo: "Demo ਦੇਖੋ", llmBanner: "AI ਕੁੰਜੀ ਸੈੱਟ ਨਹੀਂ ਹੈ। ਦੇਖਣ ਲਈ Demo ਦਬਾਓ।",
      pressMic: "ਬੋਲਣ ਲਈ ਮਾਈਕ ਦਬਾਓ", typeLabel: "ਲਿਖੋ", audioLabel: "ਆਡੀਓ",
      typePlaceholder: "ਇੱਥੇ ਲਿਖੋ...", uploadDoc: "ਦਸਤਾਵੇਜ਼ ਦੀ ਫੋਟੋ ਅੱਪਲੋਡ ਕਰੋ",
      newChat: "ਨਵੀਂ ਗੱਲਬਾਤ", menuFoot: "ਮੁਫ਼ਤ · open source · ਕੁਝ ਵੀ ਸੇਵ ਨਹੀਂ ਹੁੰਦਾ",
      docSheetTitle: "ਇਹ ਕਿਹੜਾ ਦਸਤਾਵੇਜ਼ ਹੈ?", cancel: "ਰੱਦ ਕਰੋ", listenAgain: "ਦੁਬਾਰਾ ਸੁਣੋ",
      pleaseCheck: "ਕਿਰਪਾ ਕਰਕੇ ਜਾਂਚ ਕਰੋ", correctBtn: "ਸਹੀ ਹੈ ✓", confirmedBtn: "✓ ਸਹੀ ਹੈ",
      secureOtpLabel: "ਅਸੀਂ 6 ਅੰਕਾਂ ਦਾ ਕੋਡ ਭੇਜਿਆ ਹੈ:-",
      secureResend: "ਦੁਬਾਰਾ OTP ਭੇਜੋ", secureOtpResent: "ਦੁਬਾਰਾ OTP ਭੇਜਿਆ ਗਿਆ",
      secureTrust: "ਸਿੱਧਾ ਫਾਰਮ ਵਿੱਚ ਜਾਵੇਗਾ। AI ਇਸ ਨੂੰ ਕਦੇ ਨਹੀਂ ਦੇਖਦਾ।",
      secureFooter: "ਕੁਝ ਵੀ ਸੇਵ ਨਹੀਂ ਹੁੰਦਾ। ਸਿਰਫ਼ ਇਸ ਸੈਸ਼ਨ ਵਿੱਚ ਤੁਹਾਡੇ ਫਾਰਮ ਲਈ ਵਰਤਿਆ ਜਾਂਦਾ ਹੈ।",
      secureSend: "ਭੇਜੋ", secureOtpSubmit: "OTP ਜਮ੍ਹਾਂ ਕਰੋ",
      aadhaarTitle: "ਆਪਣਾ ਆਧਾਰ ਨੰਬਰ ਪਾਓ", aadhaarHint: "12 ਅੰਕ (ਜਿਵੇਂ 2345 6789 1234)",
      aadhaarErr: "ਕਿਰਪਾ ਕਰਕੇ ਪੂਰੇ 12 ਅੰਕ ਪਾਓ", panTitle: "ਆਪਣਾ PAN ਨੰਬਰ ਪਾਓ",
      panHint: "ਫਾਰਮੈਟ: ABCDE1234F (5 ਅੱਖਰ, 4 ਅੰਕ, 1 ਅੱਖਰ)",
      panErr: "ਸਹੀ 10-ਅੱਖਰਾਂ ਵਾਲਾ PAN ਪਾਓ (ABCDE1234F)",
      bankTitle: "ਆਪਣਾ ਬੈਂਕ ਖਾਤਾ ਨੰਬਰ ਪਾਓ", bankHint: "9 ਤੋਂ 18 ਅੰਕ",
      bankErr: "9 ਤੋਂ 18 ਅੰਕ ਪਾਓ", otpTitle: "OTP ਪਾਓ",
      otpHint: "6 ਅੰਕਾਂ ਦਾ ਕੋਡ ਪਾਓ", otpErr: "ਕਿਰਪਾ ਕਰਕੇ ਸਾਰੇ 6 ਅੰਕ ਪਾਓ",
      markerAadhaar: "ਆਧਾਰ ✓ ਸੁਰੱਖਿਅਤ ਭੇਜਿਆ", markerPan: "PAN ✓ ਸੁਰੱਖਿਅਤ ਭੇਜਿਆ",
      markerBank: "ਬੈਂਕ ਖਾਤਾ ✓ ਸੁਰੱਖਿਅਤ ਭੇਜਿਆ", markerOtp: "OTP ✓ ਸੁਰੱਖਿਅਤ ਭੇਜਿਆ"
    },
    ml: {
      appTitle: "ഉദ്യം സാഥി", portal: "പോർട്ടൽ", chat: "ചാറ്റ്", form: "ഫോം",
      aiView: "AI കാണുന്നത് എന്താണ്", welcomeHello: "നമസ്കാരം!",
      welcomeSub: "ഉദ്യം സാഥിയിലേക്ക് സ്വാഗതം!\nനിങ്ങളുടെ ബിസിനസ്സുമായി ബന്ധപ്പെട്ട ഏതു ചോദ്യവും എന്നോട് ചോദിക്കാം.",
      watchDemo: "Demo കാണുക", llmBanner: "AI കീ സജ്ജമാക്കിയിട്ടില്ല. കാണാൻ Demo അമർത്തുക.",
      pressMic: "സംസാരിക്കാൻ മൈക്ക് അമർത്തുക", typeLabel: "ടൈപ്പ്", audioLabel: "ഓഡിയോ",
      typePlaceholder: "ഇവിടെ ടൈപ്പ് ചെയ്യുക...", uploadDoc: "രേഖയുടെ ഫോട്ടോ അപ്‌ലോഡ് ചെയ്യുക",
      newChat: "പുതിയ സംഭാഷണം", menuFoot: "സൗജന്യം · open source · ഒന്നും സേവ് ചെയ്യുന്നില്ല",
      docSheetTitle: "ഇത് ഏത് രേഖയാണ്?", cancel: "റദ്ദാക്കുക", listenAgain: "വീണ്ടും കേൾക്കുക",
      pleaseCheck: "ദയവായി പരിശോധിക്കുക", correctBtn: "ശരിയാണ് ✓", confirmedBtn: "✓ ശരിയാണ്",
      secureOtpLabel: "ഞങ്ങൾ 6 അക്ക കോഡ് അയച്ചിട്ടുണ്ട്:-",
      secureResend: "വീണ്ടും OTP അയയ്ക്കുക", secureOtpResent: "വീണ്ടും OTP അയച്ചു",
      secureTrust: "നേരിട്ട് ഫോമിലേക്ക് പോകും. AI ഇത് ഒരിക്കലും കാണില്ല.",
      secureFooter: "ഒന്നും സേവ് ചെയ്യുന്നില്ല. ഈ സെഷനിൽ നിങ്ങളുടെ ഫോമിനായി മാത്രം ഉപയോഗിക്കുന്നു.",
      secureSend: "അയയ്ക്കുക", secureOtpSubmit: "OTP സമർപ്പിക്കുക",
      aadhaarTitle: "നിങ്ങളുടെ ആധാർ നമ്പർ നൽകുക", aadhaarHint: "12 അക്കങ്ങൾ (ഉദാ. 2345 6789 1234)",
      aadhaarErr: "ദയവായി 12 അക്കങ്ങൾ നൽകുക", panTitle: "നിങ്ങളുടെ PAN നമ്പർ നൽകുക",
      panHint: "മാതൃക: ABCDE1234F (5 അക്ഷരം, 4 അക്കം, 1 അക്ഷരം)",
      panErr: "ശരിയായ 10-അക്ഷര PAN നൽകുക (ABCDE1234F)",
      bankTitle: "നിങ്ങളുടെ ബാങ്ക് അക്കൗണ്ട് നമ്പർ നൽകുക", bankHint: "9 മുതൽ 18 അക്കങ്ങൾ വരെ",
      bankErr: "9 മുതൽ 18 അക്കങ്ങൾ വരെ നൽകുക", otpTitle: "OTP നൽകുക",
      otpHint: "6 അക്ക കോഡ് നൽകുക", otpErr: "ദയവായി 6 അക്കങ്ങളും നൽകുക",
      markerAadhaar: "ആധാർ ✓ സുരക്ഷിതമായി അയച്ചു", markerPan: "PAN ✓ സുരക്ഷിതമായി അയച്ചു",
      markerBank: "ബാങ്ക് അക്കൗണ്ട് ✓ സുരക്ഷിതമായി അയച്ചു", markerOtp: "OTP ✓ സുരക്ഷിതമായി അയച്ചു"
    }
  };

  function isSupported(code) {
    return typeof code === "string" && Object.prototype.hasOwnProperty.call(LANG_NAMES, code);
  }

  function normalize(code) {
    if (typeof code === "string") {
      const base = code.trim().toLowerCase().split("-")[0];
      if (isSupported(base)) return base;
    }
    return "en";
  }

  function bcp47(code) { return `${normalize(code)}-IN`; }
  function langName(code) { return LANG_NAMES[normalize(code)]; }
  function proceedText(code) { return PROCEED[normalize(code)] || PROCEED.en; }

  function t(key, code) {
    const table = STRINGS[normalize(code)] || STRINGS.en;
    return (Object.prototype.hasOwnProperty.call(table, key) && table[key]) ? table[key] : (STRINGS.en[key] || "");
  }

  window.Udyam = window.Udyam || {};
  window.Udyam.i18n = { LANGS: Object.keys(LANG_NAMES), isSupported, normalize, bcp47, langName, proceedText, t };
})();
