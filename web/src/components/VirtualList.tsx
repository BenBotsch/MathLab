import { useEffect, useRef, useState, type ReactNode } from "react";

/** Rows rendered above and below the visible window. */
const OVERSCAN = 5;
/** Viewport height assumed before layout, e.g. in tests without a layout engine. */
const FALLBACK_HEIGHT = 400;

/** Pixel height of a spacer or row; geometry, not a design token. */
const heightOf = (px: number) => ({ height: px });

/**
 * Rows that stack into cards when the list gets narrow (F-15.18). Below `below` pixels of list
 * width the rows are `rowHeight` pixels high and the list carries `data-stacked`, which the
 * stylesheet reads to lay out the cells of a row in several lines. A container query cannot do
 * this alone, because the virtual window needs the row height in pixels.
 */
export interface StackedRows {
  readonly below: number;
  readonly rowHeight: number;
}

/**
 * Vertical list with fixed row height that renders only the rows near the visible window
 * (UI §18.1), so thousands of events or agents stay cheap. Spacers keep the scroll height.
 */
export function VirtualList<T>({
  items,
  rowHeight,
  label,
  renderRow,
  itemKey,
  stacked,
}: {
  items: readonly T[];
  rowHeight: number;
  label: string;
  renderRow: (item: T, index: number) => ReactNode;
  itemKey: (item: T) => string;
  stacked?: StackedRows;
}) {
  const [width, setWidth] = useState<number | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  const below = stacked?.below;
  useEffect(() => {
    const el = ref.current;
    if (below === undefined || el === null) return;
    // Without a layout engine (tests) or ResizeObserver the list keeps its normal rows.
    const measure = () => setWidth(el.clientWidth || null);
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [below]);
  const isStacked =
    stacked !== undefined && width !== null && width < stacked.below;
  if (isStacked) rowHeight = stacked.rowHeight;
  const [scroll, setScroll] = useState({ top: 0, height: FALLBACK_HEIGHT });
  const first = Math.max(0, Math.floor(scroll.top / rowHeight) - OVERSCAN);
  const last = Math.min(
    items.length,
    Math.ceil((scroll.top + scroll.height) / rowHeight) + OVERSCAN,
  );
  return (
    <div
      ref={ref}
      className="virtual-list"
      data-stacked={isStacked || undefined}
      role="list"
      aria-label={label}
      onScroll={(e) =>
        setScroll({
          top: e.currentTarget.scrollTop,
          height: e.currentTarget.clientHeight || FALLBACK_HEIGHT,
        })
      }
    >
      <div style={heightOf(first * rowHeight)} aria-hidden="true" />
      {items.slice(first, last).map((item, i) => (
        <div
          key={itemKey(item)}
          role="listitem"
          className="virtual-row"
          style={heightOf(rowHeight)}
        >
          {renderRow(item, first + i)}
        </div>
      ))}
      <div
        style={heightOf((items.length - last) * rowHeight)}
        aria-hidden="true"
      />
    </div>
  );
}
