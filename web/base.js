/* What every other script uses: feature strings (input boxes, the AI panel, hands-free), t(key), and the shared session state and DOM refs. */

/* UI strings for input boxes, tap options and grouped cards (Phase C), all 10 languages. */
(function () {
  "use strict";

  const S = (window.Udyam = window.Udyam || {}).strings = window.Udyam.strings || {};
  const ADD = {
    en: {
      photoHint: "We read it for you. The number stays hidden from the AI.",
      orWord: "or", readingPhoto: "Reading the photo", photoRead: "Photo read",
      photoFailed: "Couldn't read the photo", tryAgain: "Try again", photoFormat: "Send a JPG or PNG photo",
      aadhaarPhoto: "Aadhaar photo", panPhoto: "PAN photo",
      inputTrust: "Goes to the AI and your form. Nothing is stored.",
      inputSecureErr: "That's a secure number. Type it in the secure box, not here.",
      mobileTitle: "Enter your mobile number", mobileHint: "10 digits, starting with 6, 7, 8 or 9",
      mobileErr: "Enter 10 digits starting with 6, 7, 8 or 9",
      pinTitle: "Enter your PIN code", pinHint: "6 digits, like 421301", pinErr: "Enter a 6-digit PIN code",
      emailTitle: "Enter your email", emailHint: "Like name@gmail.com", emailErr: "Check the email, like name@gmail.com",
      ifscTitle: "Enter the IFSC", ifscHint: "11 characters on your passbook or cheque, like SBIN0001624",
      ifscErr: "4 letters, a zero, then 6 letters or digits",
      choose: "Choose", send: "Send", passbookPhoto: "Passbook or cheque photo", typeIfsc: "Type IFSC", typeIt: "Type it",
      optYes: "Yes", optNo: "No", optMale: "Male", optFemale: "Female", optOthers: "Others", optExempted: "Exempted",
      secOwner: "About you", secBusiness: "Business details", secAddress: "Address", secPlant: "Work address", secMoney: "Money and bank"
    },
    hi: {
      photoHint: "हम इसे पढ़ लेंगे। नंबर AI से छिपा रहता है।",
      orWord: "या", readingPhoto: "फ़ोटो पढ़ी जा रही है", photoRead: "फ़ोटो पढ़ ली",
      photoFailed: "फ़ोटो पढ़ी नहीं जा सकी", tryAgain: "फिर से भेजें", photoFormat: "JPG या PNG फ़ोटो भेजें",
      aadhaarPhoto: "आधार की फ़ोटो", panPhoto: "पैन की फ़ोटो",
      inputTrust: "AI और आपके फ़ॉर्म तक जाएगा। कुछ भी सेव नहीं होता।",
      inputSecureErr: "यह सुरक्षित बॉक्स का नंबर लगता है। इसे सुरक्षित बॉक्स में ही डालें, यहाँ नहीं।",
      mobileTitle: "अपना मोबाइल नंबर डालें", mobileHint: "10 अंक, 6, 7, 8 या 9 से शुरू",
      mobileErr: "6, 7, 8 या 9 से शुरू होने वाले 10 अंक डालें",
      pinTitle: "अपना पिन कोड डालें", pinHint: "6 अंक, जैसे 421301", pinErr: "6 अंकों का पिन कोड डालें",
      emailTitle: "अपना ईमेल डालें", emailHint: "जैसे name@gmail.com", emailErr: "ईमेल जाँचें, जैसे name@gmail.com",
      ifscTitle: "IFSC डालें", ifscHint: "पासबुक या चेक पर 11 अक्षर, जैसे SBIN0001624",
      ifscErr: "4 अक्षर, फिर शून्य, फिर 6 अक्षर या अंक",
      choose: "चुनें", send: "भेजें", passbookPhoto: "पासबुक या cheque फ़ोटो", typeIfsc: "IFSC लिखें", typeIt: "लिखें",
      optYes: "हाँ", optNo: "नहीं", optMale: "पुरुष", optFemale: "महिला", optOthers: "अन्य", optExempted: "छूट है",
      secOwner: "आपकी जानकारी", secBusiness: "काम की जानकारी", secAddress: "पता", secPlant: "काम की जगह का पता", secMoney: "पैसा और बैंक"
    },
    gu: {
      photoHint: "અમે તે વાંચી લઈશું. નંબર AI થી છુપાયેલો રહે છે.",
      orWord: "અથવા", readingPhoto: "ફોટો વંચાઈ રહ્યો છે", photoRead: "ફોટો વાંચી લીધો",
      photoFailed: "ફોટો વાંચી શકાયો નહીં", tryAgain: "ફરી મોકલો", photoFormat: "JPG અથવા PNG ફોટો મોકલો",
      aadhaarPhoto: "આધારનો ફોટો", panPhoto: "પાનનો ફોટો",
      inputTrust: "AI અને તમારા ફોર્મમાં જશે. કંઈ સાચવાતું નથી.",
      inputSecureErr: "આ સુરક્ષિત બોક્સનો નંબર લાગે છે. તેને સુરક્ષિત બોક્સમાં જ ભરો, અહીં નહીં.",
      mobileTitle: "તમારો મોબાઇલ નંબર લખો", mobileHint: "10 અંક, 6, 7, 8 કે 9 થી શરૂ",
      mobileErr: "6, 7, 8 કે 9 થી શરૂ થતા 10 અંક લખો",
      pinTitle: "તમારો પિન કોડ લખો", pinHint: "6 અંક, જેમ કે 421301", pinErr: "6 અંકનો પિન કોડ લખો",
      emailTitle: "તમારું ઇમેઇલ લખો", emailHint: "જેમ કે name@gmail.com", emailErr: "ઇમેઇલ તપાસો, જેમ કે name@gmail.com",
      ifscTitle: "IFSC લખો", ifscHint: "પાસબુક કે ચેક પર 11 અક્ષર, જેમ કે SBIN0001624",
      ifscErr: "4 અક્ષર, શૂન્ય, પછી 6 અક્ષર કે અંક",
      choose: "પસંદ કરો", send: "મોકલો", passbookPhoto: "પાસબુક ફોટો", typeIfsc: "IFSC લખો", typeIt: "લખો",
      optYes: "હા", optNo: "ના", optMale: "પુરુષ", optFemale: "સ્ત્રી", optOthers: "અન્ય", optExempted: "મુક્તિ છે",
      secOwner: "તમારી માહિતી", secBusiness: "વ્યવસાયની માહિતી", secAddress: "સરનામું", secPlant: "કામના સ્થળનું સરનામું", secMoney: "પૈસા અને બેંક"
    },
    bn: {
      photoHint: "আমরা এটা পড়ে নেব। নম্বরটি AI থেকে লুকানো থাকে।",
      orWord: "অথবা", readingPhoto: "ছবি পড়া হচ্ছে", photoRead: "ছবি পড়া হয়েছে",
      photoFailed: "ছবিটি পড়া যায়নি", tryAgain: "আবার পাঠান", photoFormat: "JPG বা PNG ছবি পাঠান",
      aadhaarPhoto: "আধারের ছবি", panPhoto: "প্যানের ছবি",
      inputTrust: "AI আর আপনার ফর্মে যাবে। কিছুই সংরক্ষণ হয় না।",
      inputSecureErr: "এটি সুরক্ষিত বাক্সের নম্বর বলে মনে হচ্ছে। এটি সুরক্ষিত বাক্সেই দিন, এখানে নয়।",
      mobileTitle: "আপনার মোবাইল নম্বর লিখুন", mobileHint: "10 সংখ্যা, 6, 7, 8 বা 9 দিয়ে শুরু",
      mobileErr: "6, 7, 8 বা 9 দিয়ে শুরু 10 সংখ্যা লিখুন",
      pinTitle: "আপনার পিন কোড লিখুন", pinHint: "6 সংখ্যা, যেমন 421301", pinErr: "6 সংখ্যার পিন কোড লিখুন",
      emailTitle: "আপনার ইমেল লিখুন", emailHint: "যেমন name@gmail.com", emailErr: "ইমেল দেখুন, যেমন name@gmail.com",
      ifscTitle: "IFSC লিখুন", ifscHint: "পাসবই বা চেকে 11 অক্ষর, যেমন SBIN0001624",
      ifscErr: "4 অক্ষর, শূন্য, তারপর 6 অক্ষর বা সংখ্যা",
      choose: "বেছে নিন", send: "পাঠান", passbookPhoto: "পাসবইয়ের ছবি", typeIfsc: "IFSC লিখুন", typeIt: "লিখুন",
      optYes: "হ্যাঁ", optNo: "না", optMale: "পুরুষ", optFemale: "মহিলা", optOthers: "অন্যান্য", optExempted: "ছাড় আছে",
      secOwner: "আপনার তথ্য", secBusiness: "ব্যবসার তথ্য", secAddress: "ঠিকানা", secPlant: "কাজের জায়গার ঠিকানা", secMoney: "টাকা ও ব্যাংক"
    },
    mr: {
      photoHint: "आम्ही ते वाचून घेऊ. नंबर AI पासून लपवलेला राहतो.",
      orWord: "किंवा", readingPhoto: "फोटो वाचला जात आहे", photoRead: "फोटो वाचला",
      photoFailed: "फोटो वाचता आला नाही", tryAgain: "पुन्हा पाठवा", photoFormat: "JPG किंवा PNG फोटो पाठवा",
      aadhaarPhoto: "आधारचा फोटो", panPhoto: "पॅनचा फोटो",
      inputTrust: "AI आणि तुमच्या फॉर्मपर्यंत जाईल. काहीही सेव होत नाही.",
      inputSecureErr: "हा सुरक्षित बॉक्समधील क्रमांक वाटतो. तो सुरक्षित बॉक्समध्येच टाका, इथे नाही.",
      mobileTitle: "तुमचा मोबाइल नंबर टाका", mobileHint: "10 अंक, 6, 7, 8 किंवा 9 ने सुरू",
      mobileErr: "6, 7, 8 किंवा 9 ने सुरू होणारे 10 अंक टाका",
      pinTitle: "तुमचा पिन कोड टाका", pinHint: "6 अंक, उदा. 421301", pinErr: "6 अंकी पिन कोड टाका",
      emailTitle: "तुमचा ईमेल टाका", emailHint: "उदा. name@gmail.com", emailErr: "ईमेल तपासा, उदा. name@gmail.com",
      ifscTitle: "IFSC टाका", ifscHint: "पासबुक किंवा चेकवरील 11 अक्षरे, उदा. SBIN0001624",
      ifscErr: "4 अक्षरे, शून्य, मग 6 अक्षरे किंवा अंक",
      choose: "निवडा", send: "पाठवा", passbookPhoto: "पासबुक फोटो", typeIfsc: "IFSC लिहा", typeIt: "लिहा",
      optYes: "हो", optNo: "नाही", optMale: "पुरुष", optFemale: "स्त्री", optOthers: "इतर", optExempted: "सूट आहे",
      secOwner: "तुमची माहिती", secBusiness: "व्यवसायाची माहिती", secAddress: "पत्ता", secPlant: "कामाच्या ठिकाणचा पत्ता", secMoney: "पैसे आणि बँक"
    },
    pa: {
      photoHint: "ਅਸੀਂ ਇਸਨੂੰ ਪੜ੍ਹ ਲਵਾਂਗੇ। ਨੰਬਰ AI ਤੋਂ ਲੁਕਿਆ ਰਹਿੰਦਾ ਹੈ।",
      orWord: "ਜਾਂ", readingPhoto: "ਫੋਟੋ ਪੜ੍ਹੀ ਜਾ ਰਹੀ ਹੈ", photoRead: "ਫੋਟੋ ਪੜ੍ਹ ਲਈ",
      photoFailed: "ਫੋਟੋ ਪੜ੍ਹੀ ਨਹੀਂ ਜਾ ਸਕੀ", tryAgain: "ਦੁਬਾਰਾ ਭੇਜੋ", photoFormat: "JPG ਜਾਂ PNG ਫੋਟੋ ਭੇਜੋ",
      aadhaarPhoto: "ਆਧਾਰ ਦੀ ਫੋਟੋ", panPhoto: "ਪੈਨ ਦੀ ਫੋਟੋ",
      inputTrust: "AI ਅਤੇ ਤੁਹਾਡੇ ਫਾਰਮ ਤੱਕ ਜਾਵੇਗਾ। ਕੁਝ ਵੀ ਸੇਵ ਨਹੀਂ ਹੁੰਦਾ।",
      inputSecureErr: "ਇਹ ਸੁਰੱਖਿਅਤ ਬਾਕਸ ਦਾ ਨੰਬਰ ਲੱਗਦਾ ਹੈ। ਇਸਨੂੰ ਸੁਰੱਖਿਅਤ ਬਾਕਸ ਵਿੱਚ ਹੀ ਪਾਓ, ਇੱਥੇ ਨਹੀਂ।",
      mobileTitle: "ਆਪਣਾ ਮੋਬਾਈਲ ਨੰਬਰ ਪਾਓ", mobileHint: "10 ਅੰਕ, 6, 7, 8 ਜਾਂ 9 ਨਾਲ ਸ਼ੁਰੂ",
      mobileErr: "6, 7, 8 ਜਾਂ 9 ਨਾਲ ਸ਼ੁਰੂ ਹੋਣ ਵਾਲੇ 10 ਅੰਕ ਪਾਓ",
      pinTitle: "ਆਪਣਾ ਪਿੰਨ ਕੋਡ ਪਾਓ", pinHint: "6 ਅੰਕ, ਜਿਵੇਂ 421301", pinErr: "6 ਅੰਕਾਂ ਦਾ ਪਿੰਨ ਕੋਡ ਪਾਓ",
      emailTitle: "ਆਪਣੀ ਈਮੇਲ ਪਾਓ", emailHint: "ਜਿਵੇਂ name@gmail.com", emailErr: "ਈਮੇਲ ਜਾਂਚੋ, ਜਿਵੇਂ name@gmail.com",
      ifscTitle: "IFSC ਪਾਓ", ifscHint: "ਪਾਸਬੁੱਕ ਜਾਂ ਚੈੱਕ 'ਤੇ 11 ਅੱਖਰ, ਜਿਵੇਂ SBIN0001624",
      ifscErr: "4 ਅੱਖਰ, ਸਿਫ਼ਰ, ਫਿਰ 6 ਅੱਖਰ ਜਾਂ ਅੰਕ",
      choose: "ਚੁਣੋ", send: "ਭੇਜੋ", passbookPhoto: "ਪਾਸਬੁੱਕ ਫੋਟੋ", typeIfsc: "IFSC ਲਿਖੋ", typeIt: "ਲਿਖੋ",
      optYes: "ਹਾਂ", optNo: "ਨਹੀਂ", optMale: "ਪੁਰਸ਼", optFemale: "ਔਰਤ", optOthers: "ਹੋਰ", optExempted: "ਛੋਟ ਹੈ",
      secOwner: "ਤੁਹਾਡੀ ਜਾਣਕਾਰੀ", secBusiness: "ਕਾਰੋਬਾਰ ਦੀ ਜਾਣਕਾਰੀ", secAddress: "ਪਤਾ", secPlant: "ਕੰਮ ਵਾਲੀ ਥਾਂ ਦਾ ਪਤਾ", secMoney: "ਪੈਸਾ ਅਤੇ ਬੈਂਕ"
    },
    kn: {
      photoHint: "ನಾವು ಅದನ್ನು ಓದುತ್ತೇವೆ. ಸಂಖ್ಯೆ AI ಗೆ ಕಾಣುವುದಿಲ್ಲ.",
      orWord: "ಅಥವಾ", readingPhoto: "ಫೋಟೋ ಓದಲಾಗುತ್ತಿದೆ", photoRead: "ಫೋಟೋ ಓದಲಾಗಿದೆ",
      photoFailed: "ಫೋಟೋ ಓದಲಾಗಲಿಲ್ಲ", tryAgain: "ಮತ್ತೆ ಕಳುಹಿಸಿ", photoFormat: "JPG ಅಥವಾ PNG ಫೋಟೋ ಕಳುಹಿಸಿ",
      aadhaarPhoto: "ಆಧಾರ್ ಫೋಟೋ", panPhoto: "ಪ್ಯಾನ್ ಫೋಟೋ",
      inputTrust: "AI ಮತ್ತು ನಿಮ್ಮ ಫಾರ್ಮ್‌ಗೆ ಹೋಗುತ್ತದೆ. ಏನೂ ಉಳಿಸಲಾಗುವುದಿಲ್ಲ.",
      inputSecureErr: "ಇದು ಸುರಕ್ಷಿತ ಬಾಕ್ಸ್‌ನ ಸಂಖ್ಯೆ ಎನಿಸುತ್ತದೆ. ಅದನ್ನು ಸುರಕ್ಷಿತ ಬಾಕ್ಸ್‌ನಲ್ಲೇ ನಮೂದಿಸಿ, ಇಲ್ಲಿ ಅಲ್ಲ.",
      mobileTitle: "ನಿಮ್ಮ ಮೊಬೈಲ್ ಸಂಖ್ಯೆ ನಮೂದಿಸಿ", mobileHint: "10 ಅಂಕೆಗಳು, 6, 7, 8 ಅಥವಾ 9 ರಿಂದ ಆರಂಭ",
      mobileErr: "6, 7, 8 ಅಥವಾ 9 ರಿಂದ ಆರಂಭವಾಗುವ 10 ಅಂಕೆಗಳು",
      pinTitle: "ನಿಮ್ಮ ಪಿನ್ ಕೋಡ್ ನಮೂದಿಸಿ", pinHint: "6 ಅಂಕೆಗಳು, ಉದಾ. 421301", pinErr: "6 ಅಂಕೆಯ ಪಿನ್ ಕೋಡ್ ನಮೂದಿಸಿ",
      emailTitle: "ನಿಮ್ಮ ಇಮೇಲ್ ನಮೂದಿಸಿ", emailHint: "ಉದಾ. name@gmail.com", emailErr: "ಇಮೇಲ್ ಪರಿಶೀಲಿಸಿ, ಉದಾ. name@gmail.com",
      ifscTitle: "IFSC ನಮೂದಿಸಿ", ifscHint: "ಪಾಸ್‌ಬುಕ್ ಅಥವಾ ಚೆಕ್‌ನಲ್ಲಿರುವ 11 ಅಕ್ಷರಗಳು, ಉದಾ. SBIN0001624",
      ifscErr: "4 ಅಕ್ಷರ, ಸೊನ್ನೆ, ನಂತರ 6 ಅಕ್ಷರ ಅಥವಾ ಅಂಕೆ",
      choose: "ಆಯ್ಕೆಮಾಡಿ", send: "ಕಳುಹಿಸಿ", passbookPhoto: "ಪಾಸ್‌ಬುಕ್ ಫೋಟೋ", typeIfsc: "IFSC ಬರೆಯಿರಿ", typeIt: "ಬರೆಯಿರಿ",
      optYes: "ಹೌದು", optNo: "ಇಲ್ಲ", optMale: "ಪುರುಷ", optFemale: "ಮಹಿಳೆ", optOthers: "ಇತರೆ", optExempted: "ವಿನಾಯಿತಿ ಇದೆ",
      secOwner: "ನಿಮ್ಮ ಮಾಹಿತಿ", secBusiness: "ವ್ಯಾಪಾರದ ಮಾಹಿತಿ", secAddress: "ವಿಳಾಸ", secPlant: "ಕೆಲಸದ ಸ್ಥಳದ ವಿಳಾಸ", secMoney: "ಹಣ ಮತ್ತು ಬ್ಯಾಂಕ್"
    },
    te: {
      photoHint: "మేము దాన్ని చదువుతాము. నంబర్ AI కి కనిపించదు.",
      orWord: "లేదా", readingPhoto: "ఫోటో చదువుతున్నాం", photoRead: "ఫోటో చదివాం",
      photoFailed: "ఫోటో చదవలేకపోయాము", tryAgain: "మళ్ళీ పంపండి", photoFormat: "JPG లేదా PNG ఫోటో పంపండి",
      aadhaarPhoto: "ఆధార్ ఫోటో", panPhoto: "పాన్ ఫోటో",
      inputTrust: "AI కి మరియు మీ ఫారమ్‌కి వెళ్తుంది. ఏదీ సేవ్ కాదు.",
      inputSecureErr: "ఇది సురక్షిత బాక్స్ నంబర్‌లా కనిపిస్తోంది. దాన్ని సురక్షిత బాక్స్‌లోనే నమోదు చేయండి, ఇక్కడ కాదు.",
      mobileTitle: "మీ మొబైల్ నంబర్ ఇవ్వండి", mobileHint: "10 అంకెలు, 6, 7, 8 లేదా 9 తో మొదలు",
      mobileErr: "6, 7, 8 లేదా 9 తో మొదలయ్యే 10 అంకెలు ఇవ్వండి",
      pinTitle: "మీ పిన్ కోడ్ ఇవ్వండి", pinHint: "6 అంకెలు, ఉదా. 421301", pinErr: "6 అంకెల పిన్ కోడ్ ఇవ్వండి",
      emailTitle: "మీ ఈమెయిల్ ఇవ్వండి", emailHint: "ఉదా. name@gmail.com", emailErr: "ఈమెయిల్ చూడండి, ఉదా. name@gmail.com",
      ifscTitle: "IFSC ఇవ్వండి", ifscHint: "పాస్‌బుక్ లేదా చెక్ పై 11 అక్షరాలు, ఉదా. SBIN0001624",
      ifscErr: "4 అక్షరాలు, సున్నా, తర్వాత 6 అక్షరాలు లేదా అంకెలు",
      choose: "ఎంచుకోండి", send: "పంపండి", passbookPhoto: "పాస్‌బుక్ ఫోటో", typeIfsc: "IFSC రాయండి", typeIt: "రాయండి",
      optYes: "అవును", optNo: "కాదు", optMale: "పురుషుడు", optFemale: "స్త్రీ", optOthers: "ఇతరులు", optExempted: "మినహాయింపు ఉంది",
      secOwner: "మీ వివరాలు", secBusiness: "వ్యాపార వివరాలు", secAddress: "చిరునామా", secPlant: "పని ప్రదేశం చిరునామా", secMoney: "డబ్బు మరియు బ్యాంక్"
    },
    ta: {
      photoHint: "நாங்கள் அதைப் படிப்போம். எண் AI-க்குத் தெரியாது.",
      orWord: "அல்லது", readingPhoto: "புகைப்படம் படிக்கப்படுகிறது", photoRead: "புகைப்படம் படிக்கப்பட்டது",
      photoFailed: "புகைப்படத்தைப் படிக்க முடியவில்லை", tryAgain: "மீண்டும் அனுப்பு", photoFormat: "JPG அல்லது PNG புகைப்படம் அனுப்பவும்",
      aadhaarPhoto: "ஆதார் புகைப்படம்", panPhoto: "பான் புகைப்படம்",
      inputTrust: "AI க்கும் உங்கள் படிவத்துக்கும் செல்லும். எதுவும் சேமிக்கப்படாது.",
      inputSecureErr: "இது பாதுகாப்பான பெட்டியின் எண்ணாகத் தெரிகிறது. அதைப் பாதுகாப்பான பெட்டியிலேயே உள்ளிடுங்கள், இங்கே அல்ல.",
      mobileTitle: "உங்கள் மொபைல் எண்ணை உள்ளிடுங்கள்", mobileHint: "10 இலக்கங்கள், 6, 7, 8 அல்லது 9 இல் தொடக்கம்",
      mobileErr: "6, 7, 8 அல்லது 9 இல் தொடங்கும் 10 இலக்கங்கள்",
      pinTitle: "உங்கள் பின் கோடை உள்ளிடுங்கள்", pinHint: "6 இலக்கங்கள், உதா. 421301", pinErr: "6 இலக்க பின் கோடு",
      emailTitle: "உங்கள் மின்னஞ்சல்", emailHint: "உதா. name@gmail.com", emailErr: "மின்னஞ்சலைச் சரிபாருங்கள், உதா. name@gmail.com",
      ifscTitle: "IFSC உள்ளிடுங்கள்", ifscHint: "பாஸ்புக் அல்லது காசோலையில் 11 எழுத்துகள், உதா. SBIN0001624",
      ifscErr: "4 எழுத்துகள், பூஜ்யம், பிறகு 6 எழுத்துகள் அல்லது இலக்கங்கள்",
      choose: "தேர்ந்தெடுங்கள்", send: "அனுப்பு", passbookPhoto: "பாஸ்புக் புகைப்படம்", typeIfsc: "IFSC எழுதுங்கள்",
      typeIt: "எழுதுங்கள்", optYes: "ஆம்", optNo: "இல்லை", optMale: "ஆண்", optFemale: "பெண்", optOthers: "மற்றவை", optExempted: "விலக்கு உண்டு",
      secOwner: "உங்கள் விவரங்கள்", secBusiness: "தொழில் விவரங்கள்", secAddress: "முகவரி", secPlant: "வேலை செய்யும் இட முகவரி", secMoney: "பணம் மற்றும் வங்கி"
    },
    ml: {
      photoHint: "ഞങ്ങൾ അത് വായിക്കും. നമ്പർ AI കാണില്ല.",
      orWord: "അല്ലെങ്കിൽ", readingPhoto: "ഫോട്ടോ വായിക്കുന്നു", photoRead: "ഫോട്ടോ വായിച്ചു",
      photoFailed: "ഫോട്ടോ വായിക്കാനായില്ല", tryAgain: "വീണ്ടും അയയ്ക്കുക", photoFormat: "JPG അല്ലെങ്കിൽ PNG ഫോട്ടോ അയയ്ക്കുക",
      aadhaarPhoto: "ആധാർ ഫോട്ടോ", panPhoto: "പാൻ ഫോട്ടോ",
      inputTrust: "AI യിലേക്കും നിങ്ങളുടെ ഫോമിലേക്കും പോകും. ഒന്നും സേവ് ചെയ്യില്ല.",
      inputSecureErr: "ഇത് സുരക്ഷിത ബോക്സിലെ നമ്പർ ആണെന്ന് തോന്നുന്നു. അത് സുരക്ഷിത ബോക്സിൽ തന്നെ നൽകുക, ഇവിടെയല്ല.",
      mobileTitle: "നിങ്ങളുടെ മൊബൈൽ നമ്പർ നൽകുക", mobileHint: "10 അക്കം, 6, 7, 8 അല്ലെങ്കിൽ 9 ൽ തുടങ്ങുന്നു",
      mobileErr: "6, 7, 8 അല്ലെങ്കിൽ 9 ൽ തുടങ്ങുന്ന 10 അക്കം നൽകുക",
      pinTitle: "നിങ്ങളുടെ പിൻ കോഡ് നൽകുക", pinHint: "6 അക്കം, ഉദാ. 421301", pinErr: "6 അക്ക പിൻ കോഡ് നൽകുക",
      emailTitle: "നിങ്ങളുടെ ഇമെയിൽ നൽകുക", emailHint: "ഉദാ. name@gmail.com", emailErr: "ഇമെയിൽ പരിശോധിക്കുക, ഉദാ. name@gmail.com",
      ifscTitle: "IFSC നൽകുക", ifscHint: "പാസ്ബുക്കിലോ ചെക്കിലോ ഉള്ള 11 അക്ഷരം, ഉദാ. SBIN0001624",
      ifscErr: "4 അക്ഷരം, പൂജ്യം, പിന്നെ 6 അക്ഷരം അല്ലെങ്കിൽ അക്കം",
      choose: "തിരഞ്ഞെടുക്കുക", send: "അയയ്ക്കുക", passbookPhoto: "പാസ്ബുക്ക് ഫോട്ടോ", typeIfsc: "IFSC എഴുതുക",
      typeIt: "എഴുതുക", optYes: "അതെ", optNo: "ഇല്ല", optMale: "പുരുഷൻ", optFemale: "സ്ത്രീ", optOthers: "മറ്റുള്ളവർ", optExempted: "ഇളവുണ്ട്",
      secOwner: "നിങ്ങളുടെ വിവരങ്ങൾ", secBusiness: "ബിസിനസ് വിവരങ്ങൾ", secAddress: "വിലാസം", secPlant: "ജോലി സ്ഥലത്തെ വിലാസം", secMoney: "പണവും ബാങ്കും"
    }
  };
  Object.keys(ADD).forEach((code) => {
    S[code] = Object.assign(S[code] || {}, ADD[code]);
  });
})();

