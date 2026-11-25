import { useId, type ReactNode } from "react";
import type { LucideIcon } from "lucide-react";
import OrbitArtwork from "./OrbitArtwork";

export default function PageIntro({
  eyebrow,
  title,
  description,
  icon,
  action,
  children,
}: {
  eyebrow: ReactNode;
  title: string;
  description?: string;
  icon: LucideIcon;
  action?: ReactNode;
  children?: ReactNode;
}) {
  const id = useId();
  return (
    <section className={`page-intro ${children ? "intro-with-footer" : ""}`} aria-labelledby={id}>
      <OrbitArtwork icon={icon} className="intro-artwork" />
      <div className="page-title-row">
        <div className="page-title-copy">
          <p className="eyebrow">{eyebrow}</p>
          <h1 id={id}>{title}</h1>
          {description && <p className="page-subtitle">{description}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}
