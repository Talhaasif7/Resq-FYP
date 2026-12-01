import { useEffect, useRef, useState } from "react";
import { Mic, Square, Trash2 } from "lucide-react";
import { useTranslation } from "@/contexts/LanguageContext";

type Language = "en" | "ur";

interface Props {
  language: Language;
  disabled: boolean;
  file?: File;
  onChange: (file?: File) => void;
  onRecordingChange: (recording: boolean) => void;
}

export default function VoiceMemoRecorder({
  language,
  disabled,
  file,
  onChange,
  onRecordingChange,
}: Props) {
  const { t } = useTranslation();
  const [recording, setRecording] = useState(false);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState("");
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const timer = useRef<number>();
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  useEffect(() => {
    if (!file) {
      setPreview("");
      return;
    }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  useEffect(
    () => () => {
      window.clearTimeout(timer.current);
      if (recorder.current?.state === "recording") {
        recorder.current.onstop = null;
        recorder.current.stop();
      }
      stream.current?.getTracks().forEach((track) => track.stop());
    },
    [],
  );

  const stop = () => {
    window.clearTimeout(timer.current);
    if (recorder.current?.state === "recording") recorder.current.stop();
  };

  const start = async () => {
    setError("");
    if (!navigator.mediaDevices?.getUserMedia || !("MediaRecorder" in window)) {
      setError(t("microphoneUnavailable"));
      return;
    }
    try {
      const tracks = await navigator.mediaDevices.getUserMedia({ audio: true });
      const type = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"].find((candidate) =>
        MediaRecorder.isTypeSupported?.(candidate),
      );
      if (!type) {
        tracks.getTracks().forEach((track) => track.stop());
        setError(t("microphoneUnavailable"));
        return;
      }
      stream.current = tracks;
      const next = new MediaRecorder(tracks, { mimeType: type });
      const chunks: BlobPart[] = [];
      next.ondataavailable = (event) => {
        if (event.data.size) chunks.push(event.data);
      };
      next.onstop = () => {
        tracks.getTracks().forEach((track) => track.stop());
        stream.current = null;
        setRecording(false);
        onRecordingChange(false);
        const mime = next.mimeType.split(";")[0];
        const blob = new Blob(chunks, { type: mime });
        if (!blob.size || blob.size > 10_000_000) {
          setError(t("recordingTooLarge"));
          return;
        }
        onChangeRef.current(
          new File([blob], `resq-${language}-voice.${mime === "audio/mp4" ? "m4a" : "webm"}`, {
            type: mime,
          }),
        );
      };
      next.onerror = () => {
        tracks.getTracks().forEach((track) => track.stop());
        setRecording(false);
        onRecordingChange(false);
        setError(t("recordingFailed"));
      };
      recorder.current = next;
      next.start(1000);
      setRecording(true);
      onRecordingChange(true);
      timer.current = window.setTimeout(stop, 60_000);
    } catch {
      stream.current?.getTracks().forEach((track) => track.stop());
      stream.current = null;
      setRecording(false);
      onRecordingChange(false);
      setError(t("microphoneDenied"));
    }
  };

  return (
    <div className="voice-recorder" lang={language} dir={language === "ur" ? "rtl" : "ltr"}>
      <strong>{language === "ur" ? t("urduVoiceMemo") : t("englishVoiceMemo")}</strong>
      <div className="voice-recorder-actions">
        <button
          type="button"
          className="action secondary"
          disabled={disabled}
          aria-pressed={recording}
          onClick={() => (recording ? stop() : void start())}
        >
          {recording ? <Square size={16} /> : <Mic size={16} />}
          {t(recording ? "stopRecording" : file ? "recordAgain" : "recordVoice")}
        </button>
        {file && !recording && (
          <button
            type="button"
            className="icon-action"
            disabled={disabled}
            aria-label={t("removeRecording")}
            onClick={() => onChange(undefined)}
          >
            <Trash2 size={16} />
          </button>
        )}
      </div>
      {preview && <audio controls preload="none" src={preview} aria-label={t("voicePreview")} />}
      {recording && (
        <span className="field-note" role="status">
          {t("recordingNow")}
        </span>
      )}
      {error && (
        <span className="form-error" role="alert">
          {error}
        </span>
      )}
    </div>
  );
}
