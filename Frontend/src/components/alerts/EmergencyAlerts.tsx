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
import { lastKnownLocation, locate } from "@/lib/geolocation";
import { distanceKm } from "@/lib/geo";
import type { AlertArea } from "@/lib/emergency-notifications";

const ALERT_RADIUS_KM = 50;
const AREA_LOCATION_MAX_AGE_MS = 30 * 24 * 60 * 60 * 1000;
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
  const { user, isAuthenticated } = useAuth();
  const [latest, setLatest] = useState<EmergencyEvent>();
  // FR-12 broadcast zone: "near" = alerts within 50 km of a saved coarse location.
  const [scope, setScope] = useState<"near" | "all">(
    storage.get("resq:alert-scope") === "near" ? "near" : "all",
  );
  const area = (): AlertArea => {
    if (scope !== "near") return null;
    // An approximate home area changes rarely: a fix up to 30 days old is fine here.
    const saved = lastKnownLocation(Date.now(), AREA_LOCATION_MAX_AGE_MS);
    return saved
      ? {
          latitude: Math.round(saved.latitude * 100) / 100,
          longitude: Math.round(saved.longitude * 100) / 100,
          radius_km: ALERT_RADIUS_KM,
        }
      : null;
  };
  const relevant = (event: EmergencyEvent) => {
    const zone = area();
    return (
      !zone ||
      distanceKm(zone.latitude, zone.longitude, event.alert.latitude, event.alert.longitude) <=
        zone.radius_km
    );
  };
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
    // The feed and map always update; pop-ups, notifications and voice follow the chosen area.
    if (sampleMode || !relevant(event)) return;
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
      !isAuthenticated ||
      Notification.permission !== "granted"
    )
      return;
    void enableDeviceAlerts(language, isAuthenticated, user?.id, area()).catch(() =>
      setMessage(t("deviceAlertsFailed")),
    );
    // area() reads scope and the saved location
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [devices, isAuthenticated, language, t, user?.id, scope]);
  const chooseScope = async (next: "near" | "all") => {
    setMessage("");
    if (next === "near") {
      try {
        await locate();
      } catch {
        setMessage(t("alertAreaNeedsLocation"));
        return;
      }
    }
    setScope(next);
    storage.set("resq:alert-scope", next);
  };
  const devicePermission = async () => {
    setBusy(true);
    setMessage("");
    try {
      if (devices) {
        await disableDeviceAlerts(language);
        setDevices(false);
        storage.set("resq:device-alerts", "false");
      } else {
        const background = await enableDeviceAlerts(language, isAuthenticated, user?.id, area());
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
          <label htmlFor="alert-scope" className="alert-scope">
            {t("alertArea")}
            <select
              id="alert-scope"
              value={scope}
              onChange={(event) => void chooseScope(event.target.value === "near" ? "near" : "all")}
            >
              <option value="all">{t("alertAreaAll")}</option>
              <option value="near">{t("alertAreaNear")}</option>
            </select>
          </label>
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
