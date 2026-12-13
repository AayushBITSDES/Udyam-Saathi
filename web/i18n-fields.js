/* UI strings for form field names and their groups, all 10 languages. Used by the Form progress card and the
   read-back card. Keys are "f_" plus the field id. Official terms (PAN, GSTIN, IFSC, NIC, ITR) stay as they are. */
(function () {
  "use strict";

  const S = (window.Udyam = window.Udyam || {}).strings = window.Udyam.strings || {};
  const ADD = {
    en: {
      grpIdentity: "Identity", grpPanMoney: "PAN & money", grpBusiness: "Business", grpAddress: "Address", grpOther: "Bank & other",
      f_aadhaar: "Aadhaar", f_name: "Name", f_mobile: "Mobile", f_email: "Email", f_social_category: "Social category",
      f_gender: "Gender", f_divyang: "Divyang",
      f_organisation_type: "Org type", f_pan: "PAN", f_pan_name: "PAN name", f_pan_dob: "PAN DOB", f_itr_filed: "ITR filed",
      f_gstin: "GSTIN", f_investment: "Investment (₹)", f_turnover: "Turnover (₹)",
      f_business_name: "Enterprise name", f_incorporation_date: "Inc. date", f_start_date: "Start date",
      f_activity: "Major activity", f_nic_code: "NIC code",
      f_workers_male: "Male staff", f_workers_female: "Female staff", f_workers_other: "Other staff",
      f_address_flat: "Flat / door", f_address_premises: "Premises", f_address_village: "Village / town",
      f_address_block: "Block", f_address_road: "Road / street", f_address_city: "City", f_pin: "PIN code",
      f_state: "State", f_district: "District",
      f_bank_name: "Bank name", f_ifsc: "IFSC", f_bank_account: "Bank account",
      months: "January, February, March, April, May, June, July, August, September, October, November, December"
    },
    hi: {
      grpIdentity: "पहचान", grpPanMoney: "पैन और पैसा", grpBusiness: "व्यवसाय", grpAddress: "पता", grpOther: "बैंक और अन्य",
      f_aadhaar: "आधार", f_name: "नाम", f_mobile: "मोबाइल", f_email: "ईमेल", f_social_category: "सामाजिक वर्ग",
      f_gender: "लिंग", f_divyang: "दिव्यांग",
      f_organisation_type: "संगठन का प्रकार", f_pan: "पैन", f_pan_name: "पैन पर नाम", f_pan_dob: "पैन पर जन्म तिथि",
      f_itr_filed: "ITR भरा", f_gstin: "GSTIN", f_investment: "निवेश (₹)", f_turnover: "टर्नओवर (₹)",
      f_business_name: "उद्यम का नाम", f_incorporation_date: "स्थापना की तारीख", f_start_date: "काम शुरू होने की तारीख",
      f_activity: "मुख्य काम", f_nic_code: "NIC कोड",
      f_workers_male: "पुरुष कर्मचारी", f_workers_female: "महिला कर्मचारी", f_workers_other: "अन्य कर्मचारी",
      f_address_flat: "फ़्लैट / मकान नंबर", f_address_premises: "भवन / परिसर", f_address_village: "गाँव / कस्बा",
      f_address_block: "ब्लॉक", f_address_road: "सड़क / गली", f_address_city: "शहर", f_pin: "पिन कोड",
      f_state: "राज्य", f_district: "ज़िला",
      f_bank_name: "बैंक का नाम", f_ifsc: "IFSC", f_bank_account: "बैंक खाता",
      months: "जनवरी, फ़रवरी, मार्च, अप्रैल, मई, जून, जुलाई, अगस्त, सितंबर, अक्टूबर, नवंबर, दिसंबर"
    },
    gu: {
      grpIdentity: "ઓળખ", grpPanMoney: "PAN અને પૈસા", grpBusiness: "વ્યવસાય", grpAddress: "સરનામું", grpOther: "બેંક અને અન્ય",
      f_aadhaar: "આધાર", f_name: "નામ", f_mobile: "મોબાઇલ", f_email: "ઈમેલ", f_social_category: "સામાજિક વર્ગ",
      f_gender: "લિંગ", f_divyang: "દિવ્યાંગ",
      f_organisation_type: "સંસ્થાનો પ્રકાર", f_pan: "PAN", f_pan_name: "PAN પરનું નામ", f_pan_dob: "PAN પર જન્મ તારીખ",
      f_itr_filed: "ITR ભર્યું", f_gstin: "GSTIN", f_investment: "રોકાણ (₹)", f_turnover: "ટર્નઓવર (₹)",
      f_business_name: "ઉદ્યમનું નામ", f_incorporation_date: "સ્થાપનાની તારીખ", f_start_date: "કામ શરૂ થયાની તારીખ",
      f_activity: "મુખ્ય પ્રવૃત્તિ", f_nic_code: "NIC કોડ",
      f_workers_male: "પુરુષ કર્મચારી", f_workers_female: "મહિલા કર્મચારી", f_workers_other: "અન્ય કર્મચારી",
      f_address_flat: "ફ્લેટ / મકાન નંબર", f_address_premises: "મકાન / પરિસર", f_address_village: "ગામ / નગર",
      f_address_block: "બ્લોક", f_address_road: "રસ્તો / શેરી", f_address_city: "શહેર", f_pin: "પિન કોડ",
      f_state: "રાજ્ય", f_district: "જિલ્લો",
      f_bank_name: "બેંકનું નામ", f_ifsc: "IFSC", f_bank_account: "બેંક ખાતું",
      months: "જાન્યુઆરી, ફેબ્રુઆરી, માર્ચ, એપ્રિલ, મે, જૂન, જુલાઈ, ઑગસ્ટ, સપ્ટેમ્બર, ઑક્ટોબર, નવેમ્બર, ડિસેમ્બર"
    },
    bn: {
      grpIdentity: "পরিচয়", grpPanMoney: "PAN ও টাকা", grpBusiness: "ব্যবসা", grpAddress: "ঠিকানা", grpOther: "ব্যাংক ও অন্যান্য",
      f_aadhaar: "আধার", f_name: "নাম", f_mobile: "মোবাইল", f_email: "ইমেল", f_social_category: "সামাজিক শ্রেণি",
      f_gender: "লিঙ্গ", f_divyang: "দিব্যাঙ্গ",
      f_organisation_type: "সংস্থার ধরন", f_pan: "PAN", f_pan_name: "PAN-এ নাম", f_pan_dob: "PAN-এ জন্মতারিখ",
      f_itr_filed: "ITR জমা", f_gstin: "GSTIN", f_investment: "বিনিয়োগ (₹)", f_turnover: "টার্নওভার (₹)",
      f_business_name: "উদ্যমের নাম", f_incorporation_date: "প্রতিষ্ঠার তারিখ", f_start_date: "কাজ শুরুর তারিখ",
      f_activity: "প্রধান কাজ", f_nic_code: "NIC কোড",
      f_workers_male: "পুরুষ কর্মী", f_workers_female: "মহিলা কর্মী", f_workers_other: "অন্যান্য কর্মী",
      f_address_flat: "ফ্ল্যাট / বাড়ির নম্বর", f_address_premises: "ভবন / প্রাঙ্গণ", f_address_village: "গ্রাম / মফস্বল",
      f_address_block: "ব্লক", f_address_road: "রাস্তা / গলি", f_address_city: "শহর", f_pin: "পিন কোড",
      f_state: "রাজ্য", f_district: "জেলা",
      f_bank_name: "ব্যাংকের নাম", f_ifsc: "IFSC", f_bank_account: "ব্যাংক অ্যাকাউন্ট",
      months: "জানুয়ারি, ফেব্রুয়ারি, মার্চ, এপ্রিল, মে, জুন, জুলাই, আগস্ট, সেপ্টেম্বর, অক্টোবর, নভেম্বর, ডিসেম্বর"
    },
    mr: {
      grpIdentity: "ओळख", grpPanMoney: "PAN आणि पैसा", grpBusiness: "व्यवसाय", grpAddress: "पत्ता", grpOther: "बँक आणि इतर",
      f_aadhaar: "आधार", f_name: "नाव", f_mobile: "मोबाइल", f_email: "ईमेल", f_social_category: "सामाजिक प्रवर्ग",
      f_gender: "लिंग", f_divyang: "दिव्यांग",
      f_organisation_type: "संस्थेचा प्रकार", f_pan: "PAN", f_pan_name: "PAN वरील नाव", f_pan_dob: "PAN वरील जन्मतारीख",
      f_itr_filed: "ITR भरला", f_gstin: "GSTIN", f_investment: "गुंतवणूक (₹)", f_turnover: "उलाढाल (₹)",
      f_business_name: "उद्यमाचे नाव", f_incorporation_date: "स्थापनेची तारीख", f_start_date: "काम सुरू केल्याची तारीख",
      f_activity: "मुख्य काम", f_nic_code: "NIC कोड",
      f_workers_male: "पुरुष कर्मचारी", f_workers_female: "महिला कर्मचारी", f_workers_other: "इतर कर्मचारी",
      f_address_flat: "फ्लॅट / घर क्रमांक", f_address_premises: "इमारत / परिसर", f_address_village: "गाव / नगर",
      f_address_block: "ब्लॉक", f_address_road: "रस्ता / गल्ली", f_address_city: "शहर", f_pin: "पिन कोड",
      f_state: "राज्य", f_district: "जिल्हा",
      f_bank_name: "बँकेचे नाव", f_ifsc: "IFSC", f_bank_account: "बँक खाते",
      months: "जानेवारी, फेब्रुवारी, मार्च, एप्रिल, मे, जून, जुलै, ऑगस्ट, सप्टेंबर, ऑक्टोबर, नोव्हेंबर, डिसेंबर"
    },
    pa: {
      grpIdentity: "ਪਛਾਣ", grpPanMoney: "PAN ਅਤੇ ਪੈਸਾ", grpBusiness: "ਕਾਰੋਬਾਰ", grpAddress: "ਪਤਾ", grpOther: "ਬੈਂਕ ਅਤੇ ਹੋਰ",
      f_aadhaar: "ਆਧਾਰ", f_name: "ਨਾਮ", f_mobile: "ਮੋਬਾਈਲ", f_email: "ਈਮੇਲ", f_social_category: "ਸਮਾਜਿਕ ਵਰਗ",
      f_gender: "ਲਿੰਗ", f_divyang: "ਦਿਵਿਆਂਗ",
      f_organisation_type: "ਸੰਸਥਾ ਦੀ ਕਿਸਮ", f_pan: "PAN", f_pan_name: "PAN 'ਤੇ ਨਾਮ", f_pan_dob: "PAN 'ਤੇ ਜਨਮ ਮਿਤੀ",
      f_itr_filed: "ITR ਭਰੀ", f_gstin: "GSTIN", f_investment: "ਨਿਵੇਸ਼ (₹)", f_turnover: "ਟਰਨਓਵਰ (₹)",
      f_business_name: "ਉਦਯਮ ਦਾ ਨਾਮ", f_incorporation_date: "ਸਥਾਪਨਾ ਦੀ ਤਾਰੀਖ", f_start_date: "ਕੰਮ ਸ਼ੁਰੂ ਹੋਣ ਦੀ ਤਾਰੀਖ",
      f_activity: "ਮੁੱਖ ਕੰਮ", f_nic_code: "NIC ਕੋਡ",
      f_workers_male: "ਮਰਦ ਕਾਮੇ", f_workers_female: "ਔਰਤ ਕਾਮੇ", f_workers_other: "ਹੋਰ ਕਾਮੇ",
      f_address_flat: "ਫਲੈਟ / ਮਕਾਨ ਨੰਬਰ", f_address_premises: "ਇਮਾਰਤ / ਅਹਾਤਾ", f_address_village: "ਪਿੰਡ / ਕਸਬਾ",
      f_address_block: "ਬਲਾਕ", f_address_road: "ਸੜਕ / ਗਲੀ", f_address_city: "ਸ਼ਹਿਰ", f_pin: "ਪਿੰਨ ਕੋਡ",
      f_state: "ਰਾਜ", f_district: "ਜ਼ਿਲ੍ਹਾ",
      f_bank_name: "ਬੈਂਕ ਦਾ ਨਾਮ", f_ifsc: "IFSC", f_bank_account: "ਬੈਂਕ ਖਾਤਾ",
      months: "ਜਨਵਰੀ, ਫ਼ਰਵਰੀ, ਮਾਰਚ, ਅਪ੍ਰੈਲ, ਮਈ, ਜੂਨ, ਜੁਲਾਈ, ਅਗਸਤ, ਸਤੰਬਰ, ਅਕਤੂਬਰ, ਨਵੰਬਰ, ਦਸੰਬਰ"
    },
    kn: {
      grpIdentity: "ಗುರುತು", grpPanMoney: "PAN ಮತ್ತು ಹಣ", grpBusiness: "ವ್ಯಾಪಾರ", grpAddress: "ವಿಳಾಸ", grpOther: "ಬ್ಯಾಂಕ್ ಮತ್ತು ಇತರೆ",
      f_aadhaar: "ಆಧಾರ್", f_name: "ಹೆಸರು", f_mobile: "ಮೊಬೈಲ್", f_email: "ಇಮೇಲ್", f_social_category: "ಸಾಮಾಜಿಕ ವರ್ಗ",
      f_gender: "ಲಿಂಗ", f_divyang: "ದಿವ್ಯಾಂಗ",
      f_organisation_type: "ಸಂಸ್ಥೆಯ ಪ್ರಕಾರ", f_pan: "PAN", f_pan_name: "PAN ನಲ್ಲಿರುವ ಹೆಸರು", f_pan_dob: "PAN ನಲ್ಲಿರುವ ಜನ್ಮ ದಿನಾಂಕ",
      f_itr_filed: "ITR ಸಲ್ಲಿಕೆ", f_gstin: "GSTIN", f_investment: "ಹೂಡಿಕೆ (₹)", f_turnover: "ವಹಿವಾಟು (₹)",
      f_business_name: "ಉದ್ಯಮದ ಹೆಸರು", f_incorporation_date: "ಸ್ಥಾಪನೆಯ ದಿನಾಂಕ", f_start_date: "ಕೆಲಸ ಆರಂಭಿಸಿದ ದಿನಾಂಕ",
      f_activity: "ಮುಖ್ಯ ಚಟುವಟಿಕೆ", f_nic_code: "NIC ಕೋಡ್",
      f_workers_male: "ಪುರುಷ ನೌಕರರು", f_workers_female: "ಮಹಿಳಾ ನೌಕರರು", f_workers_other: "ಇತರ ನೌಕರರು",
      f_address_flat: "ಫ್ಲಾಟ್ / ಮನೆ ಸಂಖ್ಯೆ", f_address_premises: "ಕಟ್ಟಡ / ಆವರಣ", f_address_village: "ಗ್ರಾಮ / ಪಟ್ಟಣ",
      f_address_block: "ಬ್ಲಾಕ್", f_address_road: "ರಸ್ತೆ / ಬೀದಿ", f_address_city: "ನಗರ", f_pin: "ಪಿನ್ ಕೋಡ್",
      f_state: "ರಾಜ್ಯ", f_district: "ಜಿಲ್ಲೆ",
      f_bank_name: "ಬ್ಯಾಂಕ್ ಹೆಸರು", f_ifsc: "IFSC", f_bank_account: "ಬ್ಯಾಂಕ್ ಖಾತೆ",
      months: "ಜನವರಿ, ಫೆಬ್ರವರಿ, ಮಾರ್ಚ್, ಏಪ್ರಿಲ್, ಮೇ, ಜೂನ್, ಜುಲೈ, ಆಗಸ್ಟ್, ಸೆಪ್ಟೆಂಬರ್, ಅಕ್ಟೋಬರ್, ನವೆಂಬರ್, ಡಿಸೆಂಬರ್"
    },
    te: {
      grpIdentity: "గుర్తింపు", grpPanMoney: "PAN మరియు డబ్బు", grpBusiness: "వ్యాపారం", grpAddress: "చిరునామా", grpOther: "బ్యాంక్ మరియు ఇతరాలు",
      f_aadhaar: "ఆధార్", f_name: "పేరు", f_mobile: "మొబైల్", f_email: "ఇమెయిల్", f_social_category: "సామాజిక వర్గం",
      f_gender: "లింగం", f_divyang: "దివ్యాంగులు",
      f_organisation_type: "సంస్థ రకం", f_pan: "PAN", f_pan_name: "PAN పై పేరు", f_pan_dob: "PAN పై పుట్టిన తేదీ",
      f_itr_filed: "ITR దాఖలు", f_gstin: "GSTIN", f_investment: "పెట్టుబడి (₹)", f_turnover: "టర్నోవర్ (₹)",
      f_business_name: "సంస్థ పేరు", f_incorporation_date: "స్థాపన తేదీ", f_start_date: "పని ప్రారంభించిన తేదీ",
      f_activity: "ప్రధాన కార్యకలాపం", f_nic_code: "NIC కోడ్",
      f_workers_male: "పురుష ఉద్యోగులు", f_workers_female: "మహిళా ఉద్యోగులు", f_workers_other: "ఇతర ఉద్యోగులు",
      f_address_flat: "ఫ్లాట్ / ఇంటి నంబర్", f_address_premises: "భవనం / ఆవరణ", f_address_village: "గ్రామం / పట్టణం",
      f_address_block: "బ్లాక్", f_address_road: "రోడ్డు / వీధి", f_address_city: "నగరం", f_pin: "పిన్ కోడ్",
      f_state: "రాష్ట్రం", f_district: "జిల్లా",
      f_bank_name: "బ్యాంక్ పేరు", f_ifsc: "IFSC", f_bank_account: "బ్యాంక్ ఖాతా",
      months: "జనవరి, ఫిబ్రవరి, మార్చి, ఏప్రిల్, మే, జూన్, జులై, ఆగస్టు, సెప్టెంబర్, అక్టోబర్, నవంబర్, డిసెంబర్"
    },
    ta: {
      grpIdentity: "அடையாளம்", grpPanMoney: "PAN மற்றும் பணம்", grpBusiness: "தொழில்", grpAddress: "முகவரி", grpOther: "வங்கி மற்றும் பிற",
      f_aadhaar: "ஆதார்", f_name: "பெயர்", f_mobile: "மொபைல்", f_email: "மின்னஞ்சல்", f_social_category: "சமூகப் பிரிவு",
      f_gender: "பாலினம்", f_divyang: "மாற்றுத்திறனாளி",
      f_organisation_type: "நிறுவன வகை", f_pan: "PAN", f_pan_name: "PAN-இல் உள்ள பெயர்", f_pan_dob: "PAN-இல் உள்ள பிறந்த தேதி",
      f_itr_filed: "ITR தாக்கல்", f_gstin: "GSTIN", f_investment: "முதலீடு (₹)", f_turnover: "விற்றுமுதல் (₹)",
      f_business_name: "நிறுவனப் பெயர்", f_incorporation_date: "நிறுவப்பட்ட தேதி", f_start_date: "தொழில் தொடங்கிய தேதி",
      f_activity: "முக்கியத் தொழில்", f_nic_code: "NIC குறியீடு",
      f_workers_male: "ஆண் பணியாளர்கள்", f_workers_female: "பெண் பணியாளர்கள்", f_workers_other: "பிற பணியாளர்கள்",
      f_address_flat: "பிளாட் / கதவு எண்", f_address_premises: "கட்டடம் / வளாகம்", f_address_village: "கிராமம் / ஊர்",
      f_address_block: "வட்டாரம்", f_address_road: "சாலை / தெரு", f_address_city: "நகரம்", f_pin: "பின் கோடு",
      f_state: "மாநிலம்", f_district: "மாவட்டம்",
      f_bank_name: "வங்கியின் பெயர்", f_ifsc: "IFSC", f_bank_account: "வங்கிக் கணக்கு",
      months: "ஜனவரி, பிப்ரவரி, மார்ச், ஏப்ரல், மே, ஜூன், ஜூலை, ஆகஸ்ட், செப்டம்பர், அக்டோபர், நவம்பர், டிசம்பர்"
    },
    ml: {
      grpIdentity: "തിരിച്ചറിയൽ", grpPanMoney: "PAN, പണം", grpBusiness: "ബിസിനസ്", grpAddress: "വിലാസം", grpOther: "ബാങ്കും മറ്റുള്ളവയും",
      f_aadhaar: "ആധാർ", f_name: "പേര്", f_mobile: "മൊബൈൽ", f_email: "ഇമെയിൽ", f_social_category: "സാമൂഹിക വിഭാഗം",
      f_gender: "ലിംഗം", f_divyang: "ഭിന്നശേഷി",
      f_organisation_type: "സ്ഥാപനത്തിന്റെ തരം", f_pan: "PAN", f_pan_name: "PAN-ലെ പേര്", f_pan_dob: "PAN-ലെ ജനനത്തീയതി",
      f_itr_filed: "ITR ഫയൽ ചെയ്തു", f_gstin: "GSTIN", f_investment: "നിക്ഷേപം (₹)", f_turnover: "വിറ്റുവരവ് (₹)",
      f_business_name: "സംരംഭത്തിന്റെ പേര്", f_incorporation_date: "സ്ഥാപിച്ച തീയതി", f_start_date: "പ്രവർത്തനം തുടങ്ങിയ തീയതി",
      f_activity: "പ്രധാന പ്രവർത്തനം", f_nic_code: "NIC കോഡ്",
      f_workers_male: "പുരുഷ ജീവനക്കാർ", f_workers_female: "സ്ത്രീ ജീവനക്കാർ", f_workers_other: "മറ്റ് ജീവനക്കാർ",
      f_address_flat: "ഫ്ലാറ്റ് / വീട്ടു നമ്പർ", f_address_premises: "കെട്ടിടം / പരിസരം", f_address_village: "ഗ്രാമം / പട്ടണം",
      f_address_block: "ബ്ലോക്ക്", f_address_road: "റോഡ് / തെരുവ്", f_address_city: "നഗരം", f_pin: "പിൻ കോഡ്",
      f_state: "സംസ്ഥാനം", f_district: "ജില്ല",
      f_bank_name: "ബാങ്കിന്റെ പേര്", f_ifsc: "IFSC", f_bank_account: "ബാങ്ക് അക്കൗണ്ട്",
      months: "ജനുവരി, ഫെബ്രുവരി, മാർച്ച്, ഏപ്രിൽ, മേയ്, ജൂൺ, ജൂലൈ, ഓഗസ്റ്റ്, സെപ്റ്റംബർ, ഒക്‌ടോബർ, നവംബർ, ഡിസംബർ"
    }
  };
  Object.keys(ADD).forEach((code) => {
    S[code] = Object.assign(S[code] || {}, ADD[code]);
  });
})();
