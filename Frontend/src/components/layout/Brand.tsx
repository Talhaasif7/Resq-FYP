import { Link } from "react-router-dom";
import { Shield } from "lucide-react";
import { useTranslation } from "@/contexts/LanguageContext";

export default function Brand({ compact = false }: { compact?: boolean }) {
  const { t } = useTranslation();
  return (
    <Link to="/" className="brand" aria-label="ResQ home">
      <span className="brand-icon">
        <Shield size={23} strokeWidth={2.4} />
      </span>
      <span>
        <strong dir="ltr">
          Res<span>Q</span>
          <span className="brand-period">.</span>
        </strong>
        {!compact && <small>{t("platform")}</small>}
      </span>
    </Link>
  );
}
