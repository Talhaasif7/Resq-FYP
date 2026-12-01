import { useState } from "react";
import { Flag } from "lucide-react";
import { useTranslation } from "@/contexts/LanguageContext";
import { flagEntry } from "@/lib/community";

export default function CommunityFlag({ id, onHidden }: { id: string; onHidden: () => void }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  return (
    <div className="community-flag">
      <button className="text-action" type="button" onClick={() => setOpen(!open)}>
        <Flag size={14} /> {t("flagContent")}
      </button>
      {open && (
        <form
          onSubmit={async (event) => {
            event.preventDefault();
            if (reason.trim().length < 8) return;
            setBusy(true);
            setError(false);
            try {
              await flagEntry(id, reason.trim());
              onHidden();
              setOpen(false);
            } catch {
              setError(true);
            } finally {
              setBusy(false);
            }
          }}
        >
          <label>
            {t("moderationReason")}
            <input
              required
              minLength={8}
              maxLength={300}
              value={reason}
              onChange={(event) => setReason(event.target.value)}
            />
          </label>
          <button className="action secondary" type="submit" disabled={busy}>
            {t("hideFlaggedContent")}
          </button>
          {error && <p role="alert">{t("communityActionFailed")}</p>}
        </form>
      )}
    </div>
  );
}
