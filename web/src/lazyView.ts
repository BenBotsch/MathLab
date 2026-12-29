import { lazy, type ComponentType, type LazyExoticComponent } from "react";

/**
 * The code of a view could not be loaded: the server is gone, or it has a new build and no longer
 * the files of this one. React keeps the failure, so only loading the page again helps.
 */
export class ViewLoadError extends Error {
  override name = "ViewLoadError";
}

/**
 * A component whose code is loaded when it is first shown (F-26.23). It needs a `Suspense` above
 * it; `ErrorBoundary` reports a `ViewLoadError`.
 */
export function lazyView<Props>(
  load: () => Promise<ComponentType<Props>>,
): LazyExoticComponent<ComponentType<Props>> {
  return lazy(() =>
    load().then(
      (component) => ({ default: component }),
      (cause: unknown) => {
        throw new ViewLoadError("view code not loaded", { cause });
      },
    ),
  );
}
