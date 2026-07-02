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
import { ThemeToggle } from "./components/ThemeToggle";
import { Tooltip } from "./components/Tooltip";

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

const TABS: { id: Tab; label: string; tip: string }[] = [
  { id: "dashboard", label: "Dashboard", tip: "Overview of deals, usage stats, and recent analyses" },
  { id: "workspace", label: "Workspace", tip: "Upload documents and manage deal files" },
  { id: "checklist", label: "Checklist", tip: "Track required document types per deal" },
  { id: "graph", label: "Graph", tip: "Explore entity relationships and connections" },
  { id: "simulator", label: "Simulator", tip: "Run what-if scenarios on deal models" },
  { id: "flags", label: "Red Flags", tip: "AI-detected anomalies and risk signals" },
  { id: "audit", label: "Audit", tip: "Full event trail and provenance tracking" },
  { id: "teams", label: "Teams", tip: "Manage team members and deal assignments" },
  { id: "notifications", label: "Notifications", tip: "System alerts and activity updates" },
  { id: "settings", label: "Settings", tip: "Preferences, appearance, and integrations" },
  { id: "admin", label: "Admin", tip: "Organization management and system controls" },
];

function Shell() {
  const [authed, setAuthed] = useState<boolean | null>(null);
  const [user, setUser] = useState<{ user_id: string; client_id: string; role: string } | null>(null);
  const [dealId, setDealId] = useState("");
  const [teamFilter, setTeamFilter] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("dashboard");
  const { push } = useToast();

  const loadUser = () => {
    whoami()
      .then((p) => {
        setUser({ user_id: p.user_id, client_id: p.client_id, role: p.role });
        setAuthed(true);
      })
      .catch(() => {
        setAuthed(false);
      });
  };

  useEffect(() => {
    if (!getAccessToken()) {
      setAuthed(false);
      return;
    }
    loadUser();
  }, []);

  if (authed === null)
    return (
      <main id="main" aria-label="Loading" className="fany-login">
        <div className="fany-loading">
          <span className="fany-loading__dot" />
          <span className="fany-loading__dot" />
          <span className="fany-loading__dot" />
          <span style={{ marginLeft: "0.5rem" }}>Loading…</span>
        </div>
      </main>
    );

  if (!authed || !user)
    return <Login onLoggedIn={loadUser} />;

  // P3-3: the Admin tab is admin-only (the server also 403s the data calls).
  const visibleTabs = TABS.filter((t) => t.id !== "admin" || user.role === "admin");

  const signOut = () => {
    clearAccessToken();
    setUser(null);
    setAuthed(false);
    push("info", "Signed out");
  };

  return (
    <div style={{ minHeight: "100vh", background: "var(--bg-app)", transition: "background var(--transition-slow)" }}>
      <header className="fany-header">
        <div className="fany-header__inner">
          <span className="fany-header__brand">Fany</span>
          <div className="fany-header__actions">
            <span className="fany-header__user">{user.user_id}</span>
            <ThemeToggle />
            <button onClick={signOut} className="fany-signout">Sign out</button>
          </div>
        </div>
      </header>

      <main id="main" aria-label="Deal workspace" style={{ maxWidth: "76rem", margin: "0 auto", padding: "1.5rem" }}>
        <div className="fade-in" style={{ display: "flex", flexWrap: "wrap", gap: "1rem", alignItems: "end", marginBottom: "1.5rem" }}>
          <div style={{ flex: "1 1 20rem" }}>
            <label className="fany-label">
              Deal ULID
              <Tooltip text="Enter the unique deal identifier (ULID format) to load its workspace." />
            </label>
            <input
              value={dealId}
              onChange={(e) => setDealId(e.target.value)}
              placeholder="01J0DEAL000000000000000001"
              className="fany-input fany-input--mono"
            />
          </div>
          <div style={{ width: "16rem" }}>
            <label className="fany-label">
              Team filter
              <Tooltip text="Narrow the pipeline view to a specific team's deals." />
            </label>
            <TeamSelector selectedTeamId={teamFilter} onChange={setTeamFilter} label="Filter by team" />
          </div>
        </div>

        <nav role="tablist" aria-label="Workspace sections" className="fany-tabs fade-in stagger-1" style={{ marginBottom: "1.5rem" }}>
          {visibleTabs.map((t) => (
            <button
              key={t.id}
              role="tab"
              aria-selected={tab === t.id}
              onClick={() => setTab(t.id)}
              className="fany-tab"
              title={t.tip}
            >
              {t.label}
            </button>
          ))}
        </nav>

        <div className="fade-in stagger-2">
          {tab === "dashboard" ? (
            <section role="tabpanel" aria-label="Dashboard">
              <Dashboard
                onNewDeal={() => { setTab("workspace"); setDealId(""); }}
                onUpload={() => { setTab("workspace"); }}
              />
            </section>
          ) : tab === "settings" ? (
            <section role="tabpanel" aria-label="Settings"><Settings /></section>
          ) : tab === "admin" ? (
            <section role="tabpanel" aria-label="Admin"><Admin /></section>
          ) : tab === "teams" ? (
            <section role="tabpanel" aria-label="Teams"><Teams /></section>
          ) : tab === "notifications" ? (
            <section role="tabpanel" aria-label="Notifications"><Notifications /></section>
          ) : dealId ? (
            <section role="tabpanel" aria-label={tab}>
              {tab === "workspace" && <Workspace dealId={dealId} clientId={user.client_id} />}
              {tab === "checklist" && <Checklist dealId={dealId} />}
              {tab === "graph" && <GraphExplorer dealId={dealId} />}
              {tab === "simulator" && <Simulator dealId={dealId} />}
              {tab === "flags" && <RedFlags dealId={dealId} analystId={user.user_id} />}
              {tab === "audit" && <AuditTrail dealId={dealId} />}
            </section>
          ) : (
            <div className="fany-card" style={{ textAlign: "center", padding: "3rem 2rem" }}>
              <p style={{ color: "var(--text-tertiary)", fontSize: "0.9rem" }}>
                Enter a deal ULID above to open a workspace.
              </p>
            </div>
          )}
        </div>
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
        <main className="fany-error">
          <div className="fany-error__icon">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>
          </div>
          <h1 style={{ fontSize: "1.2rem", fontWeight: 700, color: "var(--text-danger)", marginBottom: "0.5rem" }}>Something went wrong</h1>
          <p style={{ color: "var(--text-secondary)", marginBottom: "1.5rem", fontSize: "0.85rem" }}>{this.state.error.message}</p>
          <button onClick={() => this.setState({ error: null })} className="fany-btn fany-btn--primary">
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
