import { ArrowUpRight } from "lucide-react";
import { Link } from "react-router-dom";
import Brand from "./Brand";
import { useTranslation } from "@/contexts/LanguageContext";

export default function SiteFooter({ className = "" }: { className?: string }) {
  const { t } = useTranslation();
  return (
    <footer className={`site-footer ${className}`}>
      <Brand compact />
      <p>{t("footerNote")}</p>
      <div className="footer-actions">
        <Link to="/qa?tab=guide">
          {t("readGuide")}
          <ArrowUpRight size={15} />
        </Link>
      </div>
    </footer>
  );
}
