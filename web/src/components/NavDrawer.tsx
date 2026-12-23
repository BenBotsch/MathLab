import { useEffect, useRef, useState } from "react";
import { GlobalNav } from "./GlobalNav";
import { Button } from "./ui/Button";

/**
 * Global navigation of a narrow window (F-15.17): a button in the header opens it over the
 * workspace. Focus moves to the current entry; Escape, the backdrop, the button and choosing a
 * page close it, and focus returns to the button.
 */
export function NavDrawer({
  current,
  onSelect,
  onOpenChange,
}: {
  current: string;
  onSelect: (id: string) => void;
  /** The shell makes the workspace inert while the drawer covers it. */
  onOpenChange: (open: boolean) => void;
}) {
  const [open, setOpen] = useState(false);
  const toggle = useRef<HTMLButtonElement>(null);
  const drawer = useRef<HTMLDivElement>(null);

  useEffect(() => {
    onOpenChange(open);
    if (!open) return;
    const nav = drawer.current;
    (
      nav?.querySelector<HTMLElement>('[aria-current="page"]') ??
      nav?.querySelector<HTMLElement>("button")
    )?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      toggle.current?.focus();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      onOpenChange(false);
    };
  }, [open, onOpenChange]);

  const close = () => {
    setOpen(false);
    toggle.current?.focus();
  };

  return (
    <>
      <Button
        ref={toggle}
        className="nav-toggle"
        aria-label="Navigation"
        aria-expanded={open}
        aria-controls="global-nav"
        onClick={() => setOpen(!open)}
      >
        <span aria-hidden="true">☰</span>
      </Button>
      {open && (
        <div className="nav-drawer" ref={drawer}>
          <GlobalNav
            id="global-nav"
            current={current}
            onSelect={(id) => {
              onSelect(id);
              close();
            }}
          />
          {/* A pointer shortcut; the keyboard closes with Escape or the button. */}
          <div className="nav-backdrop" aria-hidden="true" onClick={close} />
        </div>
      )}
    </>
  );
}
