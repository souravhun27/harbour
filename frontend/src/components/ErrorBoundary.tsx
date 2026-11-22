import { Component, type ErrorInfo, type ReactNode } from "react";

interface Props {
  children: ReactNode;
  fallbackTitle?: string;
  onReset?: () => void;
}

interface State {
  hasError: boolean;
  error: Error | null;
}

export class ErrorBoundary extends Component<Props, State> {
  public state: State = {
    hasError: false,
    error: null,
  };

  public static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error };
  }

  public componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    console.error("Uncaught runtime error caught by ErrorBoundary:", error, errorInfo);
  }

  private handleReset = () => {
    this.setState({ hasError: false, error: null });
    if (this.props.onReset) {
      this.props.onReset();
    } else {
      window.location.reload();
    }
  };

  public render() {
    if (this.state.hasError) {
      return (
        <div
          role="alert"
          style={{
            margin: "2rem auto",
            maxWidth: "600px",
            padding: "2rem",
            backgroundColor: "var(--surface)",
            border: "1px solid var(--warm-border)",
            borderRadius: "8px",
            boxShadow: "0 2px 8px rgba(0,0,0,0.06)",
            fontFamily: "system-ui, -apple-system, sans-serif",
            color: "var(--text)",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: "0.75rem", marginBottom: "1rem" }}>
            <span style={{ fontSize: "1.75rem" }} aria-hidden="true">⚠️</span>
            <h2 style={{ margin: 0, fontSize: "1.3rem", color: "var(--text)" }}>
              {this.props.fallbackTitle || "Something went wrong loading this section"}
            </h2>
          </div>
          <p style={{ margin: "0 0 1rem", fontSize: "0.95rem", color: "var(--text-2)" }}>
            {this.state.error?.message || "An unexpected error occurred while displaying this view."}
          </p>
          <div style={{ display: "flex", gap: "0.75rem" }}>
            <button
              type="button"
              className="button button-primary"
              onClick={this.handleReset}
              style={{
                backgroundColor: "var(--accent-bg)",
                color: "var(--on-primary)",
                border: "none",
                padding: "0.5rem 1.25rem",
                borderRadius: "4px",
                cursor: "pointer",
                fontWeight: 600,
              }}
            >
              Try again
            </button>
            <button
              type="button"
              className="button button-quiet"
              onClick={() => { window.location.href = "/app"; }}
              style={{
                backgroundColor: "transparent",
                color: "var(--text)",
                border: "1px solid var(--accent)",
                padding: "0.5rem 1.25rem",
                borderRadius: "4px",
                cursor: "pointer",
              }}
            >
              Return to overview
            </button>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
