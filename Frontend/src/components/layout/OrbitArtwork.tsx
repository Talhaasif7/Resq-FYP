import type { LucideIcon } from "lucide-react";

export default function OrbitArtwork({
  icon: Icon,
  className = "",
}: {
  icon: LucideIcon;
  className?: string;
}) {
  return (
    <div className={`orbit-artwork ${className}`} aria-hidden="true">
      <span />
      <span />
      <span />
      <div className="orbit-artwork-symbol">
        <Icon size={64} strokeWidth={1.2} />
      </div>
      <i />
      <i />
    </div>
  );
}
