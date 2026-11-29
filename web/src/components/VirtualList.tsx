import { useState, type ReactNode } from "react";

/** Rows rendered above and below the visible window. */
const OVERSCAN = 5;
/** Viewport height assumed before layout, e.g. in tests without a layout engine. */
const FALLBACK_HEIGHT = 400;

/** Pixel height of a spacer or row; geometry, not a design token. */
const heightOf = (px: number) => ({ height: px });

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
}: {
  items: readonly T[];
  rowHeight: number;
  label: string;
  renderRow: (item: T, index: number) => ReactNode;
  itemKey: (item: T) => string;
}) {
  const [scroll, setScroll] = useState({ top: 0, height: FALLBACK_HEIGHT });
  const first = Math.max(0, Math.floor(scroll.top / rowHeight) - OVERSCAN);
  const last = Math.min(
    items.length,
    Math.ceil((scroll.top + scroll.height) / rowHeight) + OVERSCAN,
  );
  return (
    <div
      className="virtual-list"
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
