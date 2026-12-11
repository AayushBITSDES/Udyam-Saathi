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
      reviewSub: "Every detail on the Udyam form, in your language. The form itself is in English.",
      reviewChange: "Change",
      reviewChangeText: "Change my {field} to ",
      reviewNotReady: "Some details are still being checked.",
      reviewSubmitNote: "You press Submit on the form yourself. Nothing is submitted before that.",
      reviewLooksRight: "Looks right, go to Submit"
    },
    hi: {
      reviewReady: "आपका फ़ॉर्म भर गया है",
      reviewReadyText: "उद्यम फ़ॉर्म अंग्रेज़ी में है। हर जानकारी यहाँ अपनी भाषा में जाँचिए, फिर Submit ख़ुद दबाइए।",
      reviewOpen: "मेरा फ़ॉर्म जाँचें",
      reviewTitle: "अपना फ़ॉर्म जाँचें",
      reviewSub: "उद्यम फ़ॉर्म की हर जानकारी, आपकी भाषा में। फ़ॉर्म ख़ुद अंग्रेज़ी में है।",
      reviewChange: "बदलें",
      reviewChangeText: "{field} बदलना है: ",
      reviewNotReady: "कुछ जानकारी अभी जाँची जा रही है।",
      reviewSubmitNote: "फ़ॉर्म पर Submit आप ख़ुद दबाएँगे। उससे पहले कुछ भी जमा नहीं होता।",
      reviewLooksRight: "सब सही है, Submit पर चलें"
    },
    gu: {
      reviewReady: "તમારું ફોર્મ ભરાઈ ગયું છે",
      reviewReadyText: "ઉદ્યમ ફોર્મ અંગ્રેજીમાં છે. દરેક વિગત અહીં તમારી ભાષામાં તપાસો, પછી Submit જાતે દબાવો.",
      reviewOpen: "મારું ફોર્મ તપાસો",
      reviewTitle: "તમારું ફોર્મ તપાસો",
      reviewSub: "ઉદ્યમ ફોર્મની દરેક વિગત, તમારી ભાષામાં. ફોર્મ પોતે અંગ્રેજીમાં છે.",
      reviewChange: "બદલો",
      reviewChangeText: "{field} બદલવું છે: ",
      reviewNotReady: "કેટલીક વિગતો હજુ તપાસાઈ રહી છે.",
      reviewSubmitNote: "ફોર્મ પર Submit તમે જાતે દબાવશો. તે પહેલાં કંઈ જમા થતું નથી.",
      reviewLooksRight: "બધું બરાબર છે, Submit પર જાઓ"
    },
    bn: {
      reviewReady: "আপনার ফর্ম পূরণ হয়ে গেছে",
      reviewReadyText: "উদ্যম ফর্মটি ইংরেজিতে। প্রতিটি তথ্য এখানে আপনার ভাষায় দেখে নিন, তারপর নিজে Submit টিপুন।",
      reviewOpen: "আমার ফর্ম দেখুন",
      reviewTitle: "আপনার ফর্ম দেখে নিন",
      reviewSub: "উদ্যম ফর্মের প্রতিটি তথ্য, আপনার ভাষায়। ফর্মটি নিজে ইংরেজিতে।",
      reviewChange: "বদলান",
      reviewChangeText: "{field} বদলাতে চাই: ",
      reviewNotReady: "কিছু তথ্য এখনও যাচাই হচ্ছে।",
      reviewSubmitNote: "ফর্মে Submit আপনি নিজে টিপবেন। তার আগে কিছুই জমা হয় না।",
      reviewLooksRight: "সব ঠিক আছে, Submit-এ চলুন"
    },
    mr: {
      reviewReady: "तुमचा फॉर्म भरून झाला आहे",
      reviewReadyText: "उद्यम फॉर्म इंग्रजीत आहे. प्रत्येक माहिती इथे तुमच्या भाषेत तपासा, मग Submit स्वतः दाबा.",
      reviewOpen: "माझा फॉर्म तपासा",
      reviewTitle: "तुमचा फॉर्म तपासा",
      reviewSub: "उद्यम फॉर्मवरील प्रत्येक माहिती, तुमच्या भाषेत. फॉर्म स्वतः इंग्रजीत आहे.",
      reviewChange: "बदला",
      reviewChangeText: "{field} बदलायचे आहे: ",
      reviewNotReady: "काही माहिती अजून तपासली जात आहे.",
      reviewSubmitNote: "फॉर्मवर Submit तुम्ही स्वतः दाबाल. त्याआधी काहीही जमा होत नाही.",
      reviewLooksRight: "सगळं बरोबर आहे, Submit कडे चला"
    },
    pa: {
      reviewReady: "ਤੁਹਾਡਾ ਫਾਰਮ ਭਰ ਗਿਆ ਹੈ",
      reviewReadyText: "ਉਦਯਮ ਫਾਰਮ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਹੈ। ਹਰ ਜਾਣਕਾਰੀ ਇੱਥੇ ਆਪਣੀ ਭਾਸ਼ਾ ਵਿੱਚ ਜਾਂਚੋ, ਫਿਰ Submit ਆਪ ਦਬਾਓ।",
      reviewOpen: "ਮੇਰਾ ਫਾਰਮ ਜਾਂਚੋ",
      reviewTitle: "ਆਪਣਾ ਫਾਰਮ ਜਾਂਚੋ",
      reviewSub: "ਉਦਯਮ ਫਾਰਮ ਦੀ ਹਰ ਜਾਣਕਾਰੀ, ਤੁਹਾਡੀ ਭਾਸ਼ਾ ਵਿੱਚ। ਫਾਰਮ ਆਪ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਹੈ।",
      reviewChange: "ਬਦਲੋ",
      reviewChangeText: "{field} ਬਦਲਣਾ ਹੈ: ",
      reviewNotReady: "ਕੁਝ ਜਾਣਕਾਰੀ ਅਜੇ ਜਾਂਚੀ ਜਾ ਰਹੀ ਹੈ।",
      reviewSubmitNote: "ਫਾਰਮ 'ਤੇ Submit ਤੁਸੀਂ ਆਪ ਦਬਾਓਗੇ। ਉਸ ਤੋਂ ਪਹਿਲਾਂ ਕੁਝ ਵੀ ਜਮ੍ਹਾਂ ਨਹੀਂ ਹੁੰਦਾ।",
      reviewLooksRight: "ਸਭ ਠੀਕ ਹੈ, Submit ਵੱਲ ਚੱਲੋ"
    },
    kn: {
      reviewReady: "ನಿಮ್ಮ ಫಾರ್ಮ್ ಭರ್ತಿಯಾಗಿದೆ",
      reviewReadyText: "ಉದ್ಯಮ ಫಾರ್ಮ್ ಇಂಗ್ಲಿಷ್‌ನಲ್ಲಿದೆ. ಪ್ರತಿ ವಿವರವನ್ನು ಇಲ್ಲಿ ನಿಮ್ಮ ಭಾಷೆಯಲ್ಲಿ ಪರಿಶೀಲಿಸಿ, ನಂತರ Submit ಅನ್ನು ನೀವೇ ಒತ್ತಿ.",
      reviewOpen: "ನನ್ನ ಫಾರ್ಮ್ ಪರಿಶೀಲಿಸಿ",
      reviewTitle: "ನಿಮ್ಮ ಫಾರ್ಮ್ ಪರಿಶೀಲಿಸಿ",
      reviewSub: "ಉದ್ಯಮ ಫಾರ್ಮ್‌ನ ಪ್ರತಿ ವಿವರ, ನಿಮ್ಮ ಭಾಷೆಯಲ್ಲಿ. ಫಾರ್ಮ್ ಸ್ವತಃ ಇಂಗ್ಲಿಷ್‌ನಲ್ಲಿದೆ.",
      reviewChange: "ಬದಲಿಸಿ",
      reviewChangeText: "{field} ಬದಲಾಯಿಸಬೇಕು: ",
      reviewNotReady: "ಕೆಲವು ವಿವರಗಳನ್ನು ಇನ್ನೂ ಪರಿಶೀಲಿಸಲಾಗುತ್ತಿದೆ.",
      reviewSubmitNote: "ಫಾರ್ಮ್‌ನಲ್ಲಿ Submit ಅನ್ನು ನೀವೇ ಒತ್ತುತ್ತೀರಿ. ಅದಕ್ಕಿಂತ ಮೊದಲು ಏನೂ ಸಲ್ಲಿಕೆಯಾಗುವುದಿಲ್ಲ.",
      reviewLooksRight: "ಎಲ್ಲವೂ ಸರಿಯಾಗಿದೆ, Submit ಗೆ ಹೋಗಿ"
    },
    te: {
      reviewReady: "మీ ఫారమ్ నిండింది",
      reviewReadyText: "ఉద్యమ్ ఫారమ్ ఇంగ్లీష్‌లో ఉంది. ప్రతి వివరాన్ని ఇక్కడ మీ భాషలో సరిచూసుకోండి, తర్వాత Submit మీరే నొక్కండి.",
      reviewOpen: "నా ఫారమ్ చూడండి",
      reviewTitle: "మీ ఫారమ్ సరిచూసుకోండి",
      reviewSub: "ఉద్యమ్ ఫారమ్‌లోని ప్రతి వివరం, మీ భాషలో. ఫారమ్ మాత్రం ఇంగ్లీష్‌లో ఉంది.",
      reviewChange: "మార్చండి",
      reviewChangeText: "{field} మార్చాలి: ",
      reviewNotReady: "కొన్ని వివరాలు ఇంకా సరిచూడబడుతున్నాయి.",
      reviewSubmitNote: "ఫారమ్‌లో Submit మీరే నొక్కుతారు. అంతకు ముందు ఏదీ సమర్పించబడదు.",
      reviewLooksRight: "అంతా సరిగ్గా ఉంది, Submit కి వెళ్లండి"
    },
    ta: {
      reviewReady: "உங்கள் படிவம் நிரப்பப்பட்டது",
      reviewReadyText: "உத்யம் படிவம் ஆங்கிலத்தில் உள்ளது. ஒவ்வொரு விவரத்தையும் இங்கே உங்கள் மொழியில் சரிபார்த்து, பிறகு Submit-ஐ நீங்களே அழுத்துங்கள்.",
      reviewOpen: "என் படிவத்தைச் சரிபார்",
      reviewTitle: "உங்கள் படிவத்தைச் சரிபாருங்கள்",
      reviewSub: "உத்யம் படிவத்தின் ஒவ்வொரு விவரமும், உங்கள் மொழியில். படிவம் ஆங்கிலத்தில் உள்ளது.",
      reviewChange: "மாற்று",
      reviewChangeText: "{field} மாற்ற வேண்டும்: ",
      reviewNotReady: "சில விவரங்கள் இன்னும் சரிபார்க்கப்படுகின்றன.",
      reviewSubmitNote: "படிவத்தில் Submit-ஐ நீங்களே அழுத்துவீர்கள். அதற்கு முன் எதுவும் சமர்ப்பிக்கப்படாது.",
      reviewLooksRight: "எல்லாம் சரி, Submit-க்குச் செல்"
    },
    ml: {
      reviewReady: "നിങ്ങളുടെ ഫോം പൂരിപ്പിച്ചു",
      reviewReadyText: "ഉദ്യം ഫോം ഇംഗ്ലീഷിലാണ്. ഓരോ വിവരവും ഇവിടെ നിങ്ങളുടെ ഭാഷയിൽ പരിശോധിക്കുക, എന്നിട്ട് Submit നിങ്ങൾ തന്നെ അമർത്തുക.",
      reviewOpen: "എന്റെ ഫോം പരിശോധിക്കുക",
      reviewTitle: "നിങ്ങളുടെ ഫോം പരിശോധിക്കുക",
      reviewSub: "ഉദ്യം ഫോമിലെ ഓരോ വിവരവും, നിങ്ങളുടെ ഭാഷയിൽ. ഫോം ഇംഗ്ലീഷിലാണ്.",
      reviewChange: "മാറ്റുക",
      reviewChangeText: "{field} മാറ്റണം: ",
      reviewNotReady: "ചില വിവരങ്ങൾ ഇപ്പോഴും പരിശോധിക്കുന്നു.",
      reviewSubmitNote: "ഫോമിൽ Submit നിങ്ങൾ തന്നെ അമർത്തും. അതിനു മുമ്പ് ഒന്നും സമർപ്പിക്കപ്പെടില്ല.",
      reviewLooksRight: "എല്ലാം ശരിയാണ്, Submit-ലേക്ക് പോകുക"
    }
  };
  Object.keys(ADD).forEach((code) => {
    S[code] = Object.assign(S[code] || {}, ADD[code]);
  });
})();
