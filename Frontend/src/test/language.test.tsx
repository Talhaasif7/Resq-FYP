import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { LanguageProvider, useTranslation } from "@/contexts/LanguageContext";

afterEach(() => {
  cleanup();
  localStorage.clear();
  document.documentElement.dir = "ltr";
  document.documentElement.lang = "en";
});
function Fixture() {
  const { t, setLanguage } = useTranslation();
  return <button onClick={() => setLanguage("ur")}>{t("submitReport")}</button>;
}
it("changes both document semantics and messages, then restores the saved language", () => {
  const { unmount } = render(
    <LanguageProvider>
      <Fixture />
    </LanguageProvider>,
  );
  fireEvent.click(screen.getByRole("button"));
  expect(document.documentElement.lang).toBe("ur");
  expect(document.documentElement.dir).toBe("rtl");
  expect(screen.getByRole("button").textContent).toContain("تصدیق کے لیے جمع کریں");
  unmount();
  render(
    <LanguageProvider>
      <Fixture />
    </LanguageProvider>,
  );
  expect(screen.getByRole("button").textContent).toContain("تصدیق کے لیے جمع کریں");
});
