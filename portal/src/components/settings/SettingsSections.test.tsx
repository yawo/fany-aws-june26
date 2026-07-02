// SettingsSections (AGENTS_13): renders the notifications section from the
// mocked BFF and saves on submit. Mirrors the Dashboard component test.
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../hooks/useToast";
import { Toasts } from "../Toasts";
import { SettingsSections } from "./SettingsSections";

vi.mock("../../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../../lib/bff")>("../../lib/bff");
  return {
    ...actual,
    getSettings: vi.fn(async () => ({
      notifications: {
        email_on_complete: true,
        email_on_flag: false,
        flag_threshold: "high",
        weekly_digest: false,
        deal_status_change: true,
      },
      analysis_defaults: {
        depth: "standard",
        currency: "EUR",
        confidence_threshold: "medium",
        auto_excel: true,
        include_management_agent: true,
      },
      export_formats: {
        pdf_layout: "full",
        excel_template: "standard",
        include_audit_json: false,
      },
      appearance: {
        theme: "system",
        date_format: "DD/MM/YYYY",
        number_format: "european",
      },
    })),
    updateNotifications: vi.fn(async () => ({ success: true })),
    applyTheme: vi.fn(),
  };
});

import { getSettings, updateNotifications } from "../../lib/bff";

describe("SettingsSections", () => {
  it("renders the notifications section with defaults", async () => {
    render(
      <ToastProvider>
        <SettingsSections />
        <Toasts />
      </ToastProvider>,
    );
    // The notifications section heading is <h2>Notifications</h2>; the nav
    // tab also says "Notifications", so scope to the panel.
    const panel = await screen.findByRole("tabpanel");
    expect(within(panel).getByText("Notifications")).toBeInTheDocument();
    expect(getSettings).toHaveBeenCalled();
    expect((screen.getByRole("combobox") as HTMLSelectElement).value).toBe("high");
  });

  it("saves notifications on submit", async () => {
    const user = userEvent.setup();
    render(
      <ToastProvider>
        <SettingsSections />
        <Toasts />
      </ToastProvider>,
    );
    await screen.findByRole("tabpanel");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(updateNotifications).toHaveBeenCalled();
    });
  });

  it("moves between settings tabs with the arrow keys (roving tabindex)", async () => {
    const user = userEvent.setup();
    render(
      <ToastProvider>
        <SettingsSections />
        <Toasts />
      </ToastProvider>,
    );
    await screen.findByRole("tabpanel");

    const notifications = screen.getByRole("tab", { name: "Notifications" });
    const analysis = screen.getByRole("tab", { name: "Analysis" });
    expect(notifications).toHaveAttribute("tabIndex", "0");
    expect(analysis).toHaveAttribute("tabIndex", "-1");

    notifications.focus();
    await user.keyboard("{ArrowRight}");

    expect(analysis).toHaveAttribute("aria-selected", "true");
    expect(analysis).toHaveAttribute("tabIndex", "0");
    expect(analysis).toHaveFocus();
    expect(notifications).toHaveAttribute("tabIndex", "-1");
  });
});
