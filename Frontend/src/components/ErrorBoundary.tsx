import React from "react";
import { useTranslation } from "@/contexts/LanguageContext";

function SectionFallback({ retry }: { retry: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="empty-state" role="alert">
      <p>{t("sectionError")}</p>
      <button className="action secondary" onClick={retry}>
        {t("retry")}
      </button>
    </div>
  );
}

interface Props {
  children: React.ReactNode;
  fallback?: React.ReactNode;
}

interface State {
  hasError: boolean;
}

class ErrorBoundary extends React.Component<Props, State> {
  state: State = { hasError: false };

  static getDerivedStateFromError(): State {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    console.error("[ErrorBoundary]", error, info);
  }

  render() {
    if (this.state.hasError) {
      return (
        this.props.fallback ?? <SectionFallback retry={() => this.setState({ hasError: false })} />
      );
    }
    return this.props.children;
  }
}

export default ErrorBoundary;
