import { Component, useEffect, useState, type ErrorInfo, type KeyboardEvent, type ReactNode } from "react";
import { clearAccessToken, getAccessToken, whoami, type ActiveDeal } from "./lib/bff";
import { pct } from "./lib/format";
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
import { Portfolio } from "./components/Portfolio";
import { Settings } from "./components/Settings";
import { Admin } from "./components/Admin";
import { Teams } from "./components/Teams";
import { Notifications } from "./components/Notifications";
import { DealSwitcher } from "./components/DealSwitcher";
import { ThemeToggle } from "./components/ThemeToggle";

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
  | "portfolio"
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
  { id: "portfolio", label: "Portfolio", tip: "Monitor portfolio companies: EBITDA trend, drift flags, monthly bill" },
  { id: "notifications", label: "Notifications", tip: "System alerts and activity updates" },
  { id: "settings", label: "Settings", tip: "Preferences, appearance, and integrations" },
  { id: "admin", label: "Admin", tip: "Organization management and system controls" },
];

const TAB_GROUPS: { label: string; tabs: Tab[]; requiresDeal?: boolean }[] = [
  { label: "Overview", tabs: ["dashboard"] },
  { label: "Deal", tabs: ["workspace", "checklist", "graph", "simulator", "flags", "audit"], requiresDeal: true },
  { label: "Org", tabs: ["teams", "portfolio", "notifications", "settings", "admin"] },
];

