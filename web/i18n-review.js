/* UI strings for the review sheet (review.js), all 10 languages: the chat card that offers it, the sheet itself, and
   the line "Change" puts in the chat box. "Submit" stays in English: it is the word on the form's own button. */
(function () {
  "use strict";

  const S = (window.Udyam = window.Udyam || {}).strings = window.Udyam.strings || {};
  const ADD = {
    en: {
      reviewReady: "Your form is filled",
      reviewReadyText: "The Udyam form is in English. Check every detail here in your language, then press Submit yourself.",
      reviewOpen: "Check my form",
      reviewTitle: "Check your form",
      reviewSub: "The details you gave in this chat, in your language. If you changed something on the form itself, check it there.",
      reviewChange: "Change",
      reviewChangeText: "Change my {field} to ",
      reviewNotReady: "Some details are still being checked.",
      reviewPortalStep: "The form needs one more step before Submit. It is listed under the Submit button.",
      reviewPortalGone: "The form is closed. Open it again, then check here.",
      reviewSubmitNote: "You press Submit on the form yourself. Nothing is submitted before that.",
      reviewLooksRight: "Looks right, go to Submit"
    },
    hi: {
      reviewReady: "आपका फ़ॉर्म भर गया है",
      reviewReadyText: "उद्यम फ़ॉर्म अंग्रेज़ी में है। हर जानकारी यहाँ अपनी भाषा में जाँचिए, फिर Submit ख़ुद दबाइए।",
      reviewOpen: "मेरा फ़ॉर्म जाँचें",
      reviewTitle: "अपना फ़ॉर्म जाँचें",
      reviewSub: "इस चैट में दी गई आपकी जानकारी, आपकी भाषा में। अगर आपने फ़ॉर्म पर ख़ुद कुछ बदला है, तो उसे वहीं जाँचिए।",
      reviewChange: "बदलें",
      reviewChangeText: "{field} बदलना है: ",
      reviewNotReady: "कुछ जानकारी अभी जाँची जा रही है।",
      reviewPortalStep: "Submit से पहले फ़ॉर्म पर एक क़दम बाक़ी है। वह Submit बटन के नीचे लिखा है।",
      reviewPortalGone: "फ़ॉर्म बंद हो गया है। उसे फिर से खोलिए, फिर यहाँ जाँचिए।",
      reviewSubmitNote: "फ़ॉर्म पर Submit आप ख़ुद दबाएँगे। उससे पहले कुछ भी जमा नहीं होता।",
      reviewLooksRight: "सब सही है, Submit पर चलें"
    },
    gu: {
      reviewReady: "તમારું ફોર્મ ભરાઈ ગયું છે",
      reviewReadyText: "ઉદ્યમ ફોર્મ અંગ્રેજીમાં છે. દરેક વિગત અહીં તમારી ભાષામાં તપાસો, પછી Submit જાતે દબાવો.",
      reviewOpen: "મારું ફોર્મ તપાસો",
      reviewTitle: "તમારું ફોર્મ તપાસો",
      reviewSub: "આ ચેટમાં તમે આપેલી વિગતો, તમારી ભાષામાં. જો તમે ફોર્મ પર જાતે કંઈ બદલ્યું હોય, તો તે ત્યાં જ તપાસો.",
      reviewChange: "બદલો",
      reviewChangeText: "{field} બદલવું છે: ",
      reviewNotReady: "કેટલીક વિગતો હજુ તપાસાઈ રહી છે.",
      reviewPortalStep: "Submit પહેલાં ફોર્મ પર એક પગલું બાકી છે. તે Submit બટન નીચે લખેલું છે.",
      reviewPortalGone: "ફોર્મ બંધ થઈ ગયું છે. તેને ફરી ખોલો, પછી અહીં તપાસો.",
      reviewSubmitNote: "ફોર્મ પર Submit તમે જાતે દબાવશો. તે પહેલાં કંઈ જમા થતું નથી.",
      reviewLooksRight: "બધું બરાબર છે, Submit પર જાઓ"
    },
    bn: {
      reviewReady: "আপনার ফর্ম পূরণ হয়ে গেছে",
      reviewReadyText: "উদ্যম ফর্মটি ইংরেজিতে। প্রতিটি তথ্য এখানে আপনার ভাষায় দেখে নিন, তারপর নিজে Submit টিপুন।",
      reviewOpen: "আমার ফর্ম দেখুন",
      reviewTitle: "আপনার ফর্ম দেখে নিন",
      reviewSub: "এই চ্যাটে আপনার দেওয়া তথ্য, আপনার ভাষায়। ফর্মে নিজে কিছু বদলে থাকলে সেটা ফর্মেই দেখে নিন।",
      reviewChange: "বদলান",
      reviewChangeText: "{field} বদলাতে চাই: ",
      reviewNotReady: "কিছু তথ্য এখনও যাচাই হচ্ছে।",
      reviewPortalStep: "Submit-এর আগে ফর্মে আরও একটি ধাপ বাকি। সেটি Submit বোতামের নিচে লেখা আছে।",
      reviewPortalGone: "ফর্মটি বন্ধ হয়ে গেছে। আবার খুলুন, তারপর এখানে দেখে নিন।",
      reviewSubmitNote: "ফর্মে Submit আপনি নিজে টিপবেন। তার আগে কিছুই জমা হয় না।",
      reviewLooksRight: "সব ঠিক আছে, Submit-এ চলুন"
    },
    mr: {
      reviewReady: "तुमचा फॉर्म भरून झाला आहे",
      reviewReadyText: "उद्यम फॉर्म इंग्रजीत आहे. प्रत्येक माहिती इथे तुमच्या भाषेत तपासा, मग Submit स्वतः दाबा.",
      reviewOpen: "माझा फॉर्म तपासा",
      reviewTitle: "तुमचा फॉर्म तपासा",
      reviewSub: "या चॅटमध्ये तुम्ही दिलेली माहिती, तुमच्या भाषेत. फॉर्मवर तुम्ही स्वतः काही बदलले असेल, तर ते तिथेच तपासा.",
      reviewChange: "बदला",
      reviewChangeText: "{field} बदलायचे आहे: ",
      reviewNotReady: "काही माहिती अजून तपासली जात आहे.",
      reviewPortalStep: "Submit आधी फॉर्मवर अजून एक पायरी बाकी आहे. ती Submit बटणाखाली लिहिली आहे.",
      reviewPortalGone: "फॉर्म बंद झाला आहे. तो पुन्हा उघडा, मग इथे तपासा.",
      reviewSubmitNote: "फॉर्मवर Submit तुम्ही स्वतः दाबाल. त्याआधी काहीही जमा होत नाही.",
      reviewLooksRight: "सगळं बरोबर आहे, Submit कडे चला"
    },
    pa: {
      reviewReady: "ਤੁਹਾਡਾ ਫਾਰਮ ਭਰ ਗਿਆ ਹੈ",
      reviewReadyText: "ਉਦਯਮ ਫਾਰਮ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਹੈ। ਹਰ ਜਾਣਕਾਰੀ ਇੱਥੇ ਆਪਣੀ ਭਾਸ਼ਾ ਵਿੱਚ ਜਾਂਚੋ, ਫਿਰ Submit ਆਪ ਦਬਾਓ।",
      reviewOpen: "ਮੇਰਾ ਫਾਰਮ ਜਾਂਚੋ",
      reviewTitle: "ਆਪਣਾ ਫਾਰਮ ਜਾਂਚੋ",
      reviewSub: "ਇਸ ਚੈਟ ਵਿੱਚ ਤੁਹਾਡੀ ਦਿੱਤੀ ਜਾਣਕਾਰੀ, ਤੁਹਾਡੀ ਭਾਸ਼ਾ ਵਿੱਚ। ਜੇ ਤੁਸੀਂ ਫਾਰਮ 'ਤੇ ਆਪ ਕੁਝ ਬਦਲਿਆ ਹੈ, ਤਾਂ ਉਹ ਉੱਥੇ ਹੀ ਜਾਂਚੋ।",
      reviewChange: "ਬਦਲੋ",
      reviewChangeText: "{field} ਬਦਲਣਾ ਹੈ: ",
      reviewNotReady: "ਕੁਝ ਜਾਣਕਾਰੀ ਅਜੇ ਜਾਂਚੀ ਜਾ ਰਹੀ ਹੈ।",
      reviewPortalStep: "Submit ਤੋਂ ਪਹਿਲਾਂ ਫਾਰਮ 'ਤੇ ਇੱਕ ਕਦਮ ਬਾਕੀ ਹੈ। ਉਹ Submit ਬਟਨ ਦੇ ਹੇਠਾਂ ਲਿਖਿਆ ਹੈ।",
      reviewPortalGone: "ਫਾਰਮ ਬੰਦ ਹੋ ਗਿਆ ਹੈ। ਇਸਨੂੰ ਫਿਰ ਖੋਲ੍ਹੋ, ਫਿਰ ਇੱਥੇ ਜਾਂਚੋ।",
      reviewSubmitNote: "ਫਾਰਮ 'ਤੇ Submit ਤੁਸੀਂ ਆਪ ਦਬਾਓਗੇ। ਉਸ ਤੋਂ ਪਹਿਲਾਂ ਕੁਝ ਵੀ ਜਮ੍ਹਾਂ ਨਹੀਂ ਹੁੰਦਾ।",
      reviewLooksRight: "ਸਭ ਠੀਕ ਹੈ, Submit ਵੱਲ ਚੱਲੋ"
    },
    kn: {
      reviewReady: "ನಿಮ್ಮ ಫಾರ್ಮ್ ಭರ್ತಿಯಾಗಿದೆ",
      reviewReadyText: "ಉದ್ಯಮ ಫಾರ್ಮ್ ಇಂಗ್ಲಿಷ್‌ನಲ್ಲಿದೆ. ಪ್ರತಿ ವಿವರವನ್ನು ಇಲ್ಲಿ ನಿಮ್ಮ ಭಾಷೆಯಲ್ಲಿ ಪರಿಶೀಲಿಸಿ, ನಂತರ Submit ಅನ್ನು ನೀವೇ ಒತ್ತಿ.",
      reviewOpen: "ನನ್ನ ಫಾರ್ಮ್ ಪರಿಶೀಲಿಸಿ",
      reviewTitle: "ನಿಮ್ಮ ಫಾರ್ಮ್ ಪರಿಶೀಲಿಸಿ",
      reviewSub: "ಈ ಚಾಟ್‌ನಲ್ಲಿ ನೀವು ನೀಡಿದ ವಿವರಗಳು, ನಿಮ್ಮ ಭಾಷೆಯಲ್ಲಿ. ಫಾರ್ಮ್‌ನಲ್ಲೇ ನೀವು ಏನಾದರೂ ಬದಲಾಯಿಸಿದ್ದರೆ, ಅದನ್ನು ಅಲ್ಲೇ ಪರಿಶೀಲಿಸಿ.",
      reviewChange: "ಬದಲಿಸಿ",
      reviewChangeText: "{field} ಬದಲಾಯಿಸಬೇಕು: ",
      reviewNotReady: "ಕೆಲವು ವಿವರಗಳನ್ನು ಇನ್ನೂ ಪರಿಶೀಲಿಸಲಾಗುತ್ತಿದೆ.",
      reviewPortalStep: "Submit ಮೊದಲು ಫಾರ್ಮ್‌ನಲ್ಲಿ ಇನ್ನೊಂದು ಹಂತ ಬಾಕಿ ಇದೆ. ಅದು Submit ಬಟನ್‌ನ ಕೆಳಗೆ ಬರೆದಿದೆ.",
      reviewPortalGone: "ಫಾರ್ಮ್ ಮುಚ್ಚಿದೆ. ಅದನ್ನು ಮತ್ತೆ ತೆರೆಯಿರಿ, ನಂತರ ಇಲ್ಲಿ ಪರಿಶೀಲಿಸಿ.",
      reviewSubmitNote: "ಫಾರ್ಮ್‌ನಲ್ಲಿ Submit ಅನ್ನು ನೀವೇ ಒತ್ತುತ್ತೀರಿ. ಅದಕ್ಕಿಂತ ಮೊದಲು ಏನೂ ಸಲ್ಲಿಕೆಯಾಗುವುದಿಲ್ಲ.",
      reviewLooksRight: "ಎಲ್ಲವೂ ಸರಿಯಾಗಿದೆ, Submit ಗೆ ಹೋಗಿ"
    },
    te: {
      reviewReady: "మీ ఫారమ్ నిండింది",
      reviewReadyText: "ఉద్యమ్ ఫారమ్ ఇంగ్లీష్‌లో ఉంది. ప్రతి వివరాన్ని ఇక్కడ మీ భాషలో సరిచూసుకోండి, తర్వాత Submit మీరే నొక్కండి.",
      reviewOpen: "నా ఫారమ్ చూడండి",
      reviewTitle: "మీ ఫారమ్ సరిచూసుకోండి",
      reviewSub: "ఈ చాట్‌లో మీరు ఇచ్చిన వివరాలు, మీ భాషలో. ఫారమ్‌లో మీరే ఏదైనా మార్చి ఉంటే, దాన్ని అక్కడే సరిచూసుకోండి.",
      reviewChange: "మార్చండి",
      reviewChangeText: "{field} మార్చాలి: ",
      reviewNotReady: "కొన్ని వివరాలు ఇంకా సరిచూడబడుతున్నాయి.",
      reviewPortalStep: "Submit కి ముందు ఫారమ్‌లో ఇంకో దశ మిగిలి ఉంది. అది Submit బటన్ కింద రాసి ఉంది.",
      reviewPortalGone: "ఫారమ్ మూసుకుపోయింది. దాన్ని మళ్లీ తెరవండి, తర్వాత ఇక్కడ సరిచూసుకోండి.",
      reviewSubmitNote: "ఫారమ్‌లో Submit మీరే నొక్కుతారు. అంతకు ముందు ఏదీ సమర్పించబడదు.",
      reviewLooksRight: "అంతా సరిగ్గా ఉంది, Submit కి వెళ్లండి"
    },
    ta: {
      reviewReady: "உங்கள் படிவம் நிரப்பப்பட்டது",
      reviewReadyText: "உத்யம் படிவம் ஆங்கிலத்தில் உள்ளது. ஒவ்வொரு விவரத்தையும் இங்கே உங்கள் மொழியில் சரிபார்த்து, பிறகு Submit-ஐ நீங்களே அழுத்துங்கள்.",
      reviewOpen: "என் படிவத்தைச் சரிபார்",
      reviewTitle: "உங்கள் படிவத்தைச் சரிபாருங்கள்",
      reviewSub: "இந்த உரையாடலில் நீங்கள் கொடுத்த விவரங்கள், உங்கள் மொழியில். படிவத்திலேயே ஏதாவது மாற்றியிருந்தால், அதை அங்கேயே சரிபாருங்கள்.",
      reviewChange: "மாற்று",
      reviewChangeText: "{field} மாற்ற வேண்டும்: ",
      reviewNotReady: "சில விவரங்கள் இன்னும் சரிபார்க்கப்படுகின்றன.",
      reviewPortalStep: "Submit-க்கு முன் படிவத்தில் இன்னும் ஒரு படி உள்ளது. அது Submit பொத்தானின் கீழே எழுதப்பட்டுள்ளது.",
      reviewPortalGone: "படிவம் மூடப்பட்டுள்ளது. அதை மீண்டும் திறந்து, பிறகு இங்கே சரிபாருங்கள்.",
      reviewSubmitNote: "படிவத்தில் Submit-ஐ நீங்களே அழுத்துவீர்கள். அதற்கு முன் எதுவும் சமர்ப்பிக்கப்படாது.",
      reviewLooksRight: "எல்லாம் சரி, Submit-க்குச் செல்"
    },
    ml: {
      reviewReady: "നിങ്ങളുടെ ഫോം പൂരിപ്പിച്ചു",
      reviewReadyText: "ഉദ്യം ഫോം ഇംഗ്ലീഷിലാണ്. ഓരോ വിവരവും ഇവിടെ നിങ്ങളുടെ ഭാഷയിൽ പരിശോധിക്കുക, എന്നിട്ട് Submit നിങ്ങൾ തന്നെ അമർത്തുക.",
      reviewOpen: "എന്റെ ഫോം പരിശോധിക്കുക",
      reviewTitle: "നിങ്ങളുടെ ഫോം പരിശോധിക്കുക",
      reviewSub: "ഈ ചാറ്റിൽ നിങ്ങൾ നൽകിയ വിവരങ്ങൾ, നിങ്ങളുടെ ഭാഷയിൽ. ഫോമിൽ നിങ്ങൾ തന്നെ എന്തെങ്കിലും മാറ്റിയിട്ടുണ്ടെങ്കിൽ, അത് അവിടെത്തന്നെ പരിശോധിക്കുക.",
      reviewChange: "മാറ്റുക",
      reviewChangeText: "{field} മാറ്റണം: ",
      reviewNotReady: "ചില വിവരങ്ങൾ ഇപ്പോഴും പരിശോധിക്കുന്നു.",
      reviewPortalStep: "Submit-ന് മുമ്പ് ഫോമിൽ ഒരു ഘട്ടം കൂടി ബാക്കിയുണ്ട്. അത് Submit ബട്ടണിന് താഴെ എഴുതിയിട്ടുണ്ട്.",
      reviewPortalGone: "ഫോം അടച്ചു. അത് വീണ്ടും തുറക്കുക, എന്നിട്ട് ഇവിടെ പരിശോധിക്കുക.",
      reviewSubmitNote: "ഫോമിൽ Submit നിങ്ങൾ തന്നെ അമർത്തും. അതിനു മുമ്പ് ഒന്നും സമർപ്പിക്കപ്പെടില്ല.",
      reviewLooksRight: "എല്ലാം ശരിയാണ്, Submit-ലേക്ക് പോകുക"
    }
  };
  Object.keys(ADD).forEach((code) => {
    S[code] = Object.assign(S[code] || {}, ADD[code]);
  });
})();
