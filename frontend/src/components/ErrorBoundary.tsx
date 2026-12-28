import { Component } from "react";
import type { ReactNode } from "react";

interface Props {
  children: ReactNode;
  /** Render a compact inline error panel instead of full-page crash. */
  compact?: boolean;
  /** Called after catching — use to report to a monitoring endpoint. */
  onError?: (error: Error, info: { componentStack: string }) => void;
}

interface State { error: Error | null }

export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: { componentStack: string }) {
    // Keep errors visible in the structured log stream.
    console.error("[ErrorBoundary]", error, info.componentStack);
    this.props.onError?.(error, info);
  }

  private reset = () => {
    this.setState({ error: null });
  };

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;

    if (this.props.compact) {
      return (
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            justifyContent: "center",
            padding: "32px 24px",
            gap: "10px",
            fontFamily: "system-ui, sans-serif",
            color: "var(--text, #e8e8e8)",
          }}
        >
          <p style={{ fontSize: 13, color: "var(--red, #f87171)", margin: 0 }}>
            Esta seção encontrou um erro.
          </p>
          <button
            onClick={this.reset}
            style={{
              fontSize: 12,
              padding: "5px 14px",
              borderRadius: 6,
              border: "1px solid var(--border, #333)",
              background: "var(--surface-2, #1a1a1a)",
              color: "var(--text, #e8e8e8)",
              cursor: "pointer",
            }}
          >
            Tentar novamente
          </button>
          {import.meta.env.DEV && (
            <pre
              style={{
                fontSize: 10,
                color: "var(--text-muted, #888)",
                maxWidth: 600,
                overflow: "auto",
                textAlign: "left",
                background: "var(--surface-2, #1a1a1a)",
                padding: "10px 12px",
                borderRadius: 6,
                border: "1px solid var(--border, #333)",
                margin: 0,
              }}
            >
              {error.stack}
            </pre>
          )}
        </div>
      );
    }

    return (
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          minHeight: "100vh",
          gap: "12px",
          fontFamily: "system-ui, sans-serif",
          padding: "24px",
          background: "var(--surface, #0f0f0f)",
          color: "var(--text, #e8e8e8)",
        }}
      >
        <p style={{ fontSize: 14, color: "var(--red, #f87171)" }}>
          Algo deu errado. Recarregue a página.
        </p>
        <button
          onClick={() => window.location.reload()}
          style={{
            fontSize: 12,
            padding: "6px 16px",
            borderRadius: 8,
            border: "1px solid var(--border, #333)",
            background: "var(--surface-2, #1a1a1a)",
            color: "var(--text, #e8e8e8)",
            cursor: "pointer",
          }}
        >
          Recarregar
        </button>
        {import.meta.env.DEV && (
          <pre
            style={{
              fontSize: 11,
              color: "var(--text-muted, #888)",
              maxWidth: 600,
              overflow: "auto",
              textAlign: "left",
              background: "var(--surface-2, #1a1a1a)",
              padding: 12,
              borderRadius: 8,
              border: "1px solid var(--border, #333)",
            }}
          >
            {error.stack}
          </pre>
        )}
      </div>
    );
  }
}
