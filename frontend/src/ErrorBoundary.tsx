import { Component, ReactNode } from "react";

interface State { hasError: boolean; error: string; }

export class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  state = { hasError: false, error: "" };

  static getDerivedStateFromError(error: Error) {
    return { hasError: true, error: error.message };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div style={{
          width: "100vw", height: "100vh", background: "#0a0a0f",
          display: "flex", flexDirection: "column",
          alignItems: "center", justifyContent: "center", padding: 24
        }}>
          <p style={{ color: "#ff6eb4", marginBottom: 12 }}>Error capturado:</p>
          <p style={{ color: "#ef4444", fontSize: "0.75rem", textAlign: "center" }}>
            {this.state.error}
          </p>
        </div>
      );
    }
    return this.props.children;
  }
}