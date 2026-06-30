import { useToast } from "../hooks/useToast";

export function Toasts() {
  const { toasts, dismiss } = useToast();
  if (toasts.length === 0) return null;
  return (
    <div
      role="region"
      aria-live="polite"
      aria-label="Notifications"
      style={{ position: "fixed", bottom: "1.25rem", right: "1.25rem", display: "flex", flexDirection: "column", gap: "0.5rem", zIndex: 50 }}
    >
      {toasts.map((t) => (
        <div
          key={t.id}
          className={`fany-toast fany-toast--${t.kind}`}
        >
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "0.75rem" }}>
            <span>{t.message}</span>
            <button
              onClick={() => dismiss(t.id)}
              aria-label="Dismiss"
              className="fany-btn--ghost"
              style={{ background: "none", border: "none", padding: "0.2rem 0.4rem", fontSize: "0.75rem", color: "var(--text-tertiary)" }}
            >
              ✕
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
