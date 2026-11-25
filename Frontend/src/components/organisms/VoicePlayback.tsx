import { useEffect, useRef, useState } from "react";
import { AudioLines, Play, Square } from "lucide-react";
import { useTranslation } from "@/contexts/LanguageContext";
import type { Crisis } from "@/lib/contracts";
import { cancelSpeechFor, speakFor } from "@/lib/speech";

export default function VoicePlayback({ crisis }: { crisis?: Crisis }) {
  const { t, language, isUrdu } = useTranslation();
  const [playing, setPlaying] = useState(false);
  const [error, setError] = useState("");
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const utterance = useRef<SpeechSynthesisUtterance>();
  const owner = useRef(Symbol("manual-voice"));
  useEffect(() => {
    if (!("speechSynthesis" in window)) return;
    const speechOwner = owner.current;
    const load = () => setVoices(window.speechSynthesis.getVoices());
    load();
    window.speechSynthesis.addEventListener("voiceschanged", load);
    return () => {
      window.speechSynthesis.removeEventListener("voiceschanged", load);
      cancelSpeechFor(speechOwner);
    };
  }, []);
  useEffect(() => {
    cancelSpeechFor(owner.current);
    setPlaying(false);
    setError("");
  }, [language, crisis?.id]);
  const play = () => {
    if (playing) {
      cancelSpeechFor(owner.current);
      setPlaying(false);
      return;
    }
    const voice = voices.find((item) => item.lang.toLowerCase().startsWith(language));
    if (!voice || !crisis) {
      setError(t("voiceUnavailable"));
      return;
    }
    const speech = new SpeechSynthesisUtterance(
      `${crisis.source === "demo" ? t("sample") + ". " : ""}${isUrdu ? crisis.titleUr : crisis.title}. ${isUrdu ? crisis.locationUr : crisis.location}. ${t(crisis.severity)}.`,
    );
    speech.voice = voice;
    speech.lang = voice.lang;
    speech.rate = 0.9;
    speech.onend = () => setPlaying(false);
    speech.onerror = () => {
      setPlaying(false);
      setError(t("voiceFailed"));
    };
    utterance.current = speech;
    setError("");
    setPlaying(true);
    speakFor(owner.current, speech);
  };
  return (
    <section className="panel voice-panel">
      <div className="panel-heading">
        <span className="section-icon">
          <AudioLines size={19} />
        </span>
        <h2>{t("voiceAlerts")}</h2>
      </div>
      <div className={`voice-wave ${playing ? "playing" : ""}`} aria-hidden="true">
        {[
          15, 23, 38, 22, 46, 30, 52, 36, 23, 41, 55, 28, 45, 34, 21, 43, 28, 48, 36, 22, 15, 30,
          18, 25,
        ].map((height, i) => (
          <span key={i} style={{ height, animationDelay: `${i * 35}ms` }} />
        ))}
      </div>
      <p>{t("voiceNote")}</p>
      <button className="action secondary w-full" disabled={!crisis} onClick={play}>
        {playing ? <Square size={16} /> : <Play size={16} />}
        {playing ? t("stop") : t("playAlert")}
      </button>
      {error && (
        <p className="form-error" role="status">
          {error}
        </p>
      )}
    </section>
  );
}
