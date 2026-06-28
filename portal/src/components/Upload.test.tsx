// Upload component: drag-drop + progress + idempotency feedback.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Upload } from "./Upload";
import { ToastProvider } from "../hooks/useToast";
import { Toasts } from "./Toasts";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return {
    ...actual,
    uploadDocument: vi.fn(),
  };
});

import { uploadDocument } from "../lib/bff";

function setup() {
  const utils = render(
    <ToastProvider>
      <Toasts />
      <Upload dealId="d1" clientId="c1" />
    </ToastProvider>,
  );
  return utils;
}

function fileInput(): HTMLInputElement {
  return document.querySelector('input[type="file"]') as HTMLInputElement;
}

describe("Upload", () => {
  it("renders an accessible drop region + file input", () => {
    setup();
    expect(screen.getByRole("region", { name: /upload/i })).toBeInTheDocument();
    expect(fileInput()).toBeInTheDocument();
  });

  it("uploads on file select and surfaces success", async () => {
    const mocked = uploadDocument as ReturnType<typeof vi.fn>;
    mocked.mockImplementation(
      async (
        _dealId: string,
        file: File,
        _clientId: string,
        onProgress?: (pct: number) => void,
      ) => {
        onProgress?.(100);
        return { document_ulid: "ULID", created: true, filename: file.name };
      },
    );
    setup();
    const file = new File(["pdf"], "annual.pdf", { type: "application/pdf" });
    fireEvent.change(fileInput(), { target: { files: [file] } });
    await waitFor(() => {
      expect(mocked).toHaveBeenCalled();
    });
    await waitFor(() => {
      expect(screen.getByText(/Uploaded annual\.pdf/i)).toBeInTheDocument();
    });
  });

  it("surfaces a 401 as a sign-in prompt", async () => {
    const mocked = uploadDocument as ReturnType<typeof vi.fn>;
    const { BffError } = await import("../lib/bff");
    mocked.mockRejectedValue(new BffError("missing", 401));
    setup();
    fireEvent.change(fileInput(), {
      target: { files: [new File(["x"], "x.pdf")] },
    });
    await waitFor(() => {
      expect(screen.getByText(/Sign in to upload/i)).toBeInTheDocument();
    });
  });
});
