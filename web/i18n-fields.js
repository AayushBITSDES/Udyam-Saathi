/* Localized field labels for the 35 Udyam fields across all 10 languages. */
(function () {
  "use strict";

  const U = (window.Udyam = window.Udyam || {});
  U.fieldLabels = {
    en: {
      aadhaar: "Aadhaar", name: "Name", mobile: "Mobile", email: "Email",
      social_category: "Social category", gender: "Gender", divyang: "Divyang",
      organisation_type: "Organisation type", pan: "PAN", pan_name: "PAN name",
      pan_dob: "PAN DOB", itr_filed: "ITR filed", gstin: "GSTIN",
      investment: "Investment (₹)", turnover: "Turnover (₹)",
      business_name: "Business", incorporation_date: "Inc. date", start_date: "Start date",
      activity: "Activity", nic_code: "NIC code", workers_male: "Male staff",
      workers_female: "Female staff", workers_other: "Other staff",
      address_flat: "Flat / door", address_premises: "Premises", address_village: "Village / town",
      address_block: "Block", address_road: "Road / street", address_city: "City",
      pin: "PIN code", state: "State", district: "District",
      bank_name: "Bank", ifsc: "IFSC", bank_account: "Bank account"
    },
    hi: {
      aadhaar: "आधार", name: "नाम", mobile: "मोबाइल", email: "ईमेल",
      social_category: "वर्ग", gender: "लिंग", divyang: "दिव्यांग",
      organisation_type: "संगठन प्रकार", pan: "PAN", pan_name: "PAN पर नाम",
      pan_dob: "जन्म तिथि", itr_filed: "ITR दाखिल", gstin: "GSTIN",
      investment: "निवेश (₹)", turnover: "टर्नओवर (₹)",
      business_name: "व्यवसाय", incorporation_date: "पंजीकरण तिथि", start_date: "शुरुआत तिथि",
      activity: "मुख्य काम", nic_code: "NIC कोड", workers_male: "पुरुष कर्मचारी",
      workers_female: "महिला कर्मचारी", workers_other: "अन्य कर्मचारी",
      address_flat: "फ़्लैट / मकान नं.", address_premises: "भवन", address_village: "गाँव / कस्बा",
      address_block: "ब्लॉक", address_road: "सड़क / गली", address_city: "शहर",
      pin: "पिन कोड", state: "राज्य", district: "ज़िला",
      bank_name: "बैंक", ifsc: "IFSC", bank_account: "बैंक खाता"
    },
    gu: {
      aadhaar: "આધાર", name: "નામ", mobile: "મોબાઇલ", email: "ઇમેઇલ",
      social_category: "વર્ગ", gender: "જાતિ", divyang: "દિવ્યાંગ",
      organisation_type: "સંસ્થાનો પ્રકાર", pan: "PAN", pan_name: "PAN નામ",
      pan_dob: "જન્મ તારીખ", itr_filed: "ITR ભર્યું", gstin: "GSTIN",
      investment: "રોકાણ (₹)", turnover: "ટર્નઓવર (₹)",
      business_name: "વ્યવસાય", incorporation_date: "નોંધણી તારીખ", start_date: "શરૂઆત તારીખ",
      activity: "પ્રવૃત્તિ", nic_code: "NIC કોડ", workers_male: "પુરુષ સ્ટાફ",
      workers_female: "મહિલા સ્ટાફ", workers_other: "અન્ય સ્ટાફ",
      address_flat: "ફ્લેટ / મકાન નં.", address_premises: "મકાન નામ", address_village: "ગામ / નગર",
      address_block: "બ્લોક", address_road: "રસ્તો / શેરી", address_city: "શહેર",
      pin: "પિન કોડ", state: "રાજ્ય", district: "જિલ્લો",
      bank_name: "બેંક", ifsc: "IFSC", bank_account: "બેંક ખાતું"
    },
    bn: {
      aadhaar: "আধার", name: "নাম", mobile: "মোবাইল", email: "ইমেল",
      social_category: "সামাজিক শ্রেণি", gender: "লিঙ্গ", divyang: "দিব্যাঙ্গ",
      organisation_type: "সংস্থার ধরন", pan: "PAN", pan_name: "PAN নাম",
      pan_dob: "জন্ম তারিখ", itr_filed: "ITR জমা", gstin: "GSTIN",
      investment: "বিনিয়োগ (₹)", turnover: "টার্নওভার (₹)",
      business_name: "ব্যবসা", incorporation_date: "নিবন্ধন তারিখ", start_date: "শুরুর তারিখ",
      activity: "কাজ", nic_code: "NIC কোড", workers_male: "পুরুষ কর্মী",
      workers_female: "মহিলা কর্মী", workers_other: "অন্যান্য কর্মী",
      address_flat: "ফ্ল্যাট / বাড়ি নং", address_premises: "ভবন", address_village: "গ্রাম / শহর",
      address_block: "ব্লক", address_road: "রাস্তা / গলি", address_city: "শহর",
      pin: "পিন কোড", state: "রাজ্য", district: "জেলা",
      bank_name: "ব্যাংক", ifsc: "IFSC", bank_account: "ব্যাংক অ্যাকাউন্ট"
    },
    mr: {
      aadhaar: "आधार", name: "नाव", mobile: "मोबाइल", email: "ईमेल",
      social_category: "प्रवर्ग", gender: "लिंग", divyang: "दिव्यांग",
      organisation_type: "संस्थेचा प्रकार", pan: "PAN", pan_name: "PAN वरील नाव",
      pan_dob: "जन्मतारीख", itr_filed: "ITR भरले", gstin: "GSTIN",
      investment: "गुंतवणूक (₹)", turnover: "उलाढाल (₹)",
      business_name: "व्यवसाय", incorporation_date: "नोंदणी तारीख", start_date: "सुरुवात तारीख",
      activity: "काम", nic_code: "NIC कोड", workers_male: "पुरुष कर्मचारी",
      workers_female: "महिला कर्मचारी", workers_other: "इतर कर्मचारी",
      address_flat: "फ्लॅट / घर क्र.", address_premises: "इमारत", address_village: "गाव / शहर",
      address_block: "ब्लॉक", address_road: "रस्ता / गल्ली", address_city: "शहर",
      pin: "पिन कोड", state: "राज्य", district: "जिल्हा",
      bank_name: "बँक", ifsc: "IFSC", bank_account: "बँक खाते"
    },
    pa: {
      aadhaar: "ਆਧਾਰ", name: "ਨਾਮ", mobile: "ਮੋਬਾਈਲ", email: "ਈਮੇਲ",
      social_category: "ਸ਼੍ਰੇਣੀ", gender: "ਲਿੰਗ", divyang: "ਦਿਵਿਆਂਗ",
      organisation_type: "ਸੰਸਥਾ ਕਿਸਮ", pan: "PAN", pan_name: "PAN ਨਾਮ",
      pan_dob: "ਜਨਮ ਮਿਤੀ", itr_filed: "ITR ਭਰੀ", gstin: "GSTIN",
      investment: "ਨਿਵੇਸ਼ (₹)", turnover: "ਟਰਨਓਵਰ (₹)",
      business_name: "ਕਾਰੋਬਾਰ", incorporation_date: "ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਮਿਤੀ", start_date: "ਸ਼ੁਰੂਆਤ ਮਿਤੀ",
      activity: "ਕੰਮ", nic_code: "NIC ਕੋਡ", workers_male: "ਪੁਰਸ਼ ਸਟਾਫ਼",
      workers_female: "ਮਹਿਲਾ ਸਟਾਫ਼", workers_other: "ਹੋਰ ਸਟਾਫ਼",
      address_flat: "ਫ਼ਲੈਟ / ਘਰ ਨੰ.", address_premises: "ਇਮਾਰਤ", address_village: "ਪਿੰਡ / ਕਸਬਾ",
      address_block: "ਬਲਾਕ", address_road: "ਸੜਕ / ਗਲੀ", address_city: "ਸ਼ਹਿਰ",
      pin: "ਪਿੰਨ ਕੋਡ", state: "ਰਾਜ", district: "ਜ਼ਿਲ੍ਹਾ",
      bank_name: "ਬੈਂਕ", ifsc: "IFSC", bank_account: "ਬੈਂਕ ਖਾਤਾ"
    },
    kn: {
      aadhaar: "ಆಧಾರ್", name: "ಹೆಸರು", mobile: "ಮೊಬೈಲ್", email: "ಇಮೇಲ್",
      social_category: "ವರ್ಗ", gender: "ಲಿಂಗ", divyang: "ದಿವ್ಯಾಂಗ",
      organisation_type: "ಸಂಸ್ಥೆಯ ವಿಧ", pan: "PAN", pan_name: "PAN ಹೆಸರು",
      pan_dob: "ಜನ್ಮ ದಿನಾಂಕ", itr_filed: "ITR ಸಲ್ಲಿಸಿದೆಯೇ", gstin: "GSTIN",
      investment: "ಹೂಡಿಕೆ (₹)", turnover: "ವಹಿವಾಟು (₹)",
      business_name: "ವ್ಯಾಪಾರ", incorporation_date: "ನೋಂದಣಿ ದಿನಾಂಕ", start_date: "ಪ್ರಾರಂಭ ದಿನಾಂಕ",
      activity: "ಚಟುವಟಿಕೆ", nic_code: "NIC ಕೋಡ್", workers_male: "ಪುರುಷ ಸಿಬ್ಬಂದಿ",
      workers_female: "ಮಹಿಳಾ ಸಿಬ್ಬಂದಿ", workers_other: "ಇತರ ಸಿಬ್ಬಂದಿ",
      address_flat: "ಫ್ಲಾಟ್ / ಮನೆ ಸಂಖ್ಯೆ", address_premises: "ಕಟ್ಟಡ", address_village: "ಗ್ರಾಮ / ಪಟ್ಟಣ",
      address_block: "ಬ್ಲಾಕ್", address_road: "ರಸ್ತೆ / ಬೀದಿ", address_city: "ನಗರ",
      pin: "ಪಿನ್ ಕೋಡ್", state: "ರಾಜ್ಯ", district: "ಜಿಲ್ಲೆ",
      bank_name: "ಬ್ಯಾಂಕ್", ifsc: "IFSC", bank_account: "ಬ್ಯಾಂಕ್ ಖಾತೆ"
    },
    te: {
      aadhaar: "ఆధార్", name: "పేరు", mobile: "మొబైల్", email: "ఈమెయిల్",
      social_category: "వర్గం", gender: "లింగం", divyang: "దివ్యాంగ",
      organisation_type: "సంస్థ రకం", pan: "PAN", pan_name: "PAN పేరు",
      pan_dob: "పుట్టిన తేదీ", itr_filed: "ITR దాఖలు", gstin: "GSTIN",
      investment: "పెట్టుబడి (₹)", turnover: "టర్నోవర్ (₹)",
      business_name: "వ్యాపారం", incorporation_date: "నమోదు తేదీ", start_date: "ప్రారంభ తేదీ",
      activity: "పని", nic_code: "NIC కోడ్", workers_male: "పురుష సిబ్బంది",
      workers_female: "మహిళా సిబ్బంది", workers_other: "ఇతర సిబ్బంది",
      address_flat: "ఫ్లాట్ / ఇంటి నం.", address_premises: "భవనం", address_village: "గ్రామం / పట్టణం",
      address_block: "బ్లాక్", address_road: "రోడ్డు / వీధి", address_city: "నగరం",
      pin: "పిన్ కోడ్", state: "రాష్ట్రం", district: "జిల్లా",
      bank_name: "బ్యాంక్", ifsc: "IFSC", bank_account: "బ్యాంక్ ఖాతా"
    },
    ta: {
      aadhaar: "ஆதார்", name: "பெயர்", mobile: "மொபைல்", email: "மின்னஞ்சல்",
      social_category: "பிரிவு", gender: "பாலினம்", divyang: "மாற்றுத்திறனாளி",
      organisation_type: "நிறுவன வகை", pan: "PAN", pan_name: "PAN பெயர்",
      pan_dob: "பிறந்த தேதி", itr_filed: "ITR தாக்கல்", gstin: "GSTIN",
      investment: "முதலீடு (₹)", turnover: "விற்றுமுதல் (₹)",
      business_name: "தொழில்", incorporation_date: "பதிவு தேதி", start_date: "தொடக்க தேதி",
      activity: "செயல்பாடு", nic_code: "NIC குறியீடு", workers_male: "ஆண் ஊழியர்கள்",
      workers_female: "பெண் ஊழியர்கள்", workers_other: "மற்ற ஊழியர்கள்",
      address_flat: "வீட்டு எண்", address_premises: "கட்டிடம்", address_village: "கிராமம் / நகரம்",
      address_block: "பிளாக்", address_road: "சாலை / தெரு", address_city: "நகரம்",
      pin: "பின் கோடு", state: "மாநிலம்", district: "மாவட்டம்",
      bank_name: "வங்கி", ifsc: "IFSC", bank_account: "வங்கிக் கணக்கு"
    },
    ml: {
      aadhaar: "ആധാർ", name: "പേര്", mobile: "മൊബൈൽ", email: "ഇമെയിൽ",
      social_category: "വിഭാഗം", gender: "ലിംഗം", divyang: "ഭിന്നശേഷി",
      organisation_type: "സ്ഥാപന തരം", pan: "PAN", pan_name: "PAN പേര്",
      pan_dob: "ജനനത്തീയതി", itr_filed: "ITR ഫയൽ ചെയ്തു", gstin: "GSTIN",
      investment: "നിക്ഷേപം (₹)", turnover: "വിറ്റുവരവ് (₹)",
      business_name: "ബിസിനസ്", incorporation_date: "രജിസ്ട്രേഷൻ തീയതി", start_date: "ആരംഭ തീയതി",
      activity: "പ്രവർത്തനം", nic_code: "NIC കോഡ്", workers_male: "പുരുഷ ജീവനക്കാർ",
      workers_female: "സ്ത്രീ ജീവനക്കാർ", workers_other: "മറ്റ് ജീവനക്കാർ",
      address_flat: "ഫ്ലാറ്റ് / വീട്ടു നമ്പർ", address_premises: "കെട്ടിടം", address_village: "ഗ്രാമം / പട്ടണം",
      address_block: "ബ്ലോക്ക്", address_road: "റോഡ് / തെരുവ്", address_city: "നഗരം",
      pin: "പിൻ കോഡ്", state: "സംസ്ഥാനം", district: "ജില്ല",
      bank_name: "ബാങ്ക്", ifsc: "IFSC", bank_account: "ബാങ്ക് അക്കൗണ്ട്"
    }
  };
})();
