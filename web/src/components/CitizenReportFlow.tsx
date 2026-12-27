"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
} from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Camera,
  Check,
  CheckCircle2,
  Construction,
  Copy,
  Crosshair,
  Droplets,
  ExternalLink,
  FileWarning,
  Landmark,
  Languages,
  Lightbulb,
  MapPin,
  Mic,
  MicOff,
  Palette,
  RefreshCw,
  Send,
  Trash2,
  Upload,
} from "lucide-react";
import {
  Button,
  Card,
  ErrorState,
  Input,
  Skeleton,
  StatusBadge,
  Toast,
  UrgencyBadge,
} from "@/components/ui";
import {
  ApiClientError,
  checkApiHealth,
  lookupWard,
  requestOtp,
  submitComplaint,
  verifyOtp,
} from "@/lib/api";
import { CATEGORIES, COPY, type UiLang } from "@/lib/i18n";
import { dataUrlToFile, processSelectedPhoto } from "@/lib/imageCompression";
import type {
  Category,
  ComplaintCreateResponse,
  WardLookupResponse,
} from "@/lib/types";

const LocationPickerMap = dynamic(
  () =>
    import("@/components/LocationPickerMap").then(
      (mod) => mod.LocationPickerMap
    ),
  {
    ssr: false,
    loading: () => <Skeleton className="h-64 w-full sm:h-72" />,
  }
);

const DRAFT_STORAGE_KEY = "kanpur_grievance_draft_v1";
const DEFAULT_KANPUR_LAT = 26.4499;
const DEFAULT_KANPUR_LNG = 80.3319;
const LOW_GPS_THRESHOLD_M = 100;
const RESEND_COOLDOWN_SECONDS = 30;
const MAX_TEXT_CHARS = 4000;

type StepNumber = 1 | 2 | 3 | 4 | 5;
type SpeechLang = "hi-IN" | "en-IN";

interface StoredDraft {
  step: StepNumber;
  lang: UiLang;
  lat: number;
  lng: number;
  gpsAccuracyM: number | null;
  category: Category;
  text: string;
  speechLang: SpeechLang;
  photoDataUrl: string | null;
  photoName: string | null;
  photoCompressionInfo: { origKb: number; finalKb: number } | null;
  phone: string;
  idempotencyKey: string;
}

interface SpeechRecognitionInstance {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: {
    length: number;
    [index: number]: {
      isFinal: boolean;
      0: { transcript: string };
    };
  };
}

function generateIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `draft-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function categoryIcon(key: Category) {
  switch (key) {
    case "garbage":
      return <Trash2 className="h-5 w-5 shrink-0" aria-hidden="true" />;
    case "water_sewage":
      return <Droplets className="h-5 w-5 shrink-0" aria-hidden="true" />;
    case "pothole":
      return <Construction className="h-5 w-5 shrink-0" aria-hidden="true" />;
    case "streetlight":
      return <Lightbulb className="h-5 w-5 shrink-0" aria-hidden="true" />;
    default:
      return <FileWarning className="h-5 w-5 shrink-0" aria-hidden="true" />;
  }
}

export function CitizenReportFlow() {
  const [hydrated, setHydrated] = useState(false);
  const [lang, setLang] = useState<UiLang>("en");
  const [step, setStep] = useState<StepNumber>(1);
  const [restoredNotice, setRestoredNotice] = useState(false);

  // Step 1: Location state
  const [lat, setLat] = useState<number>(DEFAULT_KANPUR_LAT);
  const [lng, setLng] = useState<number>(DEFAULT_KANPUR_LNG);
  const [latInput, setLatInput] = useState<string>(DEFAULT_KANPUR_LAT.toFixed(6));
  const [lngInput, setLngInput] = useState<string>(DEFAULT_KANPUR_LNG.toFixed(6));
  const [gpsAccuracyM, setGpsAccuracyM] = useState<number | null>(null);
  const [locating, setLocating] = useState(false);
  const [gpsNotice, setGpsNotice] = useState<string | null>(null);
  const [wardLookup, setWardLookup] = useState<WardLookupResponse | null>(null);
  const [wardLoading, setWardLoading] = useState(false);
  const [wardError, setWardError] = useState<string | null>(null);

  // Step 2: Problem state
  const [category, setCategory] = useState<Category>("pothole");
  const [text, setText] = useState("");
  const [speechLang, setSpeechLang] = useState<SpeechLang>("hi-IN");
  const [speechSupported, setSpeechSupported] = useState(false);
  const [listening, setListening] = useState(false);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [step2Error, setStep2Error] = useState<string | null>(null);
  const recognitionRef = useRef<SpeechRecognitionInstance | null>(null);

  // Step 3: Photo state
  const [photoFile, setPhotoFile] = useState<File | null>(null);
  const [photoDataUrl, setPhotoDataUrl] = useState<string | null>(null);
  const [photoName, setPhotoName] = useState<string | null>(null);
  const [photoCompressing, setPhotoCompressing] = useState(false);
  const [photoCompressionInfo, setPhotoCompressionInfo] = useState<{
    origKb: number;
    finalKb: number;
  } | null>(null);
  const [photoError, setPhotoError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Step 4: Review & OTP state
  const [phone, setPhone] = useState("");
  const [otpCode, setOtpCode] = useState("");
  const [otpSentInfo, setOtpSentInfo] = useState<{
    phone: string;
    demoMode: boolean;
  } | null>(null);
  const [resendSeconds, setResendSeconds] = useState(0);
  const [otpRequesting, setOtpRequesting] = useState(false);
  const [phoneError, setPhoneError] = useState<string | null>(null);
  const [otpError, setOtpError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<{
    code?: string;
    message: string;
  } | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const submitLockRef = useRef(false);
  const [idempotencyKey, setIdempotencyKey] = useState<string>("");

  // Step 5: Success state
  const [submittedResult, setSubmittedResult] =
    useState<ComplaintCreateResponse | null>(null);
  const [copiedToken, setCopiedToken] = useState(false);
  const [apiHealth, setApiHealth] = useState<"checking" | "ok" | "degraded">(
    "checking"
  );

  useEffect(() => {
    let active = true;
    void checkApiHealth()
      .then((res) => {
        if (active) setApiHealth(res.status === "ok" ? "ok" : "degraded");
      })
      .catch(() => {
        if (active) setApiHealth("degraded");
      });
    return () => {
      active = false;
    };
  }, []);

  // Restore draft & detect browser capabilities after mount (SSR-safe)
  useEffect(() => {
    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionInstance;
      webkitSpeechRecognition?: new () => SpeechRecognitionInstance;
    };
    const hasSpeech = Boolean(
      win.SpeechRecognition || win.webkitSpeechRecognition
    );

    let restored: StoredDraft | null = null;
    try {
      const raw = window.localStorage.getItem(DRAFT_STORAGE_KEY);
      if (raw) {
        restored = JSON.parse(raw) as StoredDraft;
      }
    } catch {
      restored = null;
    }

    queueMicrotask(() => {
      setSpeechSupported(hasSpeech);
      if (restored) {
        const safeStep =
          restored.step >= 1 && restored.step <= 4 ? restored.step : 1;
        setStep(safeStep);
        setLang(restored.lang === "hi" ? "hi" : "en");
        setLat(restored.lat ?? DEFAULT_KANPUR_LAT);
        setLng(restored.lng ?? DEFAULT_KANPUR_LNG);
        setLatInput((restored.lat ?? DEFAULT_KANPUR_LAT).toFixed(6));
        setLngInput((restored.lng ?? DEFAULT_KANPUR_LNG).toFixed(6));
        setGpsAccuracyM(restored.gpsAccuracyM ?? null);
        setCategory(restored.category ?? "pothole");
        setText(restored.text ?? "");
        setSpeechLang(restored.speechLang === "en-IN" ? "en-IN" : "hi-IN");
        setPhone(restored.phone ?? "");
        setIdempotencyKey(
          restored.idempotencyKey || generateIdempotencyKey()
        );
        if (restored.photoDataUrl) {
          setPhotoDataUrl(restored.photoDataUrl);
          setPhotoName(restored.photoName ?? "grievance-photo.jpg");
          setPhotoCompressionInfo(restored.photoCompressionInfo ?? null);
          try {
            setPhotoFile(
              dataUrlToFile(
                restored.photoDataUrl,
                restored.photoName ?? "grievance-photo.jpg"
              )
            );
          } catch {
            setPhotoFile(null);
          }
        }
        if (
          safeStep > 1 ||
          Boolean(restored.text) ||
          Boolean(restored.photoDataUrl) ||
          Boolean(restored.phone)
        ) {
          setRestoredNotice(true);
        }
      } else {
        setIdempotencyKey(generateIdempotencyKey());
      }
      setHydrated(true);
    });
  }, []);

  // Persist draft in localStorage (guarded with try/catch)
  useEffect(() => {
    if (!hydrated || step === 5) return;
    const baseDraft: StoredDraft = {
      step,
      lang,
      lat,
      lng,
      gpsAccuracyM,
      category,
      text,
      speechLang,
      photoDataUrl,
      photoName,
      photoCompressionInfo,
      phone,
      idempotencyKey,
    };
    try {
      window.localStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify(baseDraft));
    } catch {
      // If quota exceeded due to photo, save draft without photo bytes
      try {
        window.localStorage.setItem(
          DRAFT_STORAGE_KEY,
          JSON.stringify({ ...baseDraft, photoDataUrl: null })
        );
      } catch {
        // Ignore storage unavailable (private mode / blocked storage)
      }
    }
  }, [
    hydrated,
    step,
    lang,
    lat,
    lng,
    gpsAccuracyM,
    category,
    text,
    speechLang,
    photoDataUrl,
    photoName,
    photoCompressionInfo,
    phone,
    idempotencyKey,
  ]);

  // Browser Back/Forward support within steps without losing draft
  const goToStep = useCallback((nextStep: StepNumber) => {
    setStep(nextStep);
    try {
      window.history.pushState({ step: nextStep }, "", `#step-${nextStep}`);
    } catch {
      // Ignore history errors
    }
  }, []);

  useEffect(() => {
    const onPopState = (ev: PopStateEvent) => {
      const stateStep = (ev.state as { step?: number } | null)?.step;
      if (stateStep && stateStep >= 1 && stateStep <= 4) {
        setStep(stateStep as StepNumber);
        return;
      }
      const match = /^#step-([1-4])$/.exec(window.location.hash);
      if (match) {
        setStep(Number(match[1]) as StepNumber);
      } else {
        setStep(1);
      }
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  // Ward lookup when coordinates change
  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setWardLoading(true);
      setWardError(null);
      try {
        const res = await lookupWard(lat, lng, controller.signal);
        setWardLookup(res);
      } catch (err) {
        if ((err as Error).name === "AbortError") return;
        if (err instanceof ApiClientError) {
          setWardLookup(null);
          setWardError(err.message);
        } else {
          setWardLookup(null);
          setWardError(
            lang === "hi"
              ? "वार्ड जानकारी लोड नहीं हो सकी। इंटरनेट जाँचें।"
              : "Could not check ward right now. Check connection."
          );
        }
      } finally {
        setWardLoading(false);
      }
    }, 200);

    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [lat, lng, lang]);

  // Resend OTP countdown timer
  useEffect(() => {
    if (resendSeconds <= 0) return;
    const id = window.setInterval(() => {
      setResendSeconds((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => window.clearInterval(id);
  }, [resendSeconds]);

  // Clean up speech recognition if leaving step 2
  useEffect(() => {
    if (step !== 2 && recognitionRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {
        // Ignore stop errors
      }
      recognitionRef.current = null;
      setListening(false);
    }
  }, [step]);

  const handlePinChange = useCallback((nextLat: number, nextLng: number) => {
    setLat(nextLat);
    setLng(nextLng);
    setLatInput(nextLat.toFixed(6));
    setLngInput(nextLng.toFixed(6));
    setGpsAccuracyM(null);
    setGpsNotice(null);
  }, []);

  const handleManualCoordApply = () => {
    const parsedLat = Number(latInput);
    const parsedLng = Number(lngInput);
    if (!Number.isFinite(parsedLat) || !Number.isFinite(parsedLng)) {
      setWardError(
        lang === "hi"
          ? "कृपया सही अक्षांश और देशांतर संख्या दर्ज करें।"
          : "Enter valid numeric latitude and longitude."
      );
      return;
    }
    handlePinChange(
      Number(parsedLat.toFixed(6)),
      Number(parsedLng.toFixed(6))
    );
  };

  const handleUseMyLocation = () => {
    setGpsNotice(null);
    if (typeof navigator === "undefined" || !navigator.geolocation) {
      setGpsNotice(COPY.gpsUnsupported[lang]);
      return;
    }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const nextLat = Number(pos.coords.latitude.toFixed(6));
        const nextLng = Number(pos.coords.longitude.toFixed(6));
        setLat(nextLat);
        setLng(nextLng);
        setLatInput(nextLat.toFixed(6));
        setLngInput(nextLng.toFixed(6));
        setGpsAccuracyM(Math.round(pos.coords.accuracy));
        setLocating(false);
      },
      (err) => {
        setLocating(false);
        if (err.code === err.PERMISSION_DENIED) {
          setGpsNotice(COPY.gpsDenied[lang]);
        } else if (err.code === err.TIMEOUT) {
          setGpsNotice(COPY.gpsTimeout[lang]);
        } else {
          setGpsNotice(COPY.gpsUnsupported[lang]);
        }
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 }
    );
  };

  const handleToggleSpeech = () => {
    setVoiceError(null);
    if (listening && recognitionRef.current) {
      recognitionRef.current.stop();
      setListening(false);
      return;
    }

    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionInstance;
      webkitSpeechRecognition?: new () => SpeechRecognitionInstance;
    };
    const SpeechCtor = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!SpeechCtor) {
      setSpeechSupported(false);
      return;
    }

    try {
      const recognition = new SpeechCtor();
      recognition.lang = speechLang;
      recognition.interimResults = false;
      recognition.continuous = false;

      recognition.onresult = (event) => {
        let spoken = "";
        for (let i = event.resultIndex; i < event.results.length; i += 1) {
          if (event.results[i].isFinal) {
            spoken += event.results[i][0].transcript;
          }
        }
        const cleaned = spoken.trim();
        if (cleaned) {
          setText((prev) => {
            const combined = prev.trim() ? `${prev.trim()} ${cleaned}` : cleaned;
            return combined.slice(0, MAX_TEXT_CHARS);
          });
          setStep2Error(null);
        }
      };

      recognition.onerror = (ev) => {
        setListening(false);
        if (
          ev.error === "not-allowed" ||
          ev.error === "service-not-allowed"
        ) {
          setVoiceError(COPY.micDenied[lang]);
        } else {
          setVoiceError(COPY.micError[lang]);
        }
      };

      recognition.onend = () => {
        setListening(false);
        recognitionRef.current = null;
      };

      recognitionRef.current = recognition;
      recognition.start();
      setListening(true);
    } catch {
      setListening(false);
      setVoiceError(COPY.micError[lang]);
    }
  };

  const handlePhotoChange = async (e: ChangeEvent<HTMLInputElement>) => {
    setPhotoError(null);
    const selected = e.target.files?.[0];
    if (!selected) return;

    setPhotoCompressing(true);
    try {
      const processed = await processSelectedPhoto(selected);
      setPhotoFile(processed.file);
      setPhotoDataUrl(processed.dataUrl);
      setPhotoName(processed.file.name);
      setPhotoCompressionInfo(
        processed.compressed
          ? {
              origKb: Math.max(1, Math.round(processed.originalBytes / 1024)),
              finalKb: Math.max(1, Math.round(processed.finalBytes / 1024)),
            }
          : null
      );
    } catch (err) {
      const code = err instanceof Error ? err.message : "";
      if (code === "TOO_LARGE") {
        setPhotoError(COPY.photoTooLargeAfterCompress[lang]);
      } else {
        setPhotoError(COPY.unsupportedPhoto[lang]);
      }
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
    } finally {
      setPhotoCompressing(false);
    }
  };

  const handleRemovePhoto = () => {
    setPhotoFile(null);
    setPhotoDataUrl(null);
    setPhotoName(null);
    setPhotoCompressionInfo(null);
    setPhotoError(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const handleSendOtp = async () => {
    setPhoneError(null);
    setOtpError(null);
    setSubmitError(null);
    setOtpRequesting(true);
    try {
      const res = await requestOtp(phone);
      setOtpSentInfo({ phone: res.phone, demoMode: res.demo_mode });
      setResendSeconds(RESEND_COOLDOWN_SECONDS);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setPhoneError(err.fields.phone ?? err.message);
      } else {
        setPhoneError(
          lang === "hi"
            ? "सर्वर से संपर्क नहीं हो सका। इंटरनेट जाँचें।"
            : "Network error while requesting OTP."
        );
      }
    } finally {
      setOtpRequesting(false);
    }
  };

  const handleSubmit = async () => {
    if (submitLockRef.current) return;
    submitLockRef.current = true;
    setSubmitting(true);
    setOtpError(null);
    setPhoneError(null);
    setSubmitError(null);

    try {
      const authRes = await verifyOtp(phone, otpCode);
      const fd = new FormData();
      fd.append("category", category);
      fd.append("lat", String(lat));
      fd.append("lng", String(lng));
      if (gpsAccuracyM !== null) {
        fd.append("gps_accuracy_m", String(gpsAccuracyM));
      }
      fd.append("text", text.trim());
      fd.append("idempotency_key", idempotencyKey);
      if (photoFile) {
        fd.append("photo", photoFile, photoFile.name);
      }

      const created = await submitComplaint(authRes.access_token, fd);
      setSubmittedResult(created);
      try {
        window.localStorage.removeItem(DRAFT_STORAGE_KEY);
      } catch {
        // Ignore storage errors
      }
      goToStep(5);
    } catch (err) {
      if (err instanceof ApiClientError) {
        if (
          err.code === "INVALID_OTP" ||
          err.code === "OTP_ATTEMPTS_EXCEEDED"
        ) {
          setOtpError(err.fields.code ?? err.message);
        } else if (err.code === "INVALID_PHONE") {
          setPhoneError(err.fields.phone ?? err.message);
        } else {
          setSubmitError({ code: err.code, message: err.message });
        }
      } else {
        setSubmitError({
          code: "NETWORK_ERROR",
          message:
            lang === "hi"
              ? "इंटरनेट या सर्वर त्रुटि। आपका ड्राफ़्ट सुरक्षित है।"
              : "Network or server error. Your draft is saved safely.",
        });
      }
    } finally {
      setSubmitting(false);
      submitLockRef.current = false;
    }
  };

  const handleStartOver = () => {
    setText("");
    handleRemovePhoto();
    setOtpCode("");
    setOtpSentInfo(null);
    setResendSeconds(0);
    setSubmitError(null);
    setSubmittedResult(null);
    setIdempotencyKey(generateIdempotencyKey());
    try {
      window.localStorage.removeItem(DRAFT_STORAGE_KEY);
    } catch {
      // Ignore
    }
    goToStep(1);
  };

  const selectedCategoryMeta =
    CATEGORIES.find((c) => c.key === category) ?? CATEGORIES[2];

  const isOutsideCityError = Boolean(
    wardError && wardError.toLowerCase().includes("outside")
  );

  return (
    <div className="min-h-screen flex flex-col bg-background text-text">
      <header className="bg-navy text-surface border-b border-border">
        <div className="mx-auto flex min-h-[64px] w-full max-w-3xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <Landmark className="h-6 w-6 shrink-0" aria-hidden="true" />
            <div className="min-w-0">
              <h1 className="text-base font-semibold leading-tight sm:text-xl text-balance">
                {COPY.appTitle[lang]}
              </h1>
              <p className="text-sm text-surface">{COPY.appSubtitle[lang]}</p>
            </div>
          </div>

          <div
            className="inline-flex rounded-control border border-surface p-0.5"
            role="group"
            aria-label="Language toggle"
          >
            <button
              type="button"
              onClick={() => setLang("en")}
              aria-pressed={lang === "en"}
              className={`inline-flex min-h-[44px] items-center gap-1.5 rounded-control px-3 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-surface ${
                lang === "en"
                  ? "bg-surface text-navy"
                  : "bg-transparent text-surface hover:bg-primary"
              }`}
            >
              <Languages className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>EN</span>
            </button>
            <button
              type="button"
              onClick={() => setLang("hi")}
              aria-pressed={lang === "hi"}
              className={`inline-flex min-h-[44px] items-center rounded-control px-3 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-surface ${
                lang === "hi"
                  ? "bg-surface text-navy"
                  : "bg-transparent text-surface hover:bg-primary"
              }`}
            >
              हिन्दी
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-3xl flex-1 space-y-5 px-4 py-5 sm:px-6 sm:py-8">
        {/* Progress indicator */}
        <nav aria-label="Report progress" className="space-y-2">
          <div className="flex items-center justify-between text-sm font-medium text-text">
            <span className="tabular-nums">
              {COPY.stepOf[lang]} {step} / 5:{" "}
              {COPY.steps[step][lang]}
            </span>
          </div>
          <ol className="grid grid-cols-5 gap-1.5 sm:gap-2">
            {([1, 2, 3, 4, 5] as StepNumber[]).map((num) => {
              const isActive = num === step;
              const isDone = num < step;
              return (
                <li
                  key={num}
                  aria-current={isActive ? "step" : undefined}
                  className={`flex items-center justify-center gap-1 rounded-control border px-2 py-2 text-sm font-medium tabular-nums ${
                    isActive
                      ? "border-primary bg-primary text-surface"
                      : isDone
                        ? "border-status-green bg-surface text-status-green"
                        : "border-border bg-surface text-muted"
                  }`}
                >
                  {isDone ? (
                    <Check className="h-4 w-4 shrink-0" aria-hidden="true" />
                  ) : (
                    <span>{num}</span>
                  )}
                  <span className="hidden truncate sm:inline">
                    {COPY.steps[num][lang]}
                  </span>
                </li>
              );
            })}
          </ol>
        </nav>

        {restoredNotice && step < 5 && (
          <Toast
            tone="info"
            title={COPY.draftRestoredToast[lang]}
            onDismiss={() => setRestoredNotice(false)}
          />
        )}

        {/* STEP 1: LOCATION */}
        {step === 1 && (
          <Card
            title={COPY.locTitle[lang]}
            subtitle={COPY.locSubtitle[lang]}
          >
            <div className="space-y-4">
              <Button
                variant="primary"
                size="lg"
                fullWidth
                loading={locating}
                onClick={handleUseMyLocation}
                leftIcon={
                  <Crosshair className="h-5 w-5" aria-hidden="true" />
                }
              >
                {locating ? COPY.locating[lang] : COPY.useMyLocation[lang]}
              </Button>

              {gpsNotice && (
                <Toast tone="warning" title={gpsNotice} />
              )}

              {gpsAccuracyM !== null && gpsAccuracyM > LOW_GPS_THRESHOLD_M && (
                <div className="rounded-control border border-status-amber bg-surface p-3">
                  <StatusBadge
                    tone="amber"
                    label={COPY.lowGpsWarning[lang].replace(
                      "{m}",
                      String(gpsAccuracyM)
                    )}
                  />
                </div>
              )}

              <LocationPickerMap
                lat={lat}
                lng={lng}
                onChange={handlePinChange}
                ariaLabel={COPY.locTitle[lang]}
              />

              {/* Keyboard-accessible coordinate fallback */}
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 sm:items-end">
                <Input
                  label={COPY.latLabel[lang]}
                  value={latInput}
                  onChange={(e) => setLatInput(e.target.value)}
                  inputMode="decimal"
                  className="tabular-nums"
                />
                <Input
                  label={COPY.lngLabel[lang]}
                  value={lngInput}
                  onChange={(e) => setLngInput(e.target.value)}
                  inputMode="decimal"
                  className="tabular-nums"
                />
                <Button
                  variant="secondary"
                  onClick={handleManualCoordApply}
                  leftIcon={<MapPin className="h-4 w-4" aria-hidden="true" />}
                >
                  {lang === "hi" ? "पिन अपडेट करें" : "Update Pin"}
                </Button>
              </div>

              {gpsAccuracyM === null && (
                <p className="text-sm text-muted">{COPY.manualPinNote[lang]}</p>
              )}

              {/* Detected Ward Box */}
              <div className="rounded-control border border-border bg-background p-4">
                <p className="text-sm font-medium text-muted">
                  {COPY.wardLabel[lang]}
                </p>
                {wardLoading ? (
                  <div className="mt-2">
                    <Skeleton className="h-5 w-48" />
                  </div>
                ) : wardError ? (
                  <div className="mt-2">
                    <StatusBadge tone="red" label={wardError} />
                  </div>
                ) : wardLookup?.assigned && wardLookup.ward ? (
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <StatusBadge
                      tone="green"
                      label={wardLookup.ward.name}
                      icon={
                        <MapPin className="h-4 w-4 shrink-0" aria-hidden="true" />
                      }
                    />
                    {wardLookup.ward.is_sample && (
                      <StatusBadge
                        tone="info"
                        label={COPY.sampleBadge[lang]}
                      />
                    )}
                  </div>
                ) : (
                  <div className="mt-2">
                    <StatusBadge
                      tone="amber"
                      label={COPY.wardUnassigned[lang]}
                    />
                  </div>
                )}
              </div>

              <div className="flex justify-end pt-2">
                <Button
                  variant="primary"
                  size="lg"
                  disabled={isOutsideCityError}
                  onClick={() => goToStep(2)}
                  leftIcon={
                    <ArrowRight className="h-5 w-5" aria-hidden="true" />
                  }
                >
                  {COPY.next[lang]}
                </Button>
              </div>
            </div>
          </Card>
        )}

        {/* STEP 2: PROBLEM */}
        {step === 2 && (
          <Card
            title={COPY.probTitle[lang]}
            subtitle={COPY.probSubtitle[lang]}
          >
            <div className="space-y-5">
              <fieldset>
                <legend className="mb-2 text-sm font-medium text-text">
                  {COPY.categoryLegend[lang]}
                </legend>
                <div
                  role="radiogroup"
                  aria-label={COPY.categoryLegend[lang]}
                  className="grid grid-cols-1 gap-2.5 sm:grid-cols-2"
                >
                  {CATEGORIES.map((cat) => {
                    const selected = category === cat.key;
                    return (
                      <button
                        key={cat.key}
                        type="button"
                        role="radio"
                        aria-checked={selected}
                        onClick={() => setCategory(cat.key)}
                        className={`flex min-h-[60px] w-full items-start gap-3 rounded-control border p-3.5 text-left transition-colors focus-visible:outline-2 focus-visible:outline-primary ${
                          selected
                            ? "border-primary bg-primary text-surface"
                            : "border-border bg-surface text-text hover:bg-background"
                        }`}
                      >
                        <span className="mt-0.5">{categoryIcon(cat.key)}</span>
                        <span className="min-w-0 flex-1">
                          <span className="block text-base font-semibold">
                            {cat.label[lang]}
                          </span>
                          <span
                            className={`block text-sm ${
                              selected ? "text-surface" : "text-muted"
                            }`}
                          >
                            {cat.hint[lang]} ·{" "}
                            <span className="tabular-nums">
                              {cat.slaHours} {COPY.slaHoursSuffix[lang]}
                            </span>
                          </span>
                        </span>
                      </button>
                    );
                  })}
                </div>
              </fieldset>

              {/* Voice Input Section */}
              <div className="rounded-control border border-border bg-background p-4">
                <p className="text-sm font-semibold text-text">
                  {COPY.voiceHeading[lang]}
                </p>
                {speechSupported ? (
                  <div className="mt-3 space-y-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm text-muted">
                        {COPY.voiceLangLabel[lang]}:
                      </span>
                      <div
                        className="inline-flex rounded-control border border-border bg-surface p-0.5"
                        role="group"
                        aria-label={COPY.voiceLangLabel[lang]}
                      >
                        <button
                          type="button"
                          onClick={() => setSpeechLang("hi-IN")}
                          aria-pressed={speechLang === "hi-IN"}
                          className={`min-h-[44px] rounded-control px-3 text-sm font-medium focus-visible:outline-2 focus-visible:outline-primary ${
                            speechLang === "hi-IN"
                              ? "bg-navy text-surface"
                              : "text-text hover:bg-background"
                          }`}
                        >
                          {COPY.voiceLangHi[lang]}
                        </button>
                        <button
                          type="button"
                          onClick={() => setSpeechLang("en-IN")}
                          aria-pressed={speechLang === "en-IN"}
                          className={`min-h-[44px] rounded-control px-3 text-sm font-medium focus-visible:outline-2 focus-visible:outline-primary ${
                            speechLang === "en-IN"
                              ? "bg-navy text-surface"
                              : "text-text hover:bg-background"
                          }`}
                        >
                          {COPY.voiceLangEn[lang]}
                        </button>
                      </div>
                    </div>

                    <Button
                      variant={listening ? "danger" : "secondary"}
                      size="lg"
                      onClick={handleToggleSpeech}
                      leftIcon={
                        listening ? (
                          <MicOff className="h-5 w-5" aria-hidden="true" />
                        ) : (
                          <Mic className="h-5 w-5" aria-hidden="true" />
                        )
                      }
                    >
                      {listening ? COPY.micStop[lang] : COPY.micStart[lang]}
                    </Button>

                    {listening && (
                      <p
                        className="text-sm font-medium text-status-info"
                        aria-live="polite"
                      >
                        {COPY.micListening[lang]}
                      </p>
                    )}

                    {voiceError && (
                      <p
                        className="text-sm font-medium text-status-amber"
                        role="alert"
                      >
                        {voiceError}
                      </p>
                    )}
                  </div>
                ) : (
                  <p className="mt-1 text-sm text-muted">
                    {COPY.micUnsupported[lang]}
                  </p>
                )}
              </div>

              {/* Editable description */}
              <div className="flex flex-col gap-1.5">
                <div className="flex items-center justify-between gap-2">
                  <label
                    htmlFor="complaint-text"
                    className="text-sm font-medium text-text"
                  >
                    {COPY.textLabel[lang]}
                  </label>
                  <span className="text-sm text-muted tabular-nums">
                    {text.length} / {MAX_TEXT_CHARS}
                  </span>
                </div>
                <textarea
                  id="complaint-text"
                  rows={4}
                  maxLength={MAX_TEXT_CHARS}
                  value={text}
                  onChange={(e) => {
                    setText(e.target.value);
                    setStep2Error(null);
                  }}
                  placeholder={COPY.textPlaceholder[lang]}
                  className="w-full rounded-control border border-border bg-surface p-3 text-base text-text placeholder:text-muted focus-visible:outline-2 focus-visible:outline-primary"
                />
                <p className="text-sm text-muted">{COPY.textHint[lang]}</p>
                {step2Error && (
                  <p className="text-sm font-medium text-status-red" role="alert">
                    {step2Error}
                  </p>
                )}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                <Button
                  variant="secondary"
                  size="lg"
                  onClick={() => goToStep(1)}
                  leftIcon={
                    <ArrowLeft className="h-5 w-5" aria-hidden="true" />
                  }
                >
                  {COPY.back[lang]}
                </Button>
                <Button
                  variant="primary"
                  size="lg"
                  onClick={() => {
                    setStep2Error(null);
                    goToStep(3);
                  }}
                  leftIcon={
                    <ArrowRight className="h-5 w-5" aria-hidden="true" />
                  }
                >
                  {COPY.next[lang]}
                </Button>
              </div>
            </div>
          </Card>
        )}

        {/* STEP 3: PHOTO (OPTIONAL) */}
        {step === 3 && (
          <Card
            title={COPY.photoTitle[lang]}
            subtitle={COPY.photoSubtitle[lang]}
          >
            <div className="space-y-4">
              <input
                ref={fileInputRef}
                id="complaint-photo-input"
                type="file"
                accept="image/jpeg,image/png,image/webp"
                capture="environment"
                onChange={handlePhotoChange}
                className="sr-only"
              />

              <div className="flex flex-wrap gap-3">
                <Button
                  variant="secondary"
                  size="lg"
                  loading={photoCompressing}
                  onClick={() => fileInputRef.current?.click()}
                  leftIcon={
                    photoDataUrl ? (
                      <Camera className="h-5 w-5" aria-hidden="true" />
                    ) : (
                      <Upload className="h-5 w-5" aria-hidden="true" />
                    )
                  }
                >
                  {photoCompressing
                    ? COPY.compressingPhoto[lang]
                    : photoDataUrl
                      ? COPY.changePhoto[lang]
                      : COPY.choosePhoto[lang]}
                </Button>

                {photoDataUrl && (
                  <Button
                    variant="ghost"
                    size="lg"
                    onClick={handleRemovePhoto}
                    leftIcon={<Trash2 className="h-5 w-5" aria-hidden="true" />}
                  >
                    {COPY.removePhoto[lang]}
                  </Button>
                )}
              </div>

              {photoError && (
                <ErrorState title={photoError} message="" />
              )}

              {photoDataUrl && (
                <div className="space-y-2 rounded-control border border-border bg-background p-3">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={photoDataUrl}
                    alt={photoName ?? "Selected grievance photo"}
                    className="max-h-72 w-full rounded-control border border-border object-contain bg-surface"
                  />
                  {photoCompressionInfo && (
                    <p className="text-sm text-status-green tabular-nums">
                      {COPY.compressedNote[lang]
                        .replace("{orig}", String(photoCompressionInfo.origKb))
                        .replace(
                          "{final}",
                          String(photoCompressionInfo.finalKb)
                        )}
                    </p>
                  )}
                </div>
              )}

              {!text.trim() && !photoFile && (
                <p className="text-sm text-muted">
                  {COPY.missingBothOnPhotoStep[lang]}
                </p>
              )}

              <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                <Button
                  variant="secondary"
                  size="lg"
                  onClick={() => goToStep(2)}
                  leftIcon={
                    <ArrowLeft className="h-5 w-5" aria-hidden="true" />
                  }
                >
                  {COPY.back[lang]}
                </Button>
                <Button
                  variant="primary"
                  size="lg"
                  disabled={!text.trim() && !photoFile}
                  onClick={() => goToStep(4)}
                  leftIcon={
                    <ArrowRight className="h-5 w-5" aria-hidden="true" />
                  }
                >
                  {photoFile ? COPY.next[lang] : COPY.skipPhoto[lang]}
                </Button>
              </div>
            </div>
          </Card>
        )}

        {/* STEP 4: REVIEW & PHONE OTP */}
        {step === 4 && (
          <Card
            title={COPY.reviewTitle[lang]}
            subtitle={COPY.reviewSubtitle[lang]}
          >
            <div className="space-y-5">
              <dl className="space-y-3 rounded-control border border-border bg-background p-4 text-sm">
                <div className="flex flex-col gap-1 sm:flex-row sm:justify-between">
                  <dt className="font-medium text-muted">
                    {COPY.summaryLocation[lang]}
                  </dt>
                  <dd className="font-medium text-text tabular-nums">
                    {wardLookup?.assigned && wardLookup.ward
                      ? wardLookup.ward.name
                      : COPY.wardUnassigned[lang]}{" "}
                    ({lat.toFixed(4)}, {lng.toFixed(4)})
                  </dd>
                </div>
                <div className="flex flex-col gap-1 border-t border-border pt-3 sm:flex-row sm:justify-between">
                  <dt className="font-medium text-muted">
                    {COPY.summaryCategory[lang]}
                  </dt>
                  <dd className="font-medium text-text">
                    {selectedCategoryMeta.label[lang]}
                  </dd>
                </div>
                <div className="border-t border-border pt-3">
                  <dt className="font-medium text-muted">
                    {COPY.summaryText[lang]}
                  </dt>
                  <dd className="mt-1 text-text text-pretty">
                    {text.trim() ? text.trim() : COPY.summaryPhotoOnly[lang]}
                  </dd>
                </div>
                <div className="border-t border-border pt-3">
                  <dt className="font-medium text-muted">
                    {COPY.summaryPhoto[lang]}
                  </dt>
                  <dd className="mt-1 text-text">
                    {photoDataUrl ? photoName : COPY.summaryNoPhoto[lang]}
                  </dd>
                </div>
              </dl>

              <div className="space-y-3">
                <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
                  <div className="flex-1">
                    <Input
                      label={COPY.phoneLabel[lang]}
                      placeholder="9876543210"
                      inputMode="tel"
                      autoComplete="tel"
                      value={phone}
                      onChange={(e) => {
                        setPhone(e.target.value);
                        setPhoneError(null);
                      }}
                      hint={COPY.phoneHint[lang]}
                      error={phoneError ?? undefined}
                      required
                    />
                  </div>

                  <Button
                    variant="secondary"
                    size="lg"
                    loading={otpRequesting}
                    disabled={resendSeconds > 0 || !phone.trim()}
                    onClick={handleSendOtp}
                  >
                    {resendSeconds > 0
                      ? COPY.resendIn[lang].replace(
                          "{s}",
                          String(resendSeconds)
                        )
                      : otpSentInfo
                        ? COPY.resendOtp[lang]
                        : COPY.sendOtp[lang]}
                  </Button>
                </div>

                {otpSentInfo && (
                  <Toast
                    tone="info"
                    title={COPY.otpSentBanner[lang].replace(
                      "{phone}",
                      otpSentInfo.phone
                    )}
                    message={
                      otpSentInfo.demoMode ? COPY.demoOtpNote[lang] : undefined
                    }
                  />
                )}

                <Input
                  label={COPY.otpLabel[lang]}
                  placeholder="000000"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  value={otpCode}
                  onChange={(e) => {
                    setOtpCode(e.target.value);
                    setOtpError(null);
                  }}
                  error={otpError ?? undefined}
                  required
                />
              </div>

              {submitError && (
                <ErrorState
                  title={submitError.message}
                  message={COPY.networkSavedNote[lang]}
                  code={submitError.code}
                  onRetry={handleSubmit}
                  retryLabel={COPY.retrySubmit[lang]}
                />
              )}

              <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                <Button
                  variant="secondary"
                  size="lg"
                  disabled={submitting}
                  onClick={() => goToStep(3)}
                  leftIcon={
                    <ArrowLeft className="h-5 w-5" aria-hidden="true" />
                  }
                >
                  {COPY.back[lang]}
                </Button>

                <Button
                  variant="primary"
                  size="lg"
                  loading={submitting}
                  disabled={!phone.trim() || !otpCode.trim()}
                  onClick={handleSubmit}
                  leftIcon={<Send className="h-5 w-5" aria-hidden="true" />}
                >
                  {submitting
                    ? COPY.submittingReport[lang]
                    : COPY.submitReport[lang]}
                </Button>
              </div>
            </div>
          </Card>
        )}

        {/* STEP 5: SUCCESS */}
        {step === 5 && submittedResult && (
          <Card
            title={COPY.successTitle[lang]}
            subtitle={COPY.successSubtitle[lang]}
          >
            <div className="space-y-5">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge
                  tone="green"
                  label={COPY.successTitle[lang]}
                  icon={
                    <CheckCircle2
                      className="h-4 w-4 shrink-0"
                      aria-hidden="true"
                    />
                  }
                />
                <UrgencyBadge urgency={submittedResult.urgency} />
              </div>

              <div className="rounded-control border border-border bg-background p-4 space-y-2">
                <p className="text-sm font-medium text-muted">
                  {COPY.trackingTokenLabel[lang]}
                </p>
                <p className="font-mono text-xl font-semibold text-text tabular-nums break-all">
                  {submittedResult.tracking_token}
                </p>
                {submittedResult.ai_summary_en && (
                  <p className="pt-2 text-sm text-muted">
                    <span className="font-medium text-text">
                      {COPY.aiSummaryLabel[lang]}:{" "}
                    </span>
                    {submittedResult.ai_summary_en}
                  </p>
                )}
                {submittedResult.needs_review && (
                  <div className="pt-2">
                    <StatusBadge
                      tone="amber"
                      label={
                        lang === "hi"
                          ? "कम GPS सटीकता के कारण समीक्षा के लिए चिह्नित"
                          : "Flagged for manual pin review (low GPS accuracy)"
                      }
                      icon={
                        <AlertTriangle
                          className="h-4 w-4 shrink-0"
                          aria-hidden="true"
                        />
                      }
                    />
                  </div>
                )}
              </div>

              <div className="flex flex-wrap gap-3">
                <Link
                  href={`/track/${submittedResult.tracking_token}`}
                  className="inline-flex min-h-[48px] items-center justify-center gap-2 rounded-control bg-primary px-5 py-3 text-base font-medium text-surface transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-primary"
                >
                  <ExternalLink className="h-5 w-5" aria-hidden="true" />
                  <span>{COPY.openTracking[lang]}</span>
                </Link>

                <Button
                  variant="secondary"
                  size="lg"
                  onClick={async () => {
                    try {
                      const trackUrl = `${window.location.origin}/track/${submittedResult.tracking_token}`;
                      await navigator.clipboard.writeText(trackUrl);
                      setCopiedToken(true);
                      window.setTimeout(() => setCopiedToken(false), 2000);
                    } catch {
                      // Clipboard unavailable
                    }
                  }}
                  leftIcon={
                    copiedToken ? (
                      <Check className="h-5 w-5" aria-hidden="true" />
                    ) : (
                      <Copy className="h-5 w-5" aria-hidden="true" />
                    )
                  }
                >
                  {copiedToken
                    ? COPY.copied[lang]
                    : COPY.copyTrackingLink[lang]}
                </Button>

                <Button
                  variant="ghost"
                  size="lg"
                  onClick={handleStartOver}
                  leftIcon={
                    <RefreshCw className="h-5 w-5" aria-hidden="true" />
                  }
                >
                  {COPY.submitAnother[lang]}
                </Button>
              </div>
            </div>
          </Card>
        )}
      </main>

      <footer className="border-t border-border bg-surface py-4">
        <div className="mx-auto flex w-full max-w-3xl flex-wrap items-center justify-between gap-2 px-4 text-sm text-muted sm:px-6">
          <div className="flex flex-wrap items-center gap-3">
            <span>Kanpur Civic Grievance Pilot</span>
            <span
              className={`inline-flex items-center gap-1.5 rounded-control border px-2 py-0.5 text-xs font-medium ${
                apiHealth === "ok"
                  ? "border-status-green text-status-green bg-surface"
                  : apiHealth === "degraded"
                    ? "border-status-red text-status-red bg-surface"
                    : "border-border text-muted bg-background"
              }`}
            >
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>
                {apiHealth === "ok"
                  ? "API & DB Healthy"
                  : apiHealth === "degraded"
                    ? "System Degraded"
                    : "Checking Health..."}
              </span>
            </span>
          </div>
          <Link
            href="/styleguide"
            className="inline-flex min-h-[44px] items-center gap-1.5 rounded-control px-2 font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-primary"
          >
            <Palette className="h-4 w-4" aria-hidden="true" />
            <span>{COPY.styleguideLink[lang]}</span>
          </Link>
        </div>
      </footer>
    </div>
  );
}
