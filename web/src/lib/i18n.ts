import type { Category } from "./types";

export type UiLang = "en" | "hi";

export interface CategoryMeta {
  key: Category;
  slaHours: number;
  label: Record<UiLang, string>;
  hint: Record<UiLang, string>;
}

export const CATEGORIES: CategoryMeta[] = [
  {
    key: "garbage",
    slaHours: 12,
    label: { en: "Garbage & Waste", hi: "कचरा और गंदगी" },
    hint: { en: "Overflowing bin or pile", hi: "कचरे का ढेर या बदबू" },
  },
  {
    key: "water_sewage",
    slaHours: 24,
    label: { en: "Water & Sewage", hi: "पानी और सीवर" },
    hint: { en: "Pipe leak, drain, or open manhole", hi: "पाइप लीकेज, नाली या खुला मैनहोल" },
  },
  {
    key: "pothole",
    slaHours: 72,
    label: { en: "Road & Pothole", hi: "सड़क और गड्ढा" },
    hint: { en: "Damaged road or deep pothole", hi: "टूटी सड़क या गहरा गड्ढा" },
  },
  {
    key: "streetlight",
    slaHours: 48,
    label: { en: "Streetlight", hi: "स्ट्रीटलाइट" },
    hint: { en: "Dark street or hanging wire", hi: "बंद लाइट या लटकता तार" },
  },
  {
    key: "other",
    slaHours: 72,
    label: { en: "Other Civic Issue", hi: "अन्य समस्या" },
    hint: { en: "Any other municipal issue", hi: "कोई अन्य नागरिक समस्या" },
  },
];

