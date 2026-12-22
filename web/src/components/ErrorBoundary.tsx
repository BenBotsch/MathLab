import { Component, type ReactNode } from "react";

/** A rendering error stays in its area; the rest of the shell keeps working (F-15.29). */
export class ErrorBoundary extends Component<
  { label: string; resetKey?: string | null; children: ReactNode },
  { failed: boolean }
> {
  override state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  // Another run, node or view is a new attempt. No `key`: that would remount healthy content.
  override componentDidUpdate(previous: { resetKey?: string | null }) {
    if (this.state.failed && previous.resetKey !== this.props.resetKey)
      this.setState({ failed: false });
  }

  override render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="area-failed">
        <p role="alert">{this.props.label} kann nicht dargestellt werden.</p>
        <button type="button" onClick={() => this.setState({ failed: false })}>
          Erneut versuchen
        </button>
      </div>
    );
  }
}
