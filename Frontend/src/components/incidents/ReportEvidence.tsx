import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { Download, Paperclip } from "lucide-react";
import { useTranslation } from "@/contexts/LanguageContext";
import { api, API_URL, readSession } from "@/lib/api";
import { mediaViewSchema } from "@/lib/contracts";

type Media = z.infer<typeof mediaViewSchema>;

export default function ReportEvidence({ reportId }: { reportId: string }) {
  const { t } = useTranslation();
  const [expanded, setExpanded] = useState(false);
  const [urls, setUrls] = useState<Record<string, string>>({});
  const objectUrls = useRef(new Set<string>());
  const [error, setError] = useState("");
  const evidence = useQuery({
    queryKey: ["report-evidence", reportId],
    queryFn: ({ signal }) =>
      api(`/verify/report/${reportId}/media`, z.array(mediaViewSchema), { signal }),
    enabled: expanded,
    retry: 1,
  });
  useEffect(() => {
    const allocated = objectUrls.current;
    return () => allocated.forEach((url) => URL.revokeObjectURL(url));
  }, []);

  const open = async (item: Media) => {
    setError("");
    const token = readSession()?.access_token;
    if (!token) {
      setError(t("requestFailed"));
      return;
    }
    try {
      const response = await fetch(`${API_URL}/verify/report/${reportId}/media/${item.id}`, {
        headers: { Authorization: `Bearer ${token}` },
        cache: "no-store",
      });
      if (!response.ok) throw new Error();
      const blob = await response.blob();
      if (blob.size !== item.size) throw new Error();
      const url = URL.createObjectURL(blob);
      objectUrls.current.add(url);
      setUrls((current) => ({ ...current, [item.id]: url }));
    } catch {
      setError(t("evidenceLoadFailed"));
    }
  };

  return (
    <div className="review-evidence">
      <button
        type="button"
        className="text-action"
        aria-expanded={expanded}
        onClick={() => setExpanded((value) => !value)}
      >
        <Paperclip size={16} />
        {t("showEvidence")}
      </button>
      {expanded && (
        <div className="review-evidence-list">
          {evidence.isPending ? (
            <span className="field-note" role="status">
              {t("connecting")}
            </span>
          ) : evidence.isError ? (
            <button type="button" className="text-action" onClick={() => void evidence.refetch()}>
              {t("retry")}
            </button>
          ) : evidence.data.length === 0 ? (
            <span className="field-note">{t("noEvidence")}</span>
          ) : (
            evidence.data.map((item) => (
              <div className="review-evidence-item" key={item.id}>
                <span>
                  {t(
                    item.kind === "audio"
                      ? "voiceEvidence"
                      : item.kind === "image"
                        ? "photo"
                        : "video",
                  )}
                  {item.language ? ` · ${item.language.toUpperCase()}` : ""}
                </span>
                <button type="button" className="text-action" onClick={() => void open(item)}>
                  <Download size={15} />
                  {t("openEvidence")}
                </button>
                {urls[item.id] && item.kind === "audio" && (
                  <audio controls preload="none" src={urls[item.id]} />
                )}
                {urls[item.id] && item.kind === "image" && (
                  <img src={urls[item.id]} alt={t("reportEvidence")} loading="lazy" />
                )}
                {urls[item.id] && item.kind === "video" && (
                  <video controls preload="none" src={urls[item.id]} />
                )}
              </div>
            ))
          )}
          {error && (
            <span className="form-error" role="alert">
              {error}
            </span>
          )}
        </div>
      )}
    </div>
  );
}
