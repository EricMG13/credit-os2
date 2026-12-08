import { Component, createElement, lazy, type ComponentType, type ReactNode } from "react";
import { Button } from "@/components/base/buttons/button";

/**
 * A lazy component whose failed chunk load can be tried again. React.lazy keeps a rejected import
 * for good, so a retry needs a fresh lazy component.
 */
export function retryableLazy<P extends object>(
  loader: () => Promise<{ default: ComponentType<P> }>,
) {
  let inner = lazy(loader);
  const Loaded = (props: P) => createElement(inner as ComponentType<P>, props);
  return {
    Loaded,
    reset() {
      inner = lazy(loader);
    },
  };
}

type Props = { children: ReactNode; onRetry: () => void };

/** Keeps a failed tab chunk inside the tab: the report header and the app shell stay drawn. */
export class TabLoadBoundary extends Component<Props, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="mt-2 grid justify-items-start gap-3">
        <p className="text-text-secondary" role="alert">
          This section could not be loaded.
        </p>
        <Button
          color="secondary"
          size="sm"
          onClick={() => {
            this.props.onRetry();
            this.setState({ failed: false });
          }}
        >
          Try again
        </Button>
      </div>
    );
  }
}
