import type { ComponentProps } from "react";

/**
 * The button of the application (F-26.20). It does nothing by itself inside a form: a button
 * that sends the form says `type="submit"`.
 */
export function Button({
  type = "button",
  ...props
}: ComponentProps<"button">) {
  return <button type={type} {...props} />;
}
