// Notifications component (PLAN_ADDITION_1 §15): renders the inbox from the
// mocked BFF; mark-one + mark-all are wired.
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Notifications } from "./Notifications";
import { ToastProvider } from "../hooks/useToast";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return {
    ...actual,
    listNotifications: vi.fn(async () => ({
      notifications: [
        {
          id: "01J0NOT0000000000000000001",
          user_id: "analyst-1",
          type: "credit.low",
          title: "Credits running low",
          body: "You have 1 deal credit remaining.",
          data: {},
          read_at: null,
          emailed_at: null,
          created_at: "2026-01-01T00:00:00Z",
        },
      ],
      total: 1,
      unread: 1,
      page: 1,
      limit: 50,
    })),
    markNotificationRead: vi.fn(async () => ({
      id: "01J0NOT0000000000000000001",
      user_id: "analyst-1",
      type: "credit.low",
      title: "Credits running low",
      body: "You have 1 deal credit remaining.",
      data: {},
      read_at: "2026-01-01T00:00:01Z",
      emailed_at: null,
      created_at: "2026-01-01T00:00:00Z",
    })),
    markAllNotificationsRead: vi.fn(async () => ({ success: true, marked: 1 })),
  };
});

describe("Notifications", () => {
  it("lists notifications and the unread count", async () => {
    render(
      <ToastProvider>
        <Notifications />
      </ToastProvider>,
    );
    await waitFor(() => {
      expect(screen.getByText("Credits running low")).toBeInTheDocument();
    });
    expect(screen.getByText("1 unread")).toBeInTheDocument();
    expect(screen.getByText("Mark read")).toBeInTheDocument();
  });

  it("marks a notification read on click", async () => {
    render(
      <ToastProvider>
        <Notifications />
      </ToastProvider>,
    );
    const button = await screen.findByText("Mark read");
    fireEvent.click(button);
    // The mark-read button disappears once read_at is set.
    await waitFor(() => {
      expect(screen.queryByText("Mark read")).not.toBeInTheDocument();
    });
  });

  it("marks all as read", async () => {
    render(
      <ToastProvider>
        <Notifications />
      </ToastProvider>,
    );
    const all = await screen.findByText("Mark all read");
    fireEvent.click(all);
    await waitFor(() => {
      expect(screen.queryByText("1 unread")).not.toBeInTheDocument();
    });
  });
});
