import { useEffect, useRef, useState, type PointerEvent } from "react";
import { ArrowUpRight, Compass, MapPin, Radio, ShieldCheck } from "lucide-react";
import MapPreview from "./MapPreview";
import { useTranslation } from "@/contexts/LanguageContext";
import { useMotion } from "@/contexts/MotionContext";
import { demoCrises } from "@/data/demo";
import { Link } from "react-router-dom";

export default function SignalScene() {
  const { t, isUrdu } = useTranslation();
  const { enabled } = useMotion();
  const root = useRef<HTMLDivElement>(null);
  const frame = useRef<number | null>(null);
  const [inView, setInView] = useState(true);

  useEffect(() => {
    const element = root.current;
    if (!element || !("IntersectionObserver" in window)) return;
    const observer = new IntersectionObserver(([entry]) =>
      setInView(Boolean(entry?.isIntersecting)),
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const element = root.current;
    return () => {
      if (frame.current !== null) cancelAnimationFrame(frame.current);
      element?.style.removeProperty("--tilt-x");
      element?.style.removeProperty("--tilt-y");
    };
  }, [enabled]);

  const tilt = (event: PointerEvent<HTMLDivElement>) => {
    if (!enabled || event.pointerType !== "mouse" || !root.current) return;
    const bounds = root.current.getBoundingClientRect();
    const x = (event.clientX - bounds.left) / bounds.width - 0.5;
    const y = (event.clientY - bounds.top) / bounds.height - 0.5;
    if (frame.current !== null) cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(() => {
      root.current?.style.setProperty("--tilt-x", `${y * -5}deg`);
      root.current?.style.setProperty("--tilt-y", `${x * 5}deg`);
      frame.current = null;
    });
  };

  return (
    <div
      ref={root}
      className="signal-scene"
      data-in-view={inView}
      onPointerMove={tilt}
      onPointerLeave={() => {
        if (frame.current !== null) cancelAnimationFrame(frame.current);
        root.current?.style.setProperty("--tilt-x", "0deg");
        root.current?.style.setProperty("--tilt-y", "0deg");
      }}
    >
      <div className="signal-atmosphere" aria-hidden="true">
        <span />
        <span />
      </div>
      <div className="signal-orbit orbit-one" aria-hidden="true">
        <span>
          <Compass size={22} />
        </span>
      </div>
      <div className="signal-orbit orbit-two" aria-hidden="true">
        <span>
          <Radio size={20} />
        </span>
      </div>
      <div className="signal-stage">
        <div className="signal-map-top">
          <span>
            <span className="signal-status-dot" />
            {t("consoleTitle")}
          </span>
          <span className="signal-sample">{t("sample")}</span>
        </div>
        <MapPreview crises={demoCrises} />
        <div className="signal-map-bottom">
          <MapPin size={14} />
          {t("consoleSubtitle")}
          <span aria-hidden="true">↗</span>
        </div>
      </div>
      {demoCrises.slice(0, 2).map((crisis, index) => (
        <div
          className={`floating-incident ${index === 0 ? "incident-float-0" : "incident-float-1"}`}
          key={crisis.id}
        >
          <div className="floating-incident-meta">
            <span className={`status-badge ${crisis.severity}`}>{t(crisis.severity)}</span>
            <span>{t("sample")}</span>
          </div>
          <strong>{isUrdu ? crisis.titleUr : crisis.title}</strong>
          <p>
            <MapPin size={13} />
            {isUrdu ? crisis.locationUr : crisis.location}
          </p>
        </div>
      ))}
      <div className="signal-review">
        <span>
          <ShieldCheck size={22} />
        </span>
        <div>
          <strong>{t("humanReviewed")}</strong>
          <small>{t("communityFirst")}</small>
        </div>
      </div>
      <Link to="/dashboard?demo=true" className="signal-explore">
        {t("exploreMap")}
        <ArrowUpRight size={18} />
      </Link>
    </div>
  );
}
