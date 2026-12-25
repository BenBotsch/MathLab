import type { ComponentProps, ReactNode } from "react";

/**
 * A table with a row of column headings (F-26.20). The children are its bodies; `filters` is a
 * second heading row below the headings.
 */
export function DataTable({
  columns,
  filters,
  children,
  ...props
}: ComponentProps<"table"> & {
  columns: readonly ReactNode[];
  filters?: ReactNode;
}) {
  return (
    <table {...props}>
      <thead>
        <tr>
          {columns.map((column, i) => (
            // The columns of one table do not move.
            <th key={i} scope="col">
              {column}
            </th>
          ))}
        </tr>
        {filters}
      </thead>
      {children}
    </table>
  );
}