function Shell() {
  const [authed, setAuthed] = useState<boolean | null>(null);
  const [user, setUser] = useState<{ user_id: string; client_id: string; role: string } | null>(null);
  const [activeDeal, setActiveDeal] = useState<ActiveDeal | null>(null);
  const [switcherOpen, setSwitcherOpen] = useState(false);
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
  const visibleTabs = TABS.filter((t) => t.id !== "admin" || user.role === "admin").map((t) => ({
    ...t,
    disabled: !activeDeal && TAB_GROUPS.some((g) => g.requiresDeal && g.tabs.includes(t.id)),
  }));
  const enabledTabIds = visibleTabs.filter((t) => !t.disabled).map((t) => t.id);

  const selectDeal = (deal: ActiveDeal) => {
    setActiveDeal(deal);
    setTab("workspace");
  };

  const handleTabKeyDown = (e: KeyboardEvent<HTMLButtonElement>, currentId: Tab) => {
    const idx = enabledTabIds.indexOf(currentId);
    if (idx === -1) return;
    let nextIdx: number | null = null;
    if (e.key === "ArrowRight") nextIdx = (idx + 1) % enabledTabIds.length;
    else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + enabledTabIds.length) % enabledTabIds.length;
    else if (e.key === "Home") nextIdx = 0;
    else if (e.key === "End") nextIdx = enabledTabIds.length - 1;
    if (nextIdx === null) return;
    e.preventDefault();
    const nextId = enabledTabIds[nextIdx];
    setTab(nextId);
    document.getElementById(`tab-${nextId}`)?.focus();
  };

  const signOut = () => {
    clearAccessToken();
    setUser(null);
    setAuthed(false);
    push("info", "Signed out");
  };

  return (
    <div className="fany-shell">
      <a href="#main" className="fany-skip-link">Skip to main content</a>
      <header className="fany-header">
        <div className="fany-header__inner">
          <span className="fany-header__brand">
            <svg width="26" height="26" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="6" fill="currentColor"/><path d="M10 8h12M10 8v16M10 16h9" stroke="var(--bg-app)" strokeWidth="3" strokeLinecap="round" fill="none"/></svg>
            Fany
            <span className="fany-header__tagline">Deal diligence</span>
          </span>
          <DealSwitcher activeDeal={activeDeal} onSelect={selectDeal} open={switcherOpen} onOpenChange={setSwitcherOpen} />
          <div className="fany-header__actions">
            <span className="fany-header__user">{user.user_id}</span>
            <ThemeToggle />
            <button onClick={signOut} className="fany-signout">Sign out</button>
          </div>
        </div>
      </header>

      <main id="main" aria-label="Deal workspace" className="fany-main">
        {activeDeal && (
          <div className="fany-deal-context fade-in">
            <span className="fany-deal-context__label">Active deal</span>
            <span className="fany-deal-context__company">{activeDeal.company}</span>
            <span className="fany-badge fany-badge--info">{activeDeal.status}</span>
            <span className="fany-deal-context__delta">
              EBITDA Δ {pct(activeDeal.ebitda_delta_pct)}
            </span>
            <span className="fany-deal-context__spacer" />
            <button className="fany-btn fany-btn--ghost fany-btn--sm" onClick={() => setSwitcherOpen(true)}>
              Switch deal
            </button>
          </div>
        )}

        <div
          role="tablist"
          aria-label="Workspace sections"
          className="fany-tabs-groups fade-in stagger-1"
          style={{ marginBottom: "1.5rem" }}
        >
          {TAB_GROUPS.map((group) => {
            const groupTabs = visibleTabs.filter((t) => group.tabs.includes(t.id));
            if (groupTabs.length === 0) return null;
            const groupDisabled = group.requiresDeal && !activeDeal;
            return (
              <div key={group.label} className="fany-tabs-group">
                <span className="fany-tabs-group__label" aria-hidden="true">
                  {group.label}
                  {groupDisabled && (
                    <span className="fany-tabs-group__hint">
                      <span aria-hidden="true"> · </span>
                      <span id={`${group.label}-tabs-reason`}>Select a deal first</span>
                    </span>
                  )}
                </span>
                <div className="fany-tabs">
                  {groupTabs.map((t) => (
                    <button
                      key={t.id}
                      id={`tab-${t.id}`}
                      role="tab"
                      aria-selected={tab === t.id}
                      aria-controls={`panel-${t.id}`}
                      aria-disabled={t.disabled || undefined}
                      aria-describedby={t.disabled ? `${group.label}-tabs-reason` : undefined}
                      disabled={t.disabled}
                      tabIndex={tab === t.id ? 0 : -1}
                      onClick={() => setTab(t.id)}
                      onKeyDown={(e) => handleTabKeyDown(e, t.id)}
                      className="fany-tab"
                      title={t.disabled ? "Select a deal first" : t.tip}
                    >
                      {t.label}
                    </button>
                  ))}
                </div>
              </div>
            );
          })}
        </div>

        <div className="fade-in stagger-2">
          {tab === "dashboard" ? (
            <section role="tabpanel" id="panel-dashboard" aria-labelledby="tab-dashboard" aria-label="Dashboard">
              <Dashboard
                onNewDeal={() => setSwitcherOpen(true)}
                onUpload={() => (activeDeal ? setTab("workspace") : setSwitcherOpen(true))}
                onSelectDeal={selectDeal}
              />
            </section>
          ) : tab === "settings" ? (
            <section role="tabpanel" id="panel-settings" aria-labelledby="tab-settings" aria-label="Settings"><Settings /></section>
          ) : tab === "admin" ? (
            <section role="tabpanel" id="panel-admin" aria-labelledby="tab-admin" aria-label="Admin"><Admin /></section>
          ) : tab === "teams" ? (
            <section role="tabpanel" id="panel-teams" aria-labelledby="tab-teams" aria-label="Teams"><Teams /></section>
          ) : tab === "portfolio" ? (
            <section role="tabpanel" id="panel-portfolio" aria-labelledby="tab-portfolio" aria-label="Portfolio"><Portfolio /></section>
          ) : tab === "notifications" ? (
            <section role="tabpanel" id="panel-notifications" aria-labelledby="tab-notifications" aria-label="Notifications"><Notifications /></section>
          ) : activeDeal ? (
            <section role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} aria-label={tab}>
              {tab === "workspace" && <Workspace dealId={activeDeal.deal_id} clientId={user.client_id} />}
              {tab === "checklist" && <Checklist dealId={activeDeal.deal_id} />}
              {tab === "graph" && <GraphExplorer dealId={activeDeal.deal_id} />}
              {tab === "simulator" && <Simulator dealId={activeDeal.deal_id} />}
              {tab === "flags" && <RedFlags dealId={activeDeal.deal_id} analystId={user.user_id} />}
              {tab === "audit" && <AuditTrail dealId={activeDeal.deal_id} />}
            </section>
          ) : (
            <div className="fany-empty fade-in">
              <svg className="fany-empty__icon" width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
                <rect x="3" y="7" width="18" height="13" rx="2" />
                <path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
              </svg>
              <p className="fany-empty__text">Select a deal to get started.</p>
              <button className="fany-btn fany-btn--primary" onClick={() => setSwitcherOpen(true)}>
                Choose a deal
              </button>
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
