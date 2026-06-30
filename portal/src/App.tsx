// Fany portal shell (AGENTS_10). Auth gate + tabbed deal workspace hosting the
// upload, checklist, graph explorer, simulator, red-flags, and audit-trail
// components. Responsive + accessible (WCAG AA): labelled regions, keyboard
// reachable tabs, live toasts for async feedback.
import { Component, useEffect, useState, type ErrorInfo, type ReactNode } from "react";
import { clearAccessToken, getAccessToken, whoami } from "./lib/bff";
import { ToastProvider, useToast } from "./hooks/useToast";
import { Toasts } from "./components/Toasts";
import { Login } from "./components/Login";
import { Workspace } from "./components/Workspace";
import { Checklist } from "./components/Checklist";
import { GraphExplorer } from "./components/GraphExplorer";
import { Simulator } from "./components/Simulator";
import { RedFlags } from "./components/RedFlags";
import { AuditTrail } from "./components/AuditTrail";
import { Dashboard } from "./components/Dashboard";
import { Settings } from "./components/Settings";
import { Admin } from "./components/Admin";
import { Teams } from "./components/Teams";
import { Notifications } from "./components/Notifications";
import { TeamSelector } from "./components/teams/TeamSelector";

type Tab =
  | "dashboard"
  | "settings"
  | "workspace"
  | "checklist"
  | "graph"
  | "simulator"
  | "flags"
  | "audit"
  | "admin"
  | "teams"
  | "notifications";

const TABS: { id: Tab; label: string }[] = [
  { id: "dashboard", label: "Dashboard" },
  { id: "settings", label: "Settings" },
  { id: "workspace", label: "Workspace" },
  { id: "checklist", label: "Checklist" },
  { id: "graph", label: "Graph" },
  { id: "simulator", label: "Simulator" },
  { id: "flags", label: "Red flags" },
  { id: "audit", label: "Audit" },
  { id: "admin", label: "Admin" },
  { id: "teams", label: "Teams" },
  { id: "notifications", label: "Notifications" },
];

function Shell() {
  const [authed, setAuthed] = useState<boolean | null>(null);
  const [user, setUser] = useState<{ user_id: string; client_id: string } | null>(null);
  const [dealId, setDealId] = useState("");
  const [teamFilter, setTeamFilter] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("dashboard");
  const { push } = useToast();

  useEffect(() => {
    if (!getAccessToken()) {
      setAuthed(false);
      return;
    }
    whoami()
      .then((p) => {
        setUser({ user_id: p.user_id, client_id: p.client_id });
        setAuthed(true);
      })
      .catch(() => {
        setAuthed(false);
      });
  }, []);

  if (authed === null)
    return (
      <main id="main" aria-label="Loading" className="p-6">
        <p className="text-gray-500">Loading…</p>
      </main>
    );
  if (!authed || !user)
    return (
      <main id="main" aria-label="Sign in" className="min-h-screen bg-gray-50">
        <Login
          onLoggedIn={(u, c) => {
            setUser({ user_id: u, client_id: c });
            setAuthed(true);
          }}
        />
      </main>
    );

  const signOut = () => {
    clearAccessToken();
    setUser(null);
    setAuthed(false);
    push("info", "Signed out");
  };

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="bg-white border-b border-gray-200">
        <div className="max-w-6xl mx-auto px-4 py-3 flex items-center justify-between">
          <h1 className="font-semibold">Fany · Deal workspace</h1>
          <div className="flex items-center gap-3 text-sm text-gray-600">
            <span>{user.user_id} · {user.client_id}</span>
            <button
              onClick={signOut}
              className="text-blue-600 hover:underline"
            >
              Sign out
            </button>
          </div>
        </div>
      </header>
      <main id="main" aria-label="Deal workspace" className="max-w-6xl mx-auto px-4 py-6 space-y-6">
        <div className="flex flex-wrap gap-4 items-end">
          <label className="block text-sm">
            Deal ULID
            <input
              value={dealId}
              onChange={(e) => setDealId(e.target.value)}
              placeholder="01J0DEAL000000000000000001"
              className="block w-full max-w-md border border-gray-300 rounded px-2 py-1 font-mono"
            />
          </label>
          <div className="w-64">
            <TeamSelector
              selectedTeamId={teamFilter}
              onChange={setTeamFilter}
              label="Filter by team"
            />
          </div>
        </div>
        <nav role="tablist" aria-label="Workspace sections" className="flex flex-wrap gap-2">
          {TABS.map((t) => (
            <button
              key={t.id}
              role="tab"
              aria-selected={tab === t.id}
              onClick={() => setTab(t.id)}
              className={
                "px-3 py-1 rounded border text-sm " +
                (tab === t.id
                  ? "bg-blue-600 text-white border-blue-600"
                  : "bg-white border-gray-300 hover:bg-gray-50")
              }
            >
              {t.label}
            </button>
          ))}
        </nav>
        {tab === "dashboard" ? (
          <section role="tabpanel" aria-label="Dashboard">
            <Dashboard
              onNewDeal={() => {
                setTab("workspace");
                setDealId("");
              }}
              onUpload={() => {
                setTab("workspace");
              }}
            />
          </section>
        ) : tab === "settings" ? (
          <section role="tabpanel" aria-label="Settings">
            <Settings />
          </section>
        ) : tab === "admin" ? (
          <section role="tabpanel" aria-label="Admin">
            <Admin />
          </section>
        ) : tab === "teams" ? (
          <section role="tabpanel" aria-label="Teams">
            <Teams />
          </section>
        ) : tab === "notifications" ? (
          <section role="tabpanel" aria-label="Notifications">
            <Notifications />
          </section>
        ) : dealId ? (
          <section role="tabpanel" aria-label={tab}>
            {tab === "workspace" && (
              <Workspace dealId={dealId} clientId={user.client_id} />
            )}
            {tab === "checklist" && <Checklist dealId={dealId} />}
            {tab === "graph" && <GraphExplorer dealId={dealId} />}
            {tab === "simulator" && <Simulator dealId={dealId} />}
            {tab === "flags" && (
              <RedFlags dealId={dealId} analystId={user.user_id} />
            )}
            {tab === "audit" && <AuditTrail dealId={dealId} />}
          </section>
        ) : (
          <p className="text-gray-500">Enter a deal ULID to open a workspace.</p>
        )}
      </main>
    </div>
  );
}

class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state: { error: Error | null } = { error: null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Fany portal error:", error, info);
  }
  render() {
    if (this.state.error) {
      return (
        <main className="p-6 max-w-lg mx-auto mt-20 text-center">
          <h1 className="text-xl font-semibold text-red-700 mb-2">Something went wrong</h1>
          <p className="text-gray-600 mb-4">{this.state.error.message}</p>
          <button
            onClick={() => this.setState({ error: null })}
            className="px-4 py-2 bg-blue-600 text-white rounded hover:bg-blue-700"
          >
            Try again
          </button>
        </main>
      );
    }
    return this.props.children;
  }
}

export default function App() {
  return (
    <ErrorBoundary>
      <ToastProvider>
        <Shell />
        <Toasts />
      </ToastProvider>
    </ErrorBoundary>
  );
}
