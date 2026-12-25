import { useEffect, useRef } from "react";
import { Button } from "./ui/Button";

/**
 * In-app confirmation of a costly or destructive action (F-20.09). Nothing is sent until the
 * user presses the confirm button; Escape and "Abbrechen" cancel. Focus starts on "Abbrechen",
 * so a stray Enter does not confirm.
 */
export function ConfirmDialog({
  text,
  confirmLabel,
  onConfirm,
  onCancel,
}: {
  text: string;
  confirmLabel: string;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const cancel = useRef<HTMLButtonElement>(null);
  useEffect(() => cancel.current?.focus(), []);
  return (
    // Escape closes the dialog (WAI-ARIA dialog pattern). The handler sits on the dialog
    // because the keydown bubbles up from the focused button inside it.
    // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions
    <div
      className="confirm-dialog"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="confirm-dialog-text"
      onKeyDown={(e) => {
        if (e.key === "Escape") onCancel();
      }}
    >
      <p id="confirm-dialog-text">{text}</p>
      <div className="confirm-dialog-actions">
        <Button ref={cancel} onClick={onCancel}>
          Abbrechen
        </Button>
        <Button className="confirm-danger" onClick={onConfirm}>
          {confirmLabel}
        </Button>
      </div>
    </div>
  );
}