/* UI strings for the "What the AI sees" panel and the mic notices, all 10 languages. */
(function () {
  "use strict";

  const S = (window.Udyam = window.Udyam || {}).strings = window.Udyam.strings || {};
  const ADD = {
    en: {
      aiViewEmpty: "No message sent to the AI yet. Values entered in the secure box (Aadhaar, PAN, bank account) are masked. What you type or say in chat goes to the AI as is.",
      aiViewBlank: "(empty)", closePanel: "Close panel",
      micDemo: "Demo paused. Tap ▶ Continue demo to carry on.", demoContinue: "Continue demo",
      micShort: "That was too short to hear. Please speak again.",
      otpUnplaced: "The code did not reach the form. Tap the OTP box on the form and type it there."
    },
    hi: {
      aiViewEmpty: "AI तक अभी कोई संदेश नहीं गया। सुरक्षित बॉक्स में डाले नंबर (आधार, पैन, बैंक खाता) छिपे रहते हैं। चैट में आप जो लिखते या बोलते हैं, वह वैसे ही AI तक जाता है।",
      aiViewBlank: "(खाली)", closePanel: "पैनल बंद करें",
      micDemo: "डेमो रुका है। आगे बढ़ने के लिए ▶ दबाइए।", demoContinue: "डेमो जारी रखें",
      micShort: "आवाज़ बहुत छोटी थी, सुनाई नहीं दी। कृपया फिर से बोलिए।",
      otpUnplaced: "कोड फ़ॉर्म तक नहीं पहुँचा। फ़ॉर्म में OTP वाले बॉक्स पर टैप करके वहीं लिखिए।"
    },
    gu: {
      aiViewEmpty: "AI ને હજી કોઈ સંદેશ ગયો નથી. સુરક્ષિત બોક્સમાં નાખેલા નંબર (આધાર, પાન, બેંક ખાતું) છુપાયેલા રહે છે. ચેટમાં તમે જે લખો કે બોલો તે એમ જ AI સુધી જાય છે.",
      aiViewBlank: "(ખાલી)", closePanel: "પેનલ બંધ કરો",
      micDemo: "ડેમો અટક્યો છે. આગળ વધવા ▶ દબાવો.", demoContinue: "ડેમો ચાલુ રાખો",
      micShort: "અવાજ બહુ ટૂંકો હતો. કૃપા કરીને ફરી બોલો.",
      otpUnplaced: "કોડ ફોર્મ સુધી પહોંચ્યો નહીં. ફોર્મમાં OTP બોક્સ પર ટેપ કરીને ત્યાં લખો."
    },
    bn: {
      aiViewEmpty: "AI-এর কাছে এখনও কোনো বার্তা যায়নি। সুরক্ষিত বাক্সে দেওয়া নম্বর (আধার, প্যান, ব্যাংক অ্যাকাউন্ট) লুকানো থাকে। চ্যাটে আপনি যা লেখেন বা বলেন, তা যেমন আছে তেমনই AI-এর কাছে যায়।",
      aiViewBlank: "(খালি)", closePanel: "প্যানেল বন্ধ করুন",
      micDemo: "ডেমো থেমে আছে। এগোতে ▶ চাপুন।", demoContinue: "ডেমো চালিয়ে যান",
      micShort: "আওয়াজটা খুব ছোট ছিল। আবার বলুন।",
      otpUnplaced: "কোডটি ফর্মে পৌঁছায়নি। ফর্মের OTP বাক্সে ট্যাপ করে সেখানে লিখুন।"
    },
    mr: {
      aiViewEmpty: "AI कडे अजून कोणताही संदेश गेलेला नाही. सुरक्षित बॉक्समध्ये टाकलेले नंबर (आधार, पॅन, बँक खाते) लपवलेले राहतात. चॅटमध्ये तुम्ही जे लिहिता किंवा बोलता ते जसेच्या तसे AI कडे जाते.",
      aiViewBlank: "(रिकामे)", closePanel: "पॅनल बंद करा",
      micDemo: "डेमो थांबला आहे. पुढे जाण्यासाठी ▶ दाबा.", demoContinue: "डेमो सुरू ठेवा",
      micShort: "आवाज खूप छोटा होता. कृपया पुन्हा बोला.",
      otpUnplaced: "कोड फॉर्मपर्यंत पोहोचला नाही. फॉर्ममधील OTP बॉक्सवर टॅप करून तिथे लिहा."
    },
    pa: {
      aiViewEmpty: "AI ਤੱਕ ਹਾਲੇ ਕੋਈ ਸੁਨੇਹਾ ਨਹੀਂ ਗਿਆ। ਸੁਰੱਖਿਅਤ ਬਾਕਸ ਵਿੱਚ ਪਾਏ ਨੰਬਰ (ਆਧਾਰ, ਪੈਨ, ਬੈਂਕ ਖਾਤਾ) ਲੁਕੇ ਰਹਿੰਦੇ ਹਨ। ਚੈਟ ਵਿੱਚ ਤੁਸੀਂ ਜੋ ਲਿਖਦੇ ਜਾਂ ਬੋਲਦੇ ਹੋ, ਉਹ ਉਵੇਂ ਹੀ AI ਤੱਕ ਜਾਂਦਾ ਹੈ।",
      aiViewBlank: "(ਖਾਲੀ)", closePanel: "ਪੈਨਲ ਬੰਦ ਕਰੋ",
      micDemo: "ਡੈਮੋ ਰੁਕਿਆ ਹੈ। ਅੱਗੇ ਵਧਣ ਲਈ ▶ ਦਬਾਓ।", demoContinue: "ਡੈਮੋ ਜਾਰੀ ਰੱਖੋ",
      micShort: "ਆਵਾਜ਼ ਬਹੁਤ ਛੋਟੀ ਸੀ। ਕਿਰਪਾ ਕਰਕੇ ਫਿਰ ਬੋਲੋ।",
      otpUnplaced: "ਕੋਡ ਫ਼ਾਰਮ ਤੱਕ ਨਹੀਂ ਪਹੁੰਚਿਆ। ਫ਼ਾਰਮ ਵਿੱਚ OTP ਬਾਕਸ 'ਤੇ ਟੈਪ ਕਰਕੇ ਉੱਥੇ ਲਿਖੋ।"
    },
    kn: {
      aiViewEmpty: "AI ಗೆ ಇನ್ನೂ ಯಾವುದೇ ಸಂದೇಶ ಹೋಗಿಲ್ಲ. ಸುರಕ್ಷಿತ ಬಾಕ್ಸ್‌ನಲ್ಲಿ ಹಾಕಿದ ಸಂಖ್ಯೆಗಳು (ಆಧಾರ್, PAN, ಬ್ಯಾಂಕ್ ಖಾತೆ) ಮರೆಯಾಗಿರುತ್ತವೆ. ಚಾಟ್‌ನಲ್ಲಿ ನೀವು ಬರೆಯುವುದು ಅಥವಾ ಹೇಳುವುದು ಹಾಗೆಯೇ AI ಗೆ ಹೋಗುತ್ತದೆ.",
      aiViewBlank: "(ಖಾಲಿ)", closePanel: "ಪ್ಯಾನೆಲ್ ಮುಚ್ಚಿ",
      micDemo: "ಡೆಮೊ ನಿಂತಿದೆ. ಮುಂದುವರಿಸಲು ▶ ಒತ್ತಿ.", demoContinue: "ಡೆಮೊ ಮುಂದುವರಿಸಿ",
      micShort: "ಧ್ವನಿ ತುಂಬಾ ಚಿಕ್ಕದಾಗಿತ್ತು. ದಯವಿಟ್ಟು ಮತ್ತೆ ಮಾತನಾಡಿ.",
      otpUnplaced: "ಕೋಡ್ ಫಾರ್ಮ್‌ಗೆ ತಲುಪಲಿಲ್ಲ. ಫಾರ್ಮ್‌ನ OTP ಬಾಕ್ಸ್ ಮೇಲೆ ಟ್ಯಾಪ್ ಮಾಡಿ ಅಲ್ಲೇ ಬರೆಯಿರಿ."
    },
    te: {
      aiViewEmpty: "AI కి ఇంకా ఏ సందేశమూ వెళ్ళలేదు. సురక్షిత బాక్స్‌లో వేసిన నంబర్లు (ఆధార్, PAN, బ్యాంకు ఖాతా) దాచి ఉంటాయి. చాట్‌లో మీరు టైప్ చేసేది లేదా చెప్పేది అలాగే AI కి వెళ్తుంది.",
      aiViewBlank: "(ఖాళీ)", closePanel: "ప్యానెల్ మూసివేయండి",
      micDemo: "డెమో ఆగింది. కొనసాగించడానికి ▶ నొక్కండి.", demoContinue: "డెమో కొనసాగించండి",
      micShort: "మాట చాలా చిన్నగా ఉంది. దయచేసి మళ్ళీ చెప్పండి.",
      otpUnplaced: "కోడ్ ఫారమ్‌కు చేరలేదు. ఫారమ్‌లోని OTP బాక్స్‌పై ట్యాప్ చేసి అక్కడే రాయండి."
    },
    ta: {
      aiViewEmpty: "AI க்கு இன்னும் எந்தச் செய்தியும் போகவில்லை. பாதுகாப்புப் பெட்டியில் இட்ட எண்கள் (ஆதார், PAN, வங்கிக் கணக்கு) மறைக்கப்படும். அரட்டையில் நீங்கள் தட்டச்சு செய்வதும் சொல்வதும் அப்படியே AI க்குப் போகும்.",
      aiViewBlank: "(காலி)", closePanel: "பேனலை மூடு",
      micDemo: "டெமோ நிறுத்தப்பட்டது. தொடர ▶ அழுத்துங்கள்.", demoContinue: "டெமோவைத் தொடரவும்",
      micShort: "குரல் மிகவும் குறுகியதாக இருந்தது. மீண்டும் பேசுங்கள்.",
      otpUnplaced: "குறியீடு படிவத்தை அடையவில்லை. படிவத்தில் உள்ள OTP பெட்டியைத் தட்டி அங்கே எழுதுங்கள்."
    },
    ml: {
      aiViewEmpty: "AI-യിലേക്ക് ഇതുവരെ സന്ദേശമൊന്നും പോയിട്ടില്ല. സുരക്ഷിത ബോക്സിൽ നൽകിയ നമ്പറുകൾ (ആധാർ, PAN, ബാങ്ക് അക്കൗണ്ട്) മറച്ചിരിക്കും. ചാറ്റിൽ നിങ്ങൾ ടൈപ്പ് ചെയ്യുന്നതും പറയുന്നതും അതേപടി AI-യിലേക്ക് പോകും.",
      aiViewBlank: "(ശൂന്യം)", closePanel: "പാനൽ അടയ്ക്കുക",
      micDemo: "ഡെമോ നിർത്തി. തുടരാൻ ▶ അമർത്തുക.", demoContinue: "ഡെമോ തുടരുക",
      micShort: "ശബ്ദം വളരെ ചെറുതായിരുന്നു. ദയവായി വീണ്ടും പറയൂ.",
      otpUnplaced: "കോഡ് ഫോമിൽ എത്തിയില്ല. ഫോമിലെ OTP ബോക്സിൽ ടാപ്പ് ചെയ്ത് അവിടെ എഴുതുക."
    }
  };
  Object.keys(ADD).forEach((code) => {
    S[code] = Object.assign(S[code] || {}, ADD[code]);
  });
})();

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

