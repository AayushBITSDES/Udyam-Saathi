/* The privacy receipt: a card in the chat saying what this conversation sent to the AI and what it kept from it
   (`privacy_receipt`). It follows Submit, and the menu's "Privacy receipt" asks for it at any time. The server
   sends counts only. The secure box is what keeps a value from the AI: the server cannot tell whether the owner
   also typed or said it in the chat, so the card says what the box does and warns against the chat, rather than
   claiming a value was never sent. Strings are here, all 10 languages. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const S = U.strings = U.strings || {};
  const ADD = {
    en: {
      rcptTitle: "Privacy receipt", rcptMessages: "Your messages sent to the AI", rcptHidden: "IDs masked before reaching the AI",
      rcptPhotos: "Photos read (this app kept no copy)", rcptVault: "Kept in the secure box, which never sends them to the AI: {list}",
      rcptVaultNone: "Nothing in the secure box yet.",
      rcptChat: "What you type or say in the chat goes to the AI. Give Aadhaar, PAN and bank account only in the secure box.",
      rcptOtp: "OTPs go only into the portal form, never to the AI.",
      rcptNothing: "This app keeps nothing from this conversation once it ends. The AI, speech and photo-reading services keep data under their own policies, and your own photos stay on your device.",
      kindAadhaar: "Aadhaar", kindPan: "PAN", kindBank: "bank account"
    },
    hi: {
      rcptTitle: "प्राइवेसी रसीद", rcptMessages: "AI को भेजे गए आपके संदेश", rcptHidden: "AI तक पहुँचने से पहले छिपाए गए ID",
      rcptPhotos: "पढ़ी गई फ़ोटो (ऐप ने कोई कॉपी नहीं रखी)", rcptVault: "सुरक्षित बॉक्स में रखे गए, जो इन्हें कभी AI को नहीं भेजता: {list}",
      rcptVaultNone: "सुरक्षित बॉक्स में अभी कुछ नहीं है।",
      rcptChat: "चैट में जो आप लिखते या बोलते हैं, वह AI को जाता है। आधार, पैन और बैंक खाता सिर्फ़ सुरक्षित बॉक्स में डालें।",
      rcptOtp: "OTP सिर्फ़ पोर्टल के फ़ॉर्म में डाला जाता है, AI को कभी नहीं भेजा जाता।",
      rcptNothing: "बातचीत खत्म होने के बाद यह ऐप इसका कुछ भी नहीं रखता। AI, आवाज़ और फ़ोटो पढ़ने वाली सेवाएँ अपनी नीतियों के अनुसार डेटा रखती हैं, और आपकी अपनी फ़ोटो आपके डिवाइस पर ही रहती हैं।",
      kindAadhaar: "आधार", kindPan: "पैन", kindBank: "बैंक खाता"
    },
    gu: {
      rcptTitle: "પ્રાઇવસી રસીદ", rcptMessages: "AI ને મોકલેલા તમારા સંદેશ", rcptHidden: "AI સુધી પહોંચતા પહેલાં છુપાવેલા ID",
      rcptPhotos: "વાંચેલા ફોટા (એપે કોઈ નકલ ન રાખી)", rcptVault: "સુરક્ષિત બોક્સમાં રાખ્યા, જે તેમને ક્યારેય AI ને મોકલતું નથી: {list}",
      rcptVaultNone: "સુરક્ષિત બોક્સમાં હજી કંઈ નથી.",
      rcptChat: "ચેટમાં તમે જે લખો કે બોલો તે AI ને જાય છે. આધાર, પાન અને બેંક ખાતું ફક્ત સુરક્ષિત બોક્સમાં નાખો.",
      rcptOtp: "OTP ફક્ત પોર્ટલના ફોર્મમાં જ નખાય છે, AI ને ક્યારેય મોકલાતો નથી.",
      rcptNothing: "વાતચીત પૂરી થયા પછી આ એપ તેમાંથી કંઈ રાખતી નથી. AI, અવાજ અને ફોટો વાંચતી સેવાઓ પોતાની નીતિ મુજબ ડેટા રાખે છે, અને તમારા પોતાના ફોટા તમારા ડિવાઇસ પર જ રહે છે.",
      kindAadhaar: "આધાર", kindPan: "પાન", kindBank: "બેંક ખાતું"
    },
    bn: {
      rcptTitle: "প্রাইভেসি রসিদ", rcptMessages: "AI-কে পাঠানো আপনার বার্তা", rcptHidden: "AI-তে পৌঁছানোর আগে লুকানো ID",
      rcptPhotos: "পড়া ছবি (অ্যাপ কোনো কপি রাখেনি)", rcptVault: "সুরক্ষিত বাক্সে রাখা, যা এগুলো কখনও AI-কে পাঠায় না: {list}",
      rcptVaultNone: "সুরক্ষিত বাক্সে এখনও কিছু নেই।",
      rcptChat: "চ্যাটে আপনি যা লেখেন বা বলেন, তা AI-এর কাছে যায়। আধার, প্যান আর ব্যাংক অ্যাকাউন্ট শুধু সুরক্ষিত বাক্সে দিন।",
      rcptOtp: "OTP শুধু পোর্টালের ফর্মে দেওয়া হয়, কখনও AI-কে পাঠানো হয় না।",
      rcptNothing: "কথোপকথন শেষ হলে এই অ্যাপ তার কিছুই রাখে না। AI, ভয়েস আর ছবি পড়ার পরিষেবাগুলো নিজেদের নীতি অনুযায়ী ডেটা রাখে, আর আপনার নিজের ছবি আপনার ডিভাইসেই থাকে।",
      kindAadhaar: "আধার", kindPan: "প্যান", kindBank: "ব্যাংক অ্যাকাউন্ট"
    },
    mr: {
      rcptTitle: "प्रायव्हसी पावती", rcptMessages: "AI ला पाठवलेले तुमचे संदेश", rcptHidden: "AI पर्यंत पोहोचण्याआधी लपवलेले ID",
      rcptPhotos: "वाचलेले फोटो (ॲपने कोणतीही प्रत ठेवली नाही)", rcptVault: "सुरक्षित बॉक्समध्ये ठेवले, जो ते कधीही AI ला पाठवत नाही: {list}",
      rcptVaultNone: "सुरक्षित बॉक्समध्ये अजून काही नाही.",
      rcptChat: "चॅटमध्ये तुम्ही जे लिहिता किंवा बोलता ते AI ला जाते. आधार, पॅन आणि बँक खाते फक्त सुरक्षित बॉक्समध्ये टाका.",
      rcptOtp: "OTP फक्त पोर्टलच्या फॉर्ममध्ये टाकला जातो, AI ला कधीही पाठवला जात नाही.",
      rcptNothing: "संभाषण संपल्यावर हे ॲप त्यातले काहीही ठेवत नाही. AI, आवाज आणि फोटो वाचणाऱ्या सेवा त्यांच्या धोरणानुसार डेटा ठेवतात, आणि तुमचे स्वतःचे फोटो तुमच्या डिव्हाइसवरच राहतात.",
      kindAadhaar: "आधार", kindPan: "पॅन", kindBank: "बँक खाते"
    },
    pa: {
      rcptTitle: "ਪ੍ਰਾਈਵੇਸੀ ਰਸੀਦ", rcptMessages: "AI ਨੂੰ ਭੇਜੇ ਤੁਹਾਡੇ ਸੁਨੇਹੇ", rcptHidden: "AI ਤੱਕ ਪਹੁੰਚਣ ਤੋਂ ਪਹਿਲਾਂ ਲੁਕਾਏ ID",
      rcptPhotos: "ਪੜ੍ਹੀਆਂ ਫ਼ੋਟੋਆਂ (ਐਪ ਨੇ ਕੋਈ ਕਾਪੀ ਨਹੀਂ ਰੱਖੀ)", rcptVault: "ਸੁਰੱਖਿਅਤ ਬਾਕਸ ਵਿੱਚ ਰੱਖੇ, ਜੋ ਇਹਨਾਂ ਨੂੰ ਕਦੇ AI ਨੂੰ ਨਹੀਂ ਭੇਜਦਾ: {list}",
      rcptVaultNone: "ਸੁਰੱਖਿਅਤ ਬਾਕਸ ਵਿੱਚ ਹਾਲੇ ਕੁਝ ਨਹੀਂ।",
      rcptChat: "ਚੈਟ ਵਿੱਚ ਜੋ ਤੁਸੀਂ ਲਿਖਦੇ ਜਾਂ ਬੋਲਦੇ ਹੋ, ਉਹ AI ਨੂੰ ਜਾਂਦਾ ਹੈ। ਆਧਾਰ, ਪੈਨ ਅਤੇ ਬੈਂਕ ਖਾਤਾ ਸਿਰਫ਼ ਸੁਰੱਖਿਅਤ ਬਾਕਸ ਵਿੱਚ ਪਾਓ।",
      rcptOtp: "OTP ਸਿਰਫ਼ ਪੋਰਟਲ ਦੇ ਫ਼ਾਰਮ ਵਿੱਚ ਪੈਂਦਾ ਹੈ, AI ਨੂੰ ਕਦੇ ਨਹੀਂ ਭੇਜਿਆ ਜਾਂਦਾ।",
      rcptNothing: "ਗੱਲਬਾਤ ਖ਼ਤਮ ਹੋਣ ਤੋਂ ਬਾਅਦ ਇਹ ਐਪ ਉਸ ਵਿੱਚੋਂ ਕੁਝ ਨਹੀਂ ਰੱਖਦੀ। AI, ਆਵਾਜ਼ ਅਤੇ ਫ਼ੋਟੋ ਪੜ੍ਹਨ ਵਾਲੀਆਂ ਸੇਵਾਵਾਂ ਆਪਣੀਆਂ ਨੀਤੀਆਂ ਮੁਤਾਬਕ ਡਾਟਾ ਰੱਖਦੀਆਂ ਹਨ, ਅਤੇ ਤੁਹਾਡੀਆਂ ਆਪਣੀਆਂ ਫ਼ੋਟੋਆਂ ਤੁਹਾਡੇ ਡਿਵਾਈਸ 'ਤੇ ਹੀ ਰਹਿੰਦੀਆਂ ਹਨ।",
      kindAadhaar: "ਆਧਾਰ", kindPan: "ਪੈਨ", kindBank: "ਬੈਂਕ ਖਾਤਾ"
    },
    kn: {
      rcptTitle: "ಗೌಪ್ಯತೆ ರಸೀದಿ", rcptMessages: "AI ಗೆ ಕಳುಹಿಸಿದ ನಿಮ್ಮ ಸಂದೇಶಗಳು", rcptHidden: "AI ತಲುಪುವ ಮೊದಲು ಮರೆಮಾಡಿದ ID",
      rcptPhotos: "ಓದಿದ ಫೋಟೋಗಳು (ಆ್ಯಪ್ ಯಾವುದೇ ಪ್ರತಿ ಇಟ್ಟುಕೊಂಡಿಲ್ಲ)", rcptVault: "ಸುರಕ್ಷಿತ ಬಾಕ್ಸ್‌ನಲ್ಲಿ ಇಟ್ಟವು, ಅದು ಇವನ್ನು ಎಂದೂ AI ಗೆ ಕಳುಹಿಸುವುದಿಲ್ಲ: {list}",
      rcptVaultNone: "ಸುರಕ್ಷಿತ ಬಾಕ್ಸ್‌ನಲ್ಲಿ ಇನ್ನೂ ಏನೂ ಇಲ್ಲ.",
      rcptChat: "ಚಾಟ್‌ನಲ್ಲಿ ನೀವು ಬರೆಯುವುದು ಅಥವಾ ಹೇಳುವುದು AI ಗೆ ಹೋಗುತ್ತದೆ. ಆಧಾರ್, PAN ಮತ್ತು ಬ್ಯಾಂಕ್ ಖಾತೆಯನ್ನು ಸುರಕ್ಷಿತ ಬಾಕ್ಸ್‌ನಲ್ಲಿ ಮಾತ್ರ ಹಾಕಿ.",
      rcptOtp: "OTP ಪೋರ್ಟಲ್ ಫಾರ್ಮ್‌ನಲ್ಲಿ ಮಾತ್ರ ಹಾಕಲಾಗುತ್ತದೆ, AI ಗೆ ಎಂದೂ ಕಳುಹಿಸುವುದಿಲ್ಲ.",
      rcptNothing: "ಸಂಭಾಷಣೆ ಮುಗಿದ ನಂತರ ಈ ಆ್ಯಪ್ ಅದರಿಂದ ಏನನ್ನೂ ಇಟ್ಟುಕೊಳ್ಳುವುದಿಲ್ಲ. AI, ಧ್ವನಿ ಮತ್ತು ಫೋಟೋ ಓದುವ ಸೇವೆಗಳು ತಮ್ಮ ನೀತಿಗಳ ಪ್ರಕಾರ ಡೇಟಾ ಇಟ್ಟುಕೊಳ್ಳುತ್ತವೆ, ಮತ್ತು ನಿಮ್ಮ ಸ್ವಂತ ಫೋಟೋಗಳು ನಿಮ್ಮ ಸಾಧನದಲ್ಲೇ ಇರುತ್ತವೆ.",
      kindAadhaar: "ಆಧಾರ್", kindPan: "PAN", kindBank: "ಬ್ಯಾಂಕ್ ಖಾತೆ"
    },
    te: {
      rcptTitle: "గోప్యత రసీదు", rcptMessages: "AI కి పంపిన మీ సందేశాలు", rcptHidden: "AI కి చేరకముందే దాచిన ID లు",
      rcptPhotos: "చదివిన ఫోటోలు (యాప్ ఏ కాపీనీ ఉంచలేదు)", rcptVault: "సురక్షిత బాక్స్‌లో ఉంచినవి, అది వీటిని ఎప్పుడూ AI కి పంపదు: {list}",
      rcptVaultNone: "సురక్షిత బాక్స్‌లో ఇంకా ఏమీ లేదు.",
      rcptChat: "చాట్‌లో మీరు రాసేది లేదా చెప్పేది AI కి వెళ్తుంది. ఆధార్, PAN, బ్యాంకు ఖాతా సురక్షిత బాక్స్‌లో మాత్రమే వేయండి.",
      rcptOtp: "OTP పోర్టల్ ఫారమ్‌లో మాత్రమే వేస్తారు, AI కి ఎప్పుడూ పంపరు.",
      rcptNothing: "సంభాషణ ముగిశాక ఈ యాప్ దానిలోంచి ఏదీ ఉంచదు. AI, వాయిస్, ఫోటో చదివే సేవలు తమ విధానాల ప్రకారం డేటా ఉంచుతాయి, మీ సొంత ఫోటోలు మీ పరికరంలోనే ఉంటాయి.",
      kindAadhaar: "ఆధార్", kindPan: "PAN", kindBank: "బ్యాంకు ఖాతా"
    },
    ta: {
      rcptTitle: "தனியுரிமை ரசீது", rcptMessages: "AI க்கு அனுப்பிய உங்கள் செய்திகள்", rcptHidden: "AI ஐ அடையும் முன் மறைத்த ID கள்",
      rcptPhotos: "படித்த புகைப்படங்கள் (ஆப் எந்த நகலையும் வைக்கவில்லை)", rcptVault: "பாதுகாப்புப் பெட்டியில் வைத்தவை, அது இவற்றை ஒருபோதும் AI க்கு அனுப்பாது: {list}",
      rcptVaultNone: "பாதுகாப்புப் பெட்டியில் இன்னும் எதுவும் இல்லை.",
      rcptChat: "அரட்டையில் நீங்கள் எழுதுவதும் பேசுவதும் AI க்குச் செல்லும். ஆதார், PAN, வங்கிக் கணக்கை பாதுகாப்புப் பெட்டியில் மட்டும் இடுங்கள்.",
      rcptOtp: "OTP போர்ட்டல் படிவத்தில் மட்டுமே இடப்படும், AI க்கு ஒருபோதும் அனுப்பப்படாது.",
      rcptNothing: "உரையாடல் முடிந்ததும் இந்த ஆப் அதிலிருந்து எதையும் வைத்துக்கொள்ளாது. AI, குரல், புகைப்படம் படிக்கும் சேவைகள் தங்கள் கொள்கைகளின்படி தரவை வைத்திருக்கும்; உங்கள் சொந்தப் புகைப்படங்கள் உங்கள் சாதனத்திலேயே இருக்கும்.",
      kindAadhaar: "ஆதார்", kindPan: "PAN", kindBank: "வங்கிக் கணக்கு"
    },
    ml: {
      rcptTitle: "സ്വകാര്യതാ രസീത്", rcptMessages: "AI-യിലേക്ക് അയച്ച നിങ്ങളുടെ സന്ദേശങ്ങൾ", rcptHidden: "AI-യിൽ എത്തുംമുമ്പ് മറച്ച ID-കൾ",
      rcptPhotos: "വായിച്ച ഫോട്ടോകൾ (ആപ്പ് ഒരു പകർപ്പും സൂക്ഷിച്ചില്ല)", rcptVault: "സുരക്ഷിത ബോക്സിൽ സൂക്ഷിച്ചവ, അത് ഇവ ഒരിക്കലും AI-യിലേക്ക് അയയ്ക്കില്ല: {list}",
      rcptVaultNone: "സുരക്ഷിത ബോക്സിൽ ഇതുവരെ ഒന്നുമില്ല.",
      rcptChat: "ചാറ്റിൽ നിങ്ങൾ എഴുതുന്നതും പറയുന്നതും AI-യിലേക്ക് പോകും. ആധാർ, PAN, ബാങ്ക് അക്കൗണ്ട് എന്നിവ സുരക്ഷിത ബോക്സിൽ മാത്രം നൽകുക.",
      rcptOtp: "OTP പോർട്ടൽ ഫോമിൽ മാത്രമേ നൽകൂ, AI-യിലേക്ക് ഒരിക്കലും അയയ്ക്കില്ല.",
      rcptNothing: "സംഭാഷണം കഴിഞ്ഞാൽ ഈ ആപ്പ് അതിൽ നിന്ന് ഒന്നും സൂക്ഷിക്കില്ല. AI, ശബ്ദം, ഫോട്ടോ വായിക്കുന്ന സേവനങ്ങൾ അവരുടെ നയങ്ങൾ പ്രകാരം ഡാറ്റ സൂക്ഷിക്കുന്നു; നിങ്ങളുടെ സ്വന്തം ഫോട്ടോകൾ നിങ്ങളുടെ ഉപകരണത്തിൽ തന്നെ തുടരും.",
      kindAadhaar: "ആധാർ", kindPan: "PAN", kindBank: "ബാങ്ക് അക്കൗണ്ട്"
    }
  };
  Object.keys(ADD).forEach((code) => {
    S[code] = Object.assign(S[code] || {}, ADD[code]);
  });

  const KINDS = { aadhaar: "kindAadhaar", pan: "kindPan", bank_account: "kindBank" };

  function count(value) {
    return typeof value === "number" && isFinite(value) && value >= 0 ? String(Math.floor(value)) : "0";
  }

  // The card, in the language on screen when it arrives (like the certificate above it).
  function show(msg) {
    const info = msg && typeof msg === "object" ? msg : {};
    const t = U.tr;
    U.messages.cardRow(t("rcptTitle"), (card) => {
      card.classList.add("receipt-card");
      const list = document.createElement("dl");
      list.className = "readback-list";
      U.messages.tile(list, t("rcptMessages"), count(info.model_messages));
      U.messages.tile(list, t("rcptHidden"), count(info.ids_hidden));
      U.messages.tile(list, t("rcptPhotos"), count(info.photos), true);
      card.appendChild(list);
      const kept = (Array.isArray(info.vault) ? info.vault : []).filter((kind) => KINDS[kind]).map((kind) => t(KINDS[kind]));
      const lines = document.createElement("ul");
      lines.className = "receipt-lines";
      [kept.length ? t("rcptVault").replace("{list}", kept.join(", ")) : t("rcptVaultNone"), t("rcptChat"), t("rcptOtp"),
        t("rcptNothing")]
        .forEach((text) => {
          const item = document.createElement("li");
          item.textContent = text;
          lines.appendChild(item);
        });
      card.appendChild(lines);
    });
    U.messages.scrollTranscript();
  }

  function request() {
    U.ui.closeMenu();
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify({ type: "privacy_receipt" }));
    }
  }

  const btn = document.getElementById("btn-receipt");
  function render() {
    const label = btn && btn.querySelector(".menu-label");
    if (label) label.textContent = U.tr("rcptTitle");
  }
  if (btn) btn.addEventListener("click", request);
  // The menu label follows the owner's language with the rest of the page.
  const view = U.aiView;
  const renderView = view.render;
  view.render = function () {
    renderView();
    render();
  };
  render();

  U.receipt = { show, request };
})();
