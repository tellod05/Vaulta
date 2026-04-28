import React from 'react';

export function ConfirmDialog({
  open,
  title = 'Confirm action',
  message,
  confirmText = 'Confirm',
  cancelText = 'Cancel',
  danger = false,
  onConfirm,
  onCancel,
}) {
  if (!open) return null;

  return (
    <div className="modalOverlay" role="presentation" onMouseDown={onCancel}>
      <div
        className="confirmDialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="confirm-dialog-title"
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="confirmGlow" />
        <div className="confirmContent">
          <p className="eyebrow">Human approval</p>
          <h3 id="confirm-dialog-title">{title}</h3>
          <p>{message}</p>
          <div className="confirmActions">
            <button type="button" className="btn" onClick={onCancel}>
              {cancelText}
            </button>
            <button type="button" className={`btn ${danger ? 'dangerBtn' : 'primary'}`} onClick={onConfirm}>
              {confirmText}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
