import type { ComponentProps, ReactNode } from "react";

/**
 * A named region with a heading (F-26.20). `label` is its accessible name and, without a
 * `title`, its heading. `level` keeps the heading order of the page.
 */
export function Panel({
  label,
  title = label,
  level,
  children,
  ...props
}: Omit<ComponentProps<"section">, "title"> & {
  label: string;
  title?: ReactNode;
  level: 2 | 3 | 4 | 5;
}) {
  const Heading = `h${level}` as const;
  return (
    <section aria-label={label} {...props}>
      <Heading>{title}</Heading>
      {children}
    </section>
  );
}
