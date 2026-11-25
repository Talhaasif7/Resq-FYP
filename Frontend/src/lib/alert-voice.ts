import { z } from "zod";
import { api, API_URL } from "./api";
import { cancelSpeechFor, speakFor } from "./speech";

export type VoiceKind = "incident" | "advisory";
export type VoiceLanguage = "en" | "ur";
export type FallbackText = Record<VoiceLanguage, string>;

/** Device-voice text for an incident if the server voice is unavailable. */
export function incidentFallback(crisis: {
  title: string;
  titleUr: string;
  location: string;
  locationUr: string;
  description: string;
  descriptionUr?: string;
}): FallbackText {
  return {
    en: `${crisis.title}. ${crisis.location}. ${crisis.description}`,
    ur: `${crisis.titleUr}۔ ${crisis.locationUr}۔ ${crisis.descriptionUr ?? ""}`,
  };
}

const trackSchema = z.object({
  text: z.string(),
  audio_url: z.string().nullable(),
  ready: z.boolean(),
});
export const voiceScriptSchema = z.object({
  id: z.string(),
  kind: z.enum(["incident", "advisory"]),
  engine: z.enum(["disabled", "loading", "ready", "failed"]),
  en: trackSchema,
  ur: trackSchema,
});
export type VoiceScript = z.infer<typeof voiceScriptSchema>;

const scripts = new Map<string, Promise<VoiceScript>>();
const deviceOwner = Symbol("alert-voice");
let audio: HTMLAudioElement | undefined;
let stopCurrent: (() => void) | undefined;

export function voiceScript(kind: VoiceKind, id: string) {
  const key = `${kind}:${id}`;
  let pending = scripts.get(key);
  if (!pending) {
    pending = api(`/api/v1/voice/${kind}/${id}`, voiceScriptSchema, { authenticate: false });
    scripts.set(key, pending);
    // Scripts change once translation is ready, so cache only briefly.
    pending.then(
      () => setTimeout(() => scripts.delete(key), 60_000),
      () => scripts.delete(key),
    );
  }
  return pending;
}

export function stopAlertVoice() {
  stopCurrent?.();
  stopCurrent = undefined;
}

function deviceSpeak(text: string, language: VoiceLanguage, onEnd: () => void) {
  if (!("speechSynthesis" in window) || !text.trim()) return false;
  const voice = window.speechSynthesis
    .getVoices()
    .find((item) => item.lang.toLowerCase().startsWith(language));
  if (!voice) return false;
  const speech = new SpeechSynthesisUtterance(text);
  speech.voice = voice;
  speech.lang = voice.lang;
  speech.rate = 0.92;
  speech.onend = onEnd;
  speech.onerror = onEnd;
  speakFor(deviceOwner, speech);
  stopCurrent = () => cancelSpeechFor(deviceOwner);
  return true;
}

/**
 * Plays an alert in English or Urdu: the server's generated audio when available,
 * otherwise the device voice. Resolves to how it was played, or rejects when
 * neither is possible.
 */
export async function playAlertVoice(
  kind: VoiceKind,
  id: string,
  language: VoiceLanguage,
  onEnd: () => void,
  fallback?: FallbackText,
): Promise<"server" | "device"> {
  stopAlertVoice();
  let script: VoiceScript | undefined;
  try {
    script = await voiceScript(kind, id);
  } catch {
    /* sample data or offline: fall back to the device voice below */
  }
  const track = script?.[language];
  if (track?.audio_url) {
    audio ??= new Audio();
    const player = audio;
    player.src = `${API_URL}${track.audio_url}`;
    player.onended = onEnd;
    try {
      await player.play();
      stopCurrent = () => {
        player.pause();
        player.currentTime = 0;
        onEnd();
      };
      return "server";
    } catch {
      /* generation failed or autoplay blocked: try the device voice */
    }
  }
  const text = track?.text?.trim() ? track.text : (fallback?.[language] ?? "");
  if (deviceSpeak(text, language, onEnd)) return "device";
  throw new Error("voice-unavailable");
}
