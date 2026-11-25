import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { useMotion } from "@/contexts/MotionContext";

export default function Reveal({
  children,
  className = "",
  delay = 0,
  as: Tag = "div",
}: {
  children: ReactNode;
  className?: string;
  delay?: number;
  as?: "div" | "article" | "section";
}) {
  const ref = useRef<HTMLElement | null>(null);
  const { enabled } = useMotion();
  const [visible, setVisible] = useState(false);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const element = ref.current;
    if (!enabled || !element || !("IntersectionObserver" in window)) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry?.isIntersecting) {
          setVisible(true);
          observer.disconnect();
        }
      },
      { rootMargin: "0px 0px 32px 0px", threshold: 0.08 },
    );
    setReady(true);
    observer.observe(element);
    return () => observer.disconnect();
  }, [enabled]);

  return (
    <Tag
      ref={(element) => {
        ref.current = element;
      }}
      className={`reveal ${className}`}
      data-reveal-ready={ready && enabled}
      data-visible={visible || !enabled}
      style={{ "--reveal-delay": `${delay}ms` } as CSSProperties}
      onFocusCapture={() => setVisible(true)}
    >
      {children}
    </Tag>
  );
}
