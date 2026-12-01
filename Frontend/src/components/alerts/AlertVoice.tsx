import { useEffect, useState } from "react";
import { Loader2, Square, Volume2 } from "lucide-react";
import { useTranslation } from "@/contexts/LanguageContext";
import {
  playAlertVoice,
  stopAlertVoice,
  type FallbackText,
  type VoiceKind,
  type VoiceLanguage,
} from "@/lib/alert-voice";

/** English and Urdu voice buttons for one alert (FR-11: voice with every alert). */
export default function AlertVoice({
  kind,
  id,
  fallback,
  compact = false,
}: {
  kind: VoiceKind;
  id: string;
  fallback?: FallbackText;
  compact?: boolean;
}) {
  const { t } = useTranslation();
  const [state, setState] = useState<{
    language?: VoiceLanguage;
    phase: "idle" | "loading" | "playing";
  }>({
    phase: "idle",
  });
  const [error, setError] = useState("");
  useEffect(() => () => stopAlertVoice(), [id]);
  const toggle = async (language: VoiceLanguage) => {
    if (state.language === language && state.phase !== "idle") {
      stopAlertVoice();
      setState({ phase: "idle" });
      return;
    }
    setError("");
    setState({ language, phase: "loading" });
    try {
      await playAlertVoice(kind, id, language, () => setState({ phase: "idle" }), fallback);
      setState((current) =>
        current.language === language && current.phase === "loading"
          ? { language, phase: "playing" }
          : current,
      );
    } catch {
      setState({ phase: "idle" });
      setError(t("voiceUnavailable"));
    }
  };
  const button = (language: VoiceLanguage, label: string) => {
    const active = state.language === language && state.phase !== "idle";
    return (
      <button
        type="button"
        className={compact ? "text-action" : "action secondary"}
        aria-pressed={active}
        aria-label={`${active ? t("stop") : t("listen")}: ${label}`}
        onClick={(event) => {
          event.stopPropagation();
          void toggle(language);
        }}
      >
        {state.language === language && state.phase === "loading" ? (
          <Loader2 size={15} className="animate-spin" />
        ) : active ? (
          <Square size={15} />
        ) : (
          <Volume2 size={15} />
        )}
        <span lang={language} dir={language === "ur" ? "rtl" : "ltr"}>
          {label}
        </span>
      </button>
    );
  };
  return (
    <div className="alert-voice" role="group" aria-label={t("listenToAlert")}>
      {button("en", "English")}
      {button("ur", "اردو")}
      {error && (
        <small className="form-error" role="status">
          {error}
        </small>
      )}
    </div>
  );
}
