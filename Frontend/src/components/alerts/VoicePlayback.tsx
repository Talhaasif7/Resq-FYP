import { AudioLines } from "lucide-react";
import { useTranslation } from "@/contexts/LanguageContext";
import type { Crisis } from "@/lib/contracts";
import { incidentFallback } from "@/lib/alert-voice";
import AlertVoice from "./AlertVoice";

/** The selected alert, read aloud with its full description in English or Urdu. */
export default function VoicePlayback({ crisis }: { crisis?: Crisis }) {
  const { t, isUrdu } = useTranslation();
  return (
    <section className="panel voice-panel">
      <div className="panel-heading">
        <span className="section-icon">
          <AudioLines size={19} />
        </span>
        <h2>{t("voiceAlerts")}</h2>
      </div>
      <p>{t("voiceBothLanguages")}</p>
      {crisis ? (
        <>
          <p dir="auto">
            <strong>{isUrdu ? crisis.titleUr : crisis.title}</strong>
          </p>
          <AlertVoice kind="incident" id={crisis.id} fallback={incidentFallback(crisis)} />
        </>
      ) : (
        <p className="field-note">{t("noAlerts")}</p>
      )}
    </section>
  );
}