/* Languages, codes and t(key): strings live in i18n-strings.js and the blocks above. */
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

  const STRINGS = (window.Udyam = window.Udyam || {}).strings = window.Udyam.strings || {};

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

/* Shared session state, DOM refs, and helpers used by the other scripts. */
(function () {
  "use strict";

  const state = {
    lang: "en",
    audioEnabled: true,
    config: { llm: true, sarvam: true, model: "" },
    activeTab: "chat",
    ws: null,
    wsConnected: false,
    hasConnectedOnce: false,
    resumeToken: null, // From the server's hello: comes back to the same conversation after a drop.
    seen: 0, // Messages had from that conversation, so the server sends again only what was missed.
    resetPending: false, // The screen was cleared for a Reset the server has not confirmed: come back afresh.
    langUnsent: false, // A language picked while disconnected, to send once back.
    wsJoined: false, // The open socket has had its hello.
    reconnectAttempt: 0,
    reconnectTimer: null,
    fields: {},
    awaitingOtp: false,
    portalReady: false,
    portalQueue: [],
    portalTarget: null, // Set once this socket has announced its destination.
    portalMode: "iframe", // "browser" when the server runs the portal page (PORTAL_MODE=browser)
    portalWindow: false, // PORTAL_WINDOW=1: that page is its own Chromium window, not shown in the phone
    currentSecureKind: null,
    pendingDocFile: null,
    docPreset: null, // "passbook" when the IFSC buttons asked for the photo
    inputBox: null, // the input_box under the last reply, until answered or closed
    currentInput: null, // the input_box shown in the sheet
    demo: false, // the scripted Demo is running (no hands-free listening)
    recording: false,
    recStartAt: 0,
    recTimerId: null,
    recCapTimerId: null,
    toastTimerId: null
  };

  const el = {
    phone: document.getElementById("phone"),
    connBadge: document.getElementById("conn-badge"),
    connLabel: document.getElementById("conn-label"),
    langGrid: document.getElementById("lang-grid"),
    btnLangProceed: document.getElementById("btn-lang-proceed"),
    btnLangProceedText: document.getElementById("btn-lang-proceed-text"),
    btnLangPill: document.getElementById("btn-lang-pill"),
    langPillCode: document.getElementById("lang-pill-code"),
    btnReset: document.getElementById("btn-reset"),
    btnLang: document.getElementById("btn-lang"),
    langLabel: document.getElementById("lang-label"),
    btnDemo: document.getElementById("btn-demo"),
    btnAiView: document.getElementById("btn-ai-view"),
    btnAiViewClose: document.getElementById("btn-ai-view-close"),
    aiViewPanel: document.getElementById("ai-view-panel"),
    aiViewText: document.getElementById("ai-view-text"),
    llmBanner: document.getElementById("llm-banner"),
    tabChat: document.getElementById("tab-chat"),
    tabPortal: document.getElementById("tab-portal"),
    portalBadge: document.getElementById("portal-badge"),
    paneChat: document.getElementById("pane-chat"),
    panePortal: document.getElementById("pane-portal"),
    portalFrame: document.getElementById("portal-frame"),
    stepBar: document.getElementById("step-bar"),
    stepSegs: document.getElementById("step-segs"),
    stepLabel: document.getElementById("step-label"),
    transcript: document.getElementById("transcript"),
    welcomeCard: document.getElementById("welcome-card"),
    typingIndicator: document.getElementById("typing-indicator"),
    toastBar: document.getElementById("toast-bar"),
    dock: document.getElementById("dock"),
    dockIdle: document.getElementById("dock-idle"),
    btnAudio: document.getElementById("btn-audio"),
    btnVoiceBack: document.getElementById("btn-voice-back"),
    fileCamera: document.getElementById("file-camera"),
    textInput: document.getElementById("text-input"),
    btnSend: document.getElementById("btn-send"),
    btnMic: document.getElementById("btn-mic"),
    btnReview: document.getElementById("btn-review"),
    reviewSheet: document.getElementById("review-sheet"),
    reviewTitle: document.getElementById("review-title"),
    reviewSub: document.getElementById("review-sub"),
    reviewStepSegs: document.getElementById("review-step-segs"),
    reviewStepLabel: document.getElementById("review-step-label"),
    reviewTable: document.getElementById("review-table"),
    btnReviewBack: document.getElementById("btn-review-back"),
    btnReviewPortal: document.getElementById("btn-review-portal"),
    btnReviewWordmark: document.getElementById("btn-review-wordmark"),
    btnReviewLang: document.getElementById("btn-review-lang"),
    secureStepBar: document.getElementById("secure-step-bar"),
    secureStepSegs: document.getElementById("secure-step-segs"),
    secureStepLabel: document.getElementById("secure-step-label"),
    securePhoto: document.getElementById("secure-photo"),
    securePhotoSlot: document.getElementById("secure-photo-slot"),
    secureSheet: document.getElementById("secure-sheet"),
    secureTitle: document.getElementById("secure-title"),
    secureSubtitle: document.getElementById("secure-subtitle"),
    secureBoxes: document.getElementById("secure-boxes"),
    secureField1Wrap: document.getElementById("secure-field-1-wrap"),
    secureField2Wrap: document.getElementById("secure-field-2-wrap"),
    secureLabel1: document.getElementById("secure-label-1"),
    secureLabel2: document.getElementById("secure-label-2"),
    securePrompt: document.getElementById("secure-prompt"),
    secureForm: document.getElementById("secure-form"),
    secureInputBox: document.getElementById("secure-input-box"),
    secureInput: document.getElementById("secure-input"),
    secureInputConfirm: document.getElementById("secure-input-confirm"),
    btnSecureToggle: document.getElementById("btn-secure-toggle"),
    secureMatchLine: document.getElementById("secure-match-line"),
    otpAiNote: document.getElementById("otp-ai-note"),
    secureAssure: document.getElementById("secure-assure"),
    secureAssureTitle: document.getElementById("secure-assure-title"),
    secureAssureBody: document.getElementById("secure-assure-body"),
    secureDockText: document.getElementById("secure-dock-text"),
    securePrefix: document.getElementById("secure-prefix"),
    secureDivider: document.getElementById("secure-divider"),
    secureHint: document.getElementById("secure-hint"),
    secureError: document.getElementById("secure-error"),
    btnSecureCancel: document.getElementById("btn-secure-cancel"),
    btnSecureSubmit: document.getElementById("btn-secure-submit"),
    btnSecureSubmitText: document.getElementById("btn-secure-submit-text"),
    btnSecureSubmitIcon: document.getElementById("btn-secure-submit-icon")
  };

  // A string in the owner's current language (English when it has no translation).
  function tr(key) {
    return window.Udyam.i18n.t(key, state.lang);
  }

  function showToast(text, durationMs = 3800) {
    if (state.toastTimerId) {
      clearTimeout(state.toastTimerId);
    }
    el.toastBar.textContent = text;
    el.toastBar.hidden = false;
    state.toastTimerId = setTimeout(() => {
      el.toastBar.hidden = true;
      state.toastTimerId = null;
    }, durationMs);
  }

  function blobToBase64(blob) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const result = typeof reader.result === "string" ? reader.result : "";
        const commaIdx = result.indexOf(",");
        resolve(commaIdx >= 0 ? result.slice(commaIdx + 1) : result);
      };
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(blob);
    });
  }

  // Full-screen sheets (Review, the secure or input box) are modal: everything else in the phone and the
  // form beside it is inert, so Tab and screen readers stay in the sheet. They stack (a box can open over
  // Review); the top visible one is live, and closing one returns focus to whatever opened it. A hidden
  // sheet (Review stepping aside for the language picker) keeps its place and its opener.
  // The chat and form panes also stay inert while no form destination is known (the destination lock).
  const modals = [];  // { node, back, fallback }, oldest first

  function topModal() {
    for (let i = modals.length - 1; i >= 0; i -= 1) if (!modals[i].node.hidden) return modals[i].node;
    return null;
  }

  function syncInert() {
    const locked = !state.portalTarget;
    const top = topModal();
    Array.from(el.phone.children).forEach((child) => {
      if (child === top) child.inert = false;
      else if (child === el.paneChat) child.inert = locked || Boolean(top);
      else child.inert = Boolean(top);
    });
    el.panePortal.inert = locked || Boolean(top);
  }

  // `fallback` gets focus on close when the opener is gone or hidden (a menu item, say).
  function openModal(node, fallback) {
    if (!modals.some((m) => m.node === node)) modals.push({ node, back: document.activeElement, fallback: fallback || null });
    syncInert();
  }

  function visible(node) {
    return Boolean(node && node.isConnected && node !== document.body && !node.closest("[inert]") && node.getClientRects().length);
  }

  function closeModal(node) {
    const idx = modals.findIndex((m) => m.node === node);
    if (idx < 0) return;
    const [{ back, fallback }] = modals.splice(idx, 1);
    syncInert();
    // Back to the opener; if a sheet is still up (Review under a late box), stay inside that sheet.
    const top = topModal();
    const inTop = (n) => visible(n) && (!top || top.contains(n));
    const target = [back, fallback].find(inTop) ||
      (top && Array.from(top.querySelectorAll("button:not([disabled]), input:not([disabled]), [tabindex='0']")).find(visible));
    if (target) target.focus({ preventScroll: true });
  }

  window.Udyam = window.Udyam || {};
  window.Udyam.modal = { open: openModal, close: closeModal, sync: syncInert };
  window.Udyam.state = state;
  window.Udyam.el = el;
  window.Udyam.tr = tr;
  window.Udyam.showToast = showToast;
  window.Udyam.blobToBase64 = blobToBase64;
})();
