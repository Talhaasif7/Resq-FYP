import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

interface MotionSettings {
  enabled: boolean;
}

const MotionContext = createContext<MotionSettings | undefined>(undefined);
const motionQuery = "(prefers-reduced-motion: reduce)";

export function MotionProvider({ children }: { children: ReactNode }) {
  const [reducedMotion, setReducedMotion] = useState(() => window.matchMedia(motionQuery).matches);
  const enabled = !reducedMotion;

  useEffect(() => {
    const query = window.matchMedia(motionQuery);
    const update = () => setReducedMotion(query.matches);
    query.addEventListener("change", update);
    update();
    return () => query.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    document.documentElement.dataset.motion = enabled ? "on" : "off";
  }, [enabled]);

  useEffect(() => {
    const update = () => {
      document.documentElement.dataset.pageVisible = String(!document.hidden);
    };
    document.addEventListener("visibilitychange", update);
    update();
    return () => document.removeEventListener("visibilitychange", update);
  }, []);

  const value = useMemo(() => ({ enabled }), [enabled]);
  return <MotionContext.Provider value={value}>{children}</MotionContext.Provider>;
}

export function useMotion() {
  const context = useContext(MotionContext);
  if (!context) throw new Error("useMotion requires MotionProvider");
  return context;
}
