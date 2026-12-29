import { Component, type ReactNode } from "react";
import { ViewLoadError } from "../lazyView";
import { Button } from "./ui/Button";
import { ErrorState } from "./ui/ErrorState";

/** A rendering error stays in its area; the rest of the shell keeps working (F-15.29). */
export class ErrorBoundary extends Component<
  { label: string; resetKey?: string | null; children: ReactNode },
  { failed: boolean; notLoaded: boolean }
> {
  override state = { failed: false, notLoaded: false };

  static getDerivedStateFromError(error: unknown) {
    return { failed: true, notLoaded: error instanceof ViewLoadError };
  }

  // Another run, node or view is a new attempt. No `key`: that would remount healthy content.
  override componentDidUpdate(previous: { resetKey?: string | null }) {
    if (this.state.failed && previous.resetKey !== this.props.resetKey)
      this.setState({ failed: false });
  }

  override render() {
    if (!this.state.failed) return this.props.children;
    // The page, run and node are in the address and survive the reload.
    if (this.state.notLoaded)
      return (
        <div className="area-failed">
          <ErrorState>
            {this.props.label} konnte nicht geladen werden.
          </ErrorState>
          <Button onClick={() => window.location.reload()}>
            Seite neu laden
          </Button>
        </div>
      );
    return (
      <div className="area-failed">
        <ErrorState>
          {this.props.label} kann nicht dargestellt werden.
        </ErrorState>
        <Button onClick={() => this.setState({ failed: false })}>
          Erneut versuchen
        </Button>
      </div>
    );
  }
}
