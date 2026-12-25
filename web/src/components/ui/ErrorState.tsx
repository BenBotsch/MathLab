import type { ComponentProps } from "react";
import { Button } from "./Button";

/**
 * Says that something failed (F-26.20); it is announced to screen readers. With `onRetry` it
 * offers to ask again (F-26.19). `inline` keeps it inside the line of a form.
 */
export function ErrorState({
  onRetry,
  inline = false,
  ...props
}: Omit<ComponentProps<"p">, "role"> & {
  onRetry?: () => void;
  inline?: boolean;
}) {
  const Tag = inline ? "span" : "p";
  const message = <Tag role="alert" {...props} />;
  if (onRetry === undefined) return message;
  return (
    <div className="load-error">
      {message}
      <Button onClick={onRetry}>Erneut laden</Button>
    </div>
  );
}
