import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { messages, type TranslationKey } from "@/lib/messages";
import { storage } from "@/lib/storage";

type Language = "en" | "ur";
interface LanguageContextType {
  language: Language;
  setLanguage: (language: Language) => void;
  t: (key: TranslationKey) => string;
  isUrdu: boolean;
}
const LanguageContext = createContext<LanguageContextType | undefined>(undefined);
export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState<Language>(() =>
    storage.get("resq_language") === "ur" ? "ur" : "en",
  );
  useEffect(() => {
    document.documentElement.lang = language;
    document.documentElement.dir = language === "ur" ? "rtl" : "ltr";
    storage.set("resq_language", language);
  }, [language]);
  const t = useCallback(
    (key: TranslationKey) => messages[key][language === "ur" ? 1 : 0],
    [language],
  );
  const value = useMemo(
    () => ({ language, setLanguage, t, isUrdu: language === "ur" }),
    [language, t],
  );
  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>;
}
export function useTranslation() {
  const context = useContext(LanguageContext);
  if (!context) throw new Error("useTranslation must be used within LanguageProvider");
  return context;
}