export const COPY = {
  appTitle: { en: "Kanpur Citizen Grievance", hi: "कानपुर नागरिक शिकायत" },
  appSubtitle: {
    en: "Report an issue in 5 easy steps",
    hi: "5 आसान चरणों में समस्या दर्ज करें",
  },
  styleguideLink: { en: "Styleguide", hi: "स्टाइलगाइड" },
  stepOf: { en: "Step", hi: "चरण" },
  steps: {
    1: { en: "Location", hi: "स्थान" },
    2: { en: "Problem", hi: "समस्या" },
    3: { en: "Photo", hi: "फोटो" },
    4: { en: "Verify & Submit", hi: "सत्यापन और भेजें" },
    5: { en: "Done", hi: "पूर्ण" },
  },
  back: { en: "Back", hi: "पीछे" },
  next: { en: "Next", hi: "आगे बढ़ें" },

  // Step 1
  locTitle: { en: "Where is the problem?", hi: "समस्या कहाँ है?" },
  locSubtitle: {
    en: "Tap 'Use my location' or drag the pin on the map.",
    hi: "'मेरा स्थान चुनें' दबाएँ या मैप पर पिन खिसकाएँ।",
  },
  useMyLocation: { en: "Use my location", hi: "मेरा स्थान चुनें" },
  locating: { en: "Finding your GPS...", hi: "आपका स्थान खोजा जा रहा है..." },
  gpsDenied: {
    en: "Location permission was denied. Please tap or drag the pin on the map, or enter coordinates below.",
    hi: "लोकेशन की अनुमति नहीं मिली। कृपया मैप पर पिन खिसकाएँ या नीचे निर्देशांक भरें।",
  },
  gpsTimeout: {
    en: "GPS took too long to respond. You can place the pin manually on the map.",
    hi: "GPS से समय पर जानकारी नहीं मिली। कृपया मैप पर पिन हाथ से लगाएँ।",
  },
  gpsUnsupported: {
    en: "GPS is not available in this browser. Please place the pin on the map.",
    hi: "इस ब्राउज़र में GPS उपलब्ध नहीं है। कृपया मैप पर पिन लगाएँ।",
  },
  lowGpsWarning: {
    en: "Low GPS accuracy (~{m} m). Please zoom in and drag the pin to the exact spot.",
    hi: "GPS सटीकता कम है (~{m} मीटर)। कृपया ज़ूम करके पिन को सही जगह ले जाएँ।",
  },
  manualPinNote: {
    en: "Manual pin placed (no GPS accuracy recorded).",
    hi: "पिन हाथ से लगाया गया है (GPS सटीकता दर्ज नहीं)।",
  },
  latLabel: { en: "Latitude", hi: "अक्षांश (Lat)" },
  lngLabel: { en: "Longitude", hi: "देशांतर (Lng)" },
  wardChecking: { en: "Checking ward...", hi: "वार्ड जाँचा जा रहा है..." },
  wardLabel: { en: "Detected Ward", hi: "पहचाना गया वार्ड" },
  wardUnassigned: {
    en: "Outside mapped wards — will be saved as Unassigned.",
    hi: "नक्शे के वार्डों से बाहर — 'असाइन नहीं' के रूप में दर्ज होगा।",
  },
  sampleBadge: { en: "SAMPLE", hi: "SAMPLE" },

  // Step 2
  probTitle: { en: "What is the problem?", hi: "समस्या क्या है?" },
  probSubtitle: {
    en: "Choose a category and describe the issue by typing or speaking.",
    hi: "श्रेणी चुनें और लिखकर या बोलकर समस्या बताएँ।",
  },
  categoryLegend: { en: "Choose problem category", hi: "समस्या की श्रेणी चुनें" },
  slaHoursSuffix: { en: "h SLA", hi: "घंटे SLA" },
  voiceHeading: { en: "Voice typing", hi: "बोलकर लिखें" },
  voiceLangLabel: { en: "Speech language", hi: "बोलने की भाषा" },
  voiceLangHi: { en: "Hindi (हिन्दी)", hi: "हिन्दी (देवनागरी)" },
  voiceLangEn: { en: "English (India)", hi: "अंग्रेज़ी (भारत)" },
  micStart: { en: "Speak problem", hi: "बोलकर दर्ज करें" },
  micStop: { en: "Stop listening", hi: "सुनना बंद करें" },
  micListening: {
    en: "Listening... speak clearly. You can edit the text afterward.",
    hi: "सुन रहे हैं... साफ़ बोलें। आप बाद में लिखावट बदल सकते हैं।",
  },
  micUnsupported: {
    en: "Voice typing is not supported in this browser. Please type your complaint below.",
    hi: "इस ब्राउज़र में बोलकर लिखने की सुविधा उपलब्ध नहीं है। कृपया नीचे टाइप करें।",
  },
  micDenied: {
    en: "Microphone permission was denied. Please type your complaint below.",
    hi: "माइक की अनुमति नहीं मिली। कृपया नीचे अपनी शिकायत टाइप करें।",
  },
  micError: {
    en: "Could not hear clearly. Try again or type below.",
    hi: "आवाज़ साफ़ नहीं मिली। फिर कोशिश करें या नीचे टाइप करें।",
  },
  textLabel: { en: "Describe the problem", hi: "समस्या का विवरण लिखें" },
  textPlaceholder: {
    en: "Example: Open manhole near school gate, water overflowing...",
    hi: "उदाहरण: स्कूल गेट के पास खुला मैनहोल है और पानी भर रहा है...",
  },
  textHint: {
    en: "Optional if you attach a clear photo on the next step.",
    hi: "यदि अगले चरण में स्पष्ट फोटो जोड़ते हैं तो लिखना वैकल्पिक है।",
  },
  needTextOrPhoto: {
    en: "Please write a short description or add a photo in the next step.",
    hi: "कृपया थोड़ा विवरण लिखें या अगले चरण में फोटो जोड़ें।",
  },

  // Step 3
  photoTitle: { en: "Add a photo (optional)", hi: "फोटो जोड़ें (वैकल्पिक)" },
  photoSubtitle: {
    en: "A photo helps officers locate and verify the fix faster. Large photos are compressed automatically.",
    hi: "फोटो से अधिकारियों को समस्या ढूँढने में मदद मिलती है। बड़ी फोटो अपने-आप छोटी हो जाएगी।",
  },
  choosePhoto: { en: "Choose or take photo", hi: "फोटो चुनें या खींचें" },
  changePhoto: { en: "Change photo", hi: "फोटो बदलें" },
  removePhoto: { en: "Remove photo", hi: "फोटो हटाएँ" },
  skipPhoto: { en: "Skip photo & Continue", hi: "बिना फोटो आगे बढ़ें" },
  compressingPhoto: { en: "Optimizing photo...", hi: "फोटो तैयार की जा रही है..." },
  compressedNote: {
    en: "Compressed from {orig} KB to {final} KB (EXIF will be stripped on upload).",
    hi: "{orig} KB से {final} KB में बदला गया (अपलोड पर लोकेशन डेटा हटा दिया जाएगा)।",
  },
  unsupportedPhoto: {
    en: "Unsupported file. Please choose a JPEG, PNG, or WEBP image.",
    hi: "अमान्य फ़ाइल। कृपया JPEG, PNG या WEBP फोटो चुनें।",
  },
  photoTooLargeAfterCompress: {
    en: "Photo is still larger than 8 MB after compression. Please pick a smaller image.",
    hi: "कम्प्रेशन के बाद भी फोटो 8 MB से बड़ी है। कृपया दूसरी फोटो चुनें।",
  },
  missingBothOnPhotoStep: {
    en: "You left the description empty, so please attach a photo or go back and write a short description.",
    hi: "आपने विवरण खाली छोड़ा है, इसलिए कृपया फोटो जोड़ें या पीछे जाकर विवरण लिखें।",
  },

  // Step 4
  reviewTitle: { en: "Review and Verify Phone", hi: "जाँचें और फ़ोन सत्यापित करें" },
  reviewSubtitle: {
    en: "Check your details and confirm your phone number with an OTP to submit.",
    hi: "विवरण जाँचें और शिकायत भेजने के लिए OTP से अपना फ़ोन सत्यापित करें।",
  },
  summaryLocation: { en: "Location", hi: "स्थान" },
  summaryCategory: { en: "Category", hi: "श्रेणी" },
  summaryText: { en: "Description", hi: "विवरण" },
  summaryPhotoOnly: { en: "Photo attached (no text)", hi: "केवल फोटो संलग्न" },
  summaryPhoto: { en: "Photo", hi: "फोटो" },
  summaryNoPhoto: { en: "No photo attached", hi: "कोई फोटो नहीं" },
  phoneLabel: { en: "Mobile Number", hi: "मोबाइल नंबर" },
  phoneHint: { en: "10-digit Indian mobile number", hi: "10 अंकों का भारतीय मोबाइल नंबर" },
  sendOtp: { en: "Send OTP", hi: "OTP भेजें" },
  resendOtp: { en: "Resend OTP", hi: "OTP फिर भेजें" },
  resendIn: { en: "Resend in {s}s", hi: "{s} सेकंड में फिर भेजें" },
  otpLabel: { en: "Enter OTP", hi: "OTP दर्ज करें" },
  otpSentBanner: {
    en: "OTP requested for {phone}.",
    hi: "{phone} के लिए OTP भेजा गया।",
  },
  demoOtpNote: {
    en: "Demo mode is enabled: use code 000000.",
    hi: "डेमो मोड चालू है: कोड 000000 का उपयोग करें।",
  },
  submitReport: { en: "Verify & Submit Report", hi: "सत्यापित करें और शिकायत भेजें" },
  submittingReport: { en: "Submitting...", hi: "भेजा जा रहा है..." },
  retrySubmit: { en: "Retry Submit", hi: "फिर से भेजें" },
  networkSavedNote: {
    en: "Your draft and idempotency key are safely saved. Retrying will not create duplicates.",
    hi: "आपका ड्राफ़्ट सुरक्षित है। दोबारा भेजने से डुप्लीकेट शिकायत नहीं बनेगी।",
  },

  // Step 5
  successTitle: { en: "Complaint Submitted!", hi: "शिकायत दर्ज हो गई!" },
  successSubtitle: {
    en: "Save your tracking link to check progress and verify the repair.",
    hi: "स्थिति देखने और मरम्मत सत्यापित करने के लिए अपना ट्रैकिंग लिंक संभाल कर रखें।",
  },
  trackingTokenLabel: { en: "Tracking Token", hi: "ट्रैकिंग टोकन" },
  openTracking: { en: "Open Tracking Page", hi: "ट्रैकिंग पेज खोलें" },
  copyTrackingLink: { en: "Copy Tracking Link", hi: "ट्रैकिंग लिंक कॉपी करें" },
  copied: { en: "Copied!", hi: "कॉपी हो गया!" },
  submitAnother: { en: "Submit Another Report", hi: "नई शिकायत दर्ज करें" },
  aiSummaryLabel: { en: "Summary", hi: "सारांश" },
  draftRestoredToast: {
    en: "Previous unsent draft restored.",
    hi: "पिछला अधूरा ड्राफ़्ट वापस लोड किया गया।",
  },
} as const;
