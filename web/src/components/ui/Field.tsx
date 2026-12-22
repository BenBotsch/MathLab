import type { ComponentProps, ReactNode } from "react";

/**
 * A labelled form control (F-26.20). The label wraps the control, so it needs no `id`.
 * `controlFirst` puts the control before its label, as for a checkbox.
 */
export function Field({
  label,
  controlFirst = false,
  children,
  ...props
}: Omit<ComponentProps<"label">, "children"> & {
  label: ReactNode;
  controlFirst?: boolean;
  children: ReactNode;
}) {
  return (
    <label {...props}>
      {controlFirst ? children : label}
      {controlFirst ? label : children}
    </label>
  );
}
