// Toast viewport rendered once at the app root.
import { useToast } from "../hooks/useToast";

export function Toasts() {
  const { toasts, dismiss } = useToast();
  if (toasts.length === 0) return null;
  return (
    <div
      role="region"
      aria-live="polite"
      aria-label="Notifications"
      className="fixed bottom-4 right-4 space-y-2 z-50"
    >
      {toasts.map((t) => (
        <div
          key={t.id}
          className={
            "max-w-sm px-3 py-2 rounded shadow border text-sm " +
            (t.kind === "error"
              ? "bg-red-50 border-red-200 text-red-800"
              : t.kind === "success"
                ? "bg-green-50 border-green-200 text-green-800"
                : "bg-blue-50 border-blue-200 text-blue-800")
          }
        >
          <div className="flex items-start justify-between gap-3">
            <span>{t.message}</span>
            <button
              onClick={() => dismiss(t.id)}
              aria-label="Dismiss"
              className="text-xs text-gray-500 hover:underline"
            >
              ✕
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
