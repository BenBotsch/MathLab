import { useEffect, useRef } from "react";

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
        <button type="button" ref={cancel} onClick={onCancel}>
          Abbrechen
        </button>
        <button type="button" className="confirm-danger" onClick={onConfirm}>
          {confirmLabel}
        </button>
      </div>
    </div>
  );
}
