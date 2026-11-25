import type { ReactNode } from "react";
import type { LucideIcon } from "lucide-react";
import Reveal from "@/components/motion/Reveal";

export default function StateCard({
  icon: Icon,
  title,
  description,
  children,
}: {
  icon: LucideIcon;
  title: string;
  description?: string;
  children?: ReactNode;
}) {
  return (
    <Reveal as="section" className="panel state-card">
      <div className="state-emblem" aria-hidden="true">
        <span />
        <Icon size={34} strokeWidth={1.4} />
      </div>
      <h2>{title}</h2>
      {description && <p>{description}</p>}
      {children && <div className="state-actions">{children}</div>}
    </Reveal>
  );
}
