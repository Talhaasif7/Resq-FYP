import { useEffect, useRef, useState } from "react";
import { Bell, Volume2, X } from "lucide-react";
import { Link } from "react-router-dom";
import { useAuth } from "@/contexts/AuthContext";
import { useTranslation } from "@/contexts/LanguageContext";
import { useEmergencyWebSockets, type EmergencyEvent } from "@/hooks/useEmergencyWebSockets";
import {
  disableDeviceAlerts,
  enableDeviceAlerts,
  showLocalAlert,
} from "@/lib/emergency-notifications";
import { storage } from "@/lib/storage";
import { cancelSpeechFor, speakFor } from "@/lib/speech";
import { incidentFallback, playAlertVoice } from "@/lib/alert-voice";
import AlertVoice from "./AlertVoice";

const voiceOwner = Symbol("emergency-voice");

export default function EmergencyAlerts({
  controls,
  sampleMode = false,
}: {
  controls: boolean;
  sampleMode?: boolean;
}) {
  const { t, language, isUrdu } = useTranslation();
  const { user, isApproved } = useAuth();
  const [latest, setLatest] = useState<EmergencyEvent>();
  const [devices, setDevices] = useState(storage.get("resq:device-alerts") === "true");
  const [audio, setAudio] = useState(storage.get("resq:critical-voice") !== "false");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [unlocked, setUnlocked] = useState(false);
  const lastCritical = useRef<EmergencyEvent>();
  // Critical alerts are read aloud in the selected language: the server's English/Urdu
  // audio (full description) when ready, otherwise the device voice.
  const speak = (event: EmergencyEvent) => {
    const alert = event.alert;
    void playAlertVoice(
      "incident",
      alert.id,
      isUrdu ? "ur" : "en",
      () => undefined,
      incidentFallback({
        ...alert,
        title: `${alert.source === "demo" ? t("sample") + ". " : ""}${alert.title}`,
      }),
    ).catch(() => setMessage(t("voiceUnavailable")));
  };
  useEmergencyWebSockets((event) => {
    if (sampleMode) return;
    setLatest(event);
    if (devices)
      void showLocalAlert(event, language).catch(() => setMessage(t("deviceAlertsFailed")));
    if (event.alert.severity === "critical") {
      lastCritical.current = event;
      if (audio) speak(event);
    }
  });
  useEffect(() => {
    return () => cancelSpeechFor(voiceOwner);
  }, [language]);
  useEffect(() => {
    if (
      !("Notification" in window) ||
      !devices ||
      !isApproved ||
      Notification.permission !== "granted"
    )
      return;
    void enableDeviceAlerts(language, isApproved, user?.id).catch(() =>
      setMessage(t("deviceAlertsFailed")),
    );
  }, [devices, isApproved, language, t, user?.id]);
  const devicePermission = async () => {
    setBusy(true);
    setMessage("");
    try {
      if (devices) {
        await disableDeviceAlerts(language);
        setDevices(false);
        storage.set("resq:device-alerts", "false");
      } else {
        const background = await enableDeviceAlerts(language, isApproved, user?.id);
        setDevices(true);
        storage.set("resq:device-alerts", "true");
        setMessage(t(background ? "backgroundAlertsReady" : "localAlertsReady"));
      }
    } catch {
      setMessage(t("deviceAlertsFailed"));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      {controls && (
        <section className="alerts-controls" aria-label={t("alertPreferences")}>
          <div className="button-row">
            <button
              type="button"
              className="action secondary"
              disabled={busy}
              onClick={() => void devicePermission()}
            >
              <Bell size={16} />
              {t(devices ? "disableDeviceAlerts" : "enableDeviceAlerts")}
            </button>
            <button
              type="button"
              className="action secondary"
              aria-pressed={audio && unlocked}
              onClick={() => {
                if (audio && unlocked) {
                  setAudio(false);
                  storage.set("resq:critical-voice", "false");
                  cancelSpeechFor(voiceOwner);
                } else {
                  setAudio(true);
                  setUnlocked(true);
                  storage.set("resq:critical-voice", "true");
                  if ("speechSynthesis" in window) {
                    window.speechSynthesis.resume();
                    speakFor(voiceOwner, new SpeechSynthesisUtterance(""));
                  }
                  if (
                    lastCritical.current &&
                    Date.now() - Date.parse(lastCritical.current.published_at) < 120000
                  )
                    speak(lastCritical.current);
                }
              }}
            >
              <Volume2 size={16} />
              {t(audio && unlocked ? "muteCriticalVoice" : "enableCriticalVoice")}
            </button>
          </div>
          <p className="field-note">{message || t("enableVoiceNote")}</p>
        </section>
      )}
      {latest && (
        <aside
          className="emergency-toast"
          data-critical={latest.alert.severity === "critical"}
          role="alert"
          aria-live="assertive"
        >
          <button
            type="button"
            className="icon-action"
            aria-label={t("dismissAlert")}
            onClick={() => setLatest(undefined)}
          >
            <X size={18} />
          </button>
          <strong>
            {latest.alert.source === "demo" ? t("simulationAlert") : t("newEmergencyAlert")}
          </strong>
          <p>{isUrdu ? latest.alert.titleUr : latest.alert.title}</p>
          <small>
            {isUrdu ? latest.alert.locationUr : latest.alert.location} · {t(latest.alert.severity)}
          </small>
          <AlertVoice
            kind="incident"
            id={latest.alert.id}
            compact
            fallback={incidentFallback(latest.alert)}
          />
          <Link className="text-action" to="/dashboard">
            {t("viewDashboard")}
          </Link>
        </aside>
      )}
    </>
  );
}
