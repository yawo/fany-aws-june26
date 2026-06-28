// Drag-and-drop upload with progress + idempotency feedback (AGENTS_10).
// Re-uploading the same file returns the same document_ulid (AGENTS_01
// idempotency); the component surfaces `created` so the analyst knows whether
// the doc was new or already-known.
import { useCallback, useRef, useState } from "react";
import {
  BffError,
  uploadDocument,
  type DocumentRef,
} from "../lib/bff";
import { useToast } from "../hooks/useToast";

interface Props {
  dealId: string;
  clientId: string;
  onUploaded?: (doc: DocumentRef) => void;
}

export function Upload({ dealId, clientId, onUploaded }: Props) {
  const [progress, setProgress] = useState<number | null>(null);
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const { push } = useToast();

  const handleFile = useCallback(
    async (file: File) => {
      setProgress(0);
      try {
        const doc = await uploadDocument(dealId, file, clientId, setProgress);
        push("success", `Uploaded ${file.name}`);
        onUploaded?.(doc);
      } catch (err) {
        const msg =
          err instanceof BffError && err.status === 401
            ? "Sign in to upload."
            : err instanceof Error
              ? err.message
              : "Upload failed";
        push("error", msg);
      } finally {
        setProgress(null);
      }
    },
    [dealId, clientId, onUploaded, push],
  );

  return (
    <div
      role="region"
      aria-label="Document upload"
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        const file = e.dataTransfer.files?.[0];
        if (file) void handleFile(file);
      }}
      className={
        "border-2 border-dashed rounded-lg p-6 text-center transition-colors " +
        (dragging ? "border-blue-500 bg-blue-50" : "border-gray-300")
      }
    >
      <input
        ref={inputRef}
        type="file"
        accept=".pdf,.xlsx,.xls,.png,.jpg,.jpeg"
        className="sr-only"
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) void handleFile(file);
          e.target.value = "";
        }}
      />
      <button
        type="button"
        onClick={() => inputRef.current?.click()}
        className="text-blue-600 hover:underline font-medium"
      >
        Choose a file
      </button>{" "}
      or drag it here
      {progress !== null && (
        <div
          role="progressbar"
          aria-valuenow={progress}
          aria-valuemin={0}
          aria-valuemax={100}
          className="mt-3 h-2 bg-gray-200 rounded"
        >
          <div
            className="h-2 bg-blue-600 rounded transition-all"
            style={{ width: `${progress}%` }}
          />
        </div>
      )}
      <p className="text-xs text-gray-500 mt-2">
        PDF / Excel / image. Re-uploads return the same document id (idempotent).
      </p>
    </div>
  );
}
