/* UI strings for input boxes, tap options and grouped cards (Phase C), all 10 languages. */
(function () {
  "use strict";

  const S = (window.Udyam = window.Udyam || {}).strings = window.Udyam.strings || {};
  const ADD = {
    en: {
      inputTrust: "Goes to the AI and your form. Nothing is stored.",
      mobileTitle: "Enter your mobile number", mobileHint: "10 digits, starting with 6, 7, 8 or 9",
      mobileErr: "Enter 10 digits starting with 6, 7, 8 or 9",
      pinTitle: "Enter your PIN code", pinHint: "6 digits, like 421301", pinErr: "Enter a 6-digit PIN code",
      emailTitle: "Enter your email", emailHint: "Like name@gmail.com", emailErr: "Check the email, like name@gmail.com",
      ifscTitle: "Enter the IFSC", ifscHint: "11 characters on your passbook or cheque, like SBIN0001624",
      ifscErr: "4 letters, a zero, then 6 letters or digits",
      choose: "Choose", send: "Send", passbookPhoto: "Passbook photo", typeIfsc: "Type IFSC", typeIt: "Type it",
      optYes: "Yes", optNo: "No", optMale: "Male", optFemale: "Female", optOthers: "Others", optExempted: "Exempted",
      secOwner: "About you", secBusiness: "Business details", secAddress: "Address", secMoney: "Money and bank"
    },
    hi: {
      inputTrust: "AI और आपके फ़ॉर्म तक जाएगा। कुछ भी सेव नहीं होता।",
      mobileTitle: "अपना मोबाइल नंबर डालें", mobileHint: "10 अंक, 6, 7, 8 या 9 से शुरू",
      mobileErr: "6, 7, 8 या 9 से शुरू होने वाले 10 अंक डालें",
      pinTitle: "अपना पिन कोड डालें", pinHint: "6 अंक, जैसे 421301", pinErr: "6 अंकों का पिन कोड डालें",
      emailTitle: "अपना ईमेल डालें", emailHint: "जैसे name@gmail.com", emailErr: "ईमेल जाँचें, जैसे name@gmail.com",
      ifscTitle: "IFSC डालें", ifscHint: "पासबुक या चेक पर 11 अक्षर, जैसे SBIN0001624",
      ifscErr: "4 अक्षर, फिर शून्य, फिर 6 अक्षर या अंक",
      choose: "चुनें", send: "भेजें", passbookPhoto: "पासबुक फ़ोटो", typeIfsc: "IFSC लिखें", typeIt: "लिखें",
      optYes: "हाँ", optNo: "नहीं", optMale: "पुरुष", optFemale: "महिला", optOthers: "अन्य", optExempted: "छूट है",
      secOwner: "आपकी जानकारी", secBusiness: "काम की जानकारी", secAddress: "पता", secMoney: "पैसा और बैंक"
    },
    gu: {
      inputTrust: "AI અને તમારા ફોર્મમાં જશે. કંઈ સાચવાતું નથી.",
      mobileTitle: "તમારો મોબાઇલ નંબર લખો", mobileHint: "10 અંક, 6, 7, 8 કે 9 થી શરૂ",
      mobileErr: "6, 7, 8 કે 9 થી શરૂ થતા 10 અંક લખો",
      pinTitle: "તમારો પિન કોડ લખો", pinHint: "6 અંક, જેમ કે 421301", pinErr: "6 અંકનો પિન કોડ લખો",
      emailTitle: "તમારું ઇમેઇલ લખો", emailHint: "જેમ કે name@gmail.com", emailErr: "ઇમેઇલ તપાસો, જેમ કે name@gmail.com",
      ifscTitle: "IFSC લખો", ifscHint: "પાસબુક કે ચેક પર 11 અક્ષર, જેમ કે SBIN0001624",
      ifscErr: "4 અક્ષર, શૂન્ય, પછી 6 અક્ષર કે અંક",
      choose: "પસંદ કરો", send: "મોકલો", passbookPhoto: "પાસબુક ફોટો", typeIfsc: "IFSC લખો", typeIt: "લખો",
      optYes: "હા", optNo: "ના", optMale: "પુરુષ", optFemale: "સ્ત્રી", optOthers: "અન્ય", optExempted: "મુક્તિ છે",
      secOwner: "તમારી માહિતી", secBusiness: "વ્યવસાયની માહિતી", secAddress: "સરનામું", secMoney: "પૈસા અને બેંક"
    },
    bn: {
      inputTrust: "AI আর আপনার ফর্মে যাবে। কিছুই সংরক্ষণ হয় না।",
      mobileTitle: "আপনার মোবাইল নম্বর লিখুন", mobileHint: "10 সংখ্যা, 6, 7, 8 বা 9 দিয়ে শুরু",
      mobileErr: "6, 7, 8 বা 9 দিয়ে শুরু 10 সংখ্যা লিখুন",
      pinTitle: "আপনার পিন কোড লিখুন", pinHint: "6 সংখ্যা, যেমন 421301", pinErr: "6 সংখ্যার পিন কোড লিখুন",
      emailTitle: "আপনার ইমেল লিখুন", emailHint: "যেমন name@gmail.com", emailErr: "ইমেল দেখুন, যেমন name@gmail.com",
      ifscTitle: "IFSC লিখুন", ifscHint: "পাসবই বা চেকে 11 অক্ষর, যেমন SBIN0001624",
      ifscErr: "4 অক্ষর, শূন্য, তারপর 6 অক্ষর বা সংখ্যা",
      choose: "বেছে নিন", send: "পাঠান", passbookPhoto: "পাসবইয়ের ছবি", typeIfsc: "IFSC লিখুন", typeIt: "লিখুন",
      optYes: "হ্যাঁ", optNo: "না", optMale: "পুরুষ", optFemale: "মহিলা", optOthers: "অন্যান্য", optExempted: "ছাড় আছে",
      secOwner: "আপনার তথ্য", secBusiness: "ব্যবসার তথ্য", secAddress: "ঠিকানা", secMoney: "টাকা ও ব্যাংক"
    },
    mr: {
      inputTrust: "AI आणि तुमच्या फॉर्मपर्यंत जाईल. काहीही सेव होत नाही.",
      mobileTitle: "तुमचा मोबाइल नंबर टाका", mobileHint: "10 अंक, 6, 7, 8 किंवा 9 ने सुरू",
      mobileErr: "6, 7, 8 किंवा 9 ने सुरू होणारे 10 अंक टाका",
      pinTitle: "तुमचा पिन कोड टाका", pinHint: "6 अंक, उदा. 421301", pinErr: "6 अंकी पिन कोड टाका",
      emailTitle: "तुमचा ईमेल टाका", emailHint: "उदा. name@gmail.com", emailErr: "ईमेल तपासा, उदा. name@gmail.com",
      ifscTitle: "IFSC टाका", ifscHint: "पासबुक किंवा चेकवरील 11 अक्षरे, उदा. SBIN0001624",
      ifscErr: "4 अक्षरे, शून्य, मग 6 अक्षरे किंवा अंक",
      choose: "निवडा", send: "पाठवा", passbookPhoto: "पासबुक फोटो", typeIfsc: "IFSC लिहा", typeIt: "लिहा",
      optYes: "हो", optNo: "नाही", optMale: "पुरुष", optFemale: "स्त्री", optOthers: "इतर", optExempted: "सूट आहे",
      secOwner: "तुमची माहिती", secBusiness: "व्यवसायाची माहिती", secAddress: "पत्ता", secMoney: "पैसे आणि बँक"
    },
    pa: {
      inputTrust: "AI ਅਤੇ ਤੁਹਾਡੇ ਫਾਰਮ ਤੱਕ ਜਾਵੇਗਾ। ਕੁਝ ਵੀ ਸੇਵ ਨਹੀਂ ਹੁੰਦਾ।",
      mobileTitle: "ਆਪਣਾ ਮੋਬਾਈਲ ਨੰਬਰ ਪਾਓ", mobileHint: "10 ਅੰਕ, 6, 7, 8 ਜਾਂ 9 ਨਾਲ ਸ਼ੁਰੂ",
      mobileErr: "6, 7, 8 ਜਾਂ 9 ਨਾਲ ਸ਼ੁਰੂ ਹੋਣ ਵਾਲੇ 10 ਅੰਕ ਪਾਓ",
      pinTitle: "ਆਪਣਾ ਪਿੰਨ ਕੋਡ ਪਾਓ", pinHint: "6 ਅੰਕ, ਜਿਵੇਂ 421301", pinErr: "6 ਅੰਕਾਂ ਦਾ ਪਿੰਨ ਕੋਡ ਪਾਓ",
      emailTitle: "ਆਪਣੀ ਈਮੇਲ ਪਾਓ", emailHint: "ਜਿਵੇਂ name@gmail.com", emailErr: "ਈਮੇਲ ਜਾਂਚੋ, ਜਿਵੇਂ name@gmail.com",
      ifscTitle: "IFSC ਪਾਓ", ifscHint: "ਪਾਸਬੁੱਕ ਜਾਂ ਚੈੱਕ 'ਤੇ 11 ਅੱਖਰ, ਜਿਵੇਂ SBIN0001624",
      ifscErr: "4 ਅੱਖਰ, ਸਿਫ਼ਰ, ਫਿਰ 6 ਅੱਖਰ ਜਾਂ ਅੰਕ",
      choose: "ਚੁਣੋ", send: "ਭੇਜੋ", passbookPhoto: "ਪਾਸਬੁੱਕ ਫੋਟੋ", typeIfsc: "IFSC ਲਿਖੋ", typeIt: "ਲਿਖੋ",
      optYes: "ਹਾਂ", optNo: "ਨਹੀਂ", optMale: "ਪੁਰਸ਼", optFemale: "ਔਰਤ", optOthers: "ਹੋਰ", optExempted: "ਛੋਟ ਹੈ",
      secOwner: "ਤੁਹਾਡੀ ਜਾਣਕਾਰੀ", secBusiness: "ਕਾਰੋਬਾਰ ਦੀ ਜਾਣਕਾਰੀ", secAddress: "ਪਤਾ", secMoney: "ਪੈਸਾ ਅਤੇ ਬੈਂਕ"
    },
    kn: {
      inputTrust: "AI ಮತ್ತು ನಿಮ್ಮ ಫಾರ್ಮ್‌ಗೆ ಹೋಗುತ್ತದೆ. ಏನೂ ಉಳಿಸಲಾಗುವುದಿಲ್ಲ.",
      mobileTitle: "ನಿಮ್ಮ ಮೊಬೈಲ್ ಸಂಖ್ಯೆ ನಮೂದಿಸಿ", mobileHint: "10 ಅಂಕೆಗಳು, 6, 7, 8 ಅಥವಾ 9 ರಿಂದ ಆರಂಭ",
      mobileErr: "6, 7, 8 ಅಥವಾ 9 ರಿಂದ ಆರಂಭವಾಗುವ 10 ಅಂಕೆಗಳು",
      pinTitle: "ನಿಮ್ಮ ಪಿನ್ ಕೋಡ್ ನಮೂದಿಸಿ", pinHint: "6 ಅಂಕೆಗಳು, ಉದಾ. 421301", pinErr: "6 ಅಂಕೆಯ ಪಿನ್ ಕೋಡ್ ನಮೂದಿಸಿ",
      emailTitle: "ನಿಮ್ಮ ಇಮೇಲ್ ನಮೂದಿಸಿ", emailHint: "ಉದಾ. name@gmail.com", emailErr: "ಇಮೇಲ್ ಪರಿಶೀಲಿಸಿ, ಉದಾ. name@gmail.com",
      ifscTitle: "IFSC ನಮೂದಿಸಿ", ifscHint: "ಪಾಸ್‌ಬುಕ್ ಅಥವಾ ಚೆಕ್‌ನಲ್ಲಿರುವ 11 ಅಕ್ಷರಗಳು, ಉದಾ. SBIN0001624",
      ifscErr: "4 ಅಕ್ಷರ, ಸೊನ್ನೆ, ನಂತರ 6 ಅಕ್ಷರ ಅಥವಾ ಅಂಕೆ",
      choose: "ಆಯ್ಕೆಮಾಡಿ", send: "ಕಳುಹಿಸಿ", passbookPhoto: "ಪಾಸ್‌ಬುಕ್ ಫೋಟೋ", typeIfsc: "IFSC ಬರೆಯಿರಿ", typeIt: "ಬರೆಯಿರಿ",
      optYes: "ಹೌದು", optNo: "ಇಲ್ಲ", optMale: "ಪುರುಷ", optFemale: "ಮಹಿಳೆ", optOthers: "ಇತರೆ", optExempted: "ವಿನಾಯಿತಿ ಇದೆ",
      secOwner: "ನಿಮ್ಮ ಮಾಹಿತಿ", secBusiness: "ವ್ಯಾಪಾರದ ಮಾಹಿತಿ", secAddress: "ವಿಳಾಸ", secMoney: "ಹಣ ಮತ್ತು ಬ್ಯಾಂಕ್"
    },
    te: {
      inputTrust: "AI కి మరియు మీ ఫారమ్‌కి వెళ్తుంది. ఏదీ సేవ్ కాదు.",
      mobileTitle: "మీ మొబైల్ నంబర్ ఇవ్వండి", mobileHint: "10 అంకెలు, 6, 7, 8 లేదా 9 తో మొదలు",
      mobileErr: "6, 7, 8 లేదా 9 తో మొదలయ్యే 10 అంకెలు ఇవ్వండి",
      pinTitle: "మీ పిన్ కోడ్ ఇవ్వండి", pinHint: "6 అంకెలు, ఉదా. 421301", pinErr: "6 అంకెల పిన్ కోడ్ ఇవ్వండి",
      emailTitle: "మీ ఈమెయిల్ ఇవ్వండి", emailHint: "ఉదా. name@gmail.com", emailErr: "ఈమెయిల్ చూడండి, ఉదా. name@gmail.com",
      ifscTitle: "IFSC ఇవ్వండి", ifscHint: "పాస్‌బుక్ లేదా చెక్ పై 11 అక్షరాలు, ఉదా. SBIN0001624",
      ifscErr: "4 అక్షరాలు, సున్నా, తర్వాత 6 అక్షరాలు లేదా అంకెలు",
      choose: "ఎంచుకోండి", send: "పంపండి", passbookPhoto: "పాస్‌బుక్ ఫోటో", typeIfsc: "IFSC రాయండి", typeIt: "రాయండి",
      optYes: "అవును", optNo: "కాదు", optMale: "పురుషుడు", optFemale: "స్త్రీ", optOthers: "ఇతరులు", optExempted: "మినహాయింపు ఉంది",
      secOwner: "మీ వివరాలు", secBusiness: "వ్యాపార వివరాలు", secAddress: "చిరునామా", secMoney: "డబ్బు మరియు బ్యాంక్"
    },
    ta: {
      inputTrust: "AI க்கும் உங்கள் படிவத்துக்கும் செல்லும். எதுவும் சேமிக்கப்படாது.",
      mobileTitle: "உங்கள் மொபைல் எண்ணை உள்ளிடுங்கள்", mobileHint: "10 இலக்கங்கள், 6, 7, 8 அல்லது 9 இல் தொடக்கம்",
      mobileErr: "6, 7, 8 அல்லது 9 இல் தொடங்கும் 10 இலக்கங்கள்",
      pinTitle: "உங்கள் பின் கோடை உள்ளிடுங்கள்", pinHint: "6 இலக்கங்கள், உதா. 421301", pinErr: "6 இலக்க பின் கோடு",
      emailTitle: "உங்கள் மின்னஞ்சல்", emailHint: "உதா. name@gmail.com", emailErr: "மின்னஞ்சலைச் சரிபாருங்கள், உதா. name@gmail.com",
      ifscTitle: "IFSC உள்ளிடுங்கள்", ifscHint: "பாஸ்புக் அல்லது காசோலையில் 11 எழுத்துகள், உதா. SBIN0001624",
      ifscErr: "4 எழுத்துகள், பூஜ்யம், பிறகு 6 எழுத்துகள் அல்லது இலக்கங்கள்",
      choose: "தேர்ந்தெடுங்கள்", send: "அனுப்பு", passbookPhoto: "பாஸ்புக் புகைப்படம்", typeIfsc: "IFSC எழுதுங்கள்",
      typeIt: "எழுதுங்கள்", optYes: "ஆம்", optNo: "இல்லை", optMale: "ஆண்", optFemale: "பெண்", optOthers: "மற்றவை", optExempted: "விலக்கு உண்டு",
      secOwner: "உங்கள் விவரங்கள்", secBusiness: "தொழில் விவரங்கள்", secAddress: "முகவரி", secMoney: "பணம் மற்றும் வங்கி"
    },
    ml: {
      inputTrust: "AI യിലേക്കും നിങ്ങളുടെ ഫോമിലേക്കും പോകും. ഒന്നും സേവ് ചെയ്യില്ല.",
      mobileTitle: "നിങ്ങളുടെ മൊബൈൽ നമ്പർ നൽകുക", mobileHint: "10 അക്കം, 6, 7, 8 അല്ലെങ്കിൽ 9 ൽ തുടങ്ങുന്നു",
      mobileErr: "6, 7, 8 അല്ലെങ്കിൽ 9 ൽ തുടങ്ങുന്ന 10 അക്കം നൽകുക",
      pinTitle: "നിങ്ങളുടെ പിൻ കോഡ് നൽകുക", pinHint: "6 അക്കം, ഉദാ. 421301", pinErr: "6 അക്ക പിൻ കോഡ് നൽകുക",
      emailTitle: "നിങ്ങളുടെ ഇമെയിൽ നൽകുക", emailHint: "ഉദാ. name@gmail.com", emailErr: "ഇമെയിൽ പരിശോധിക്കുക, ഉദാ. name@gmail.com",
      ifscTitle: "IFSC നൽകുക", ifscHint: "പാസ്ബുക്കിലോ ചെക്കിലോ ഉള്ള 11 അക്ഷരം, ഉദാ. SBIN0001624",
      ifscErr: "4 അക്ഷരം, പൂജ്യം, പിന്നെ 6 അക്ഷരം അല്ലെങ്കിൽ അക്കം",
      choose: "തിരഞ്ഞെടുക്കുക", send: "അയയ്ക്കുക", passbookPhoto: "പാസ്ബുക്ക് ഫോട്ടോ", typeIfsc: "IFSC എഴുതുക",
      typeIt: "എഴുതുക", optYes: "അതെ", optNo: "ഇല്ല", optMale: "പുരുഷൻ", optFemale: "സ്ത്രീ", optOthers: "മറ്റുള്ളവർ", optExempted: "ഇളവുണ്ട്",
      secOwner: "നിങ്ങളുടെ വിവരങ്ങൾ", secBusiness: "ബിസിനസ് വിവരങ്ങൾ", secAddress: "വിലാസം", secMoney: "പണവും ബാങ്കും"
    }
  };
  Object.keys(ADD).forEach((code) => {
    S[code] = Object.assign(S[code] || {}, ADD[code]);
  });
})();
