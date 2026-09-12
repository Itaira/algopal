import { Component, type ReactNode } from "react";
import { Button, Empty } from "./ui";

/** Keeps one broken page from blanking the whole app. Reset by changing `key` (the route). */
export class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  render() {
    if (!this.state.error) return this.props.children;
    const stale = /dynamically imported module|Importing a module script failed/i.test(this.state.error.message);
    return (
      <div className="page">
        <Empty title={stale ? "The dashboard was updated" : "This page hit an error"}
          action={<Button variant="primary" onClick={() => location.reload()}>Reload the page</Button>}>
          {stale ? "A newer version was built while this tab was open. Reload to load it." : `${this.state.error.message}. The engine keeps running; only this view failed.`}
        </Empty>
      </div>
    );
  }
}
