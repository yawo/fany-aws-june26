// BillingSection (AGENTS_16): subscription management UI. Shows the current
// plan, credit usage, an upgrade prompt, a Stripe customer-portal link, and
// the invoice history table. All actions go through /bff/billing/*; the BFF
// resolves the principal and forwards it as X-User-Id/X-User-Role/X-User-Org.
import { useEffect, useState } from "react";
import {
  BffError,
  createCheckout,
  createPortalSession,
  getSubscription,
  listInvoices,
  type Invoice,
  type Subscription,
  type Tier,
} from "../../lib/bff";
import { useToast } from "../../hooks/useToast";

const TIERS: { id: Tier; label: string; price: string; blurb: string }[] = [
  { id: "starter", label: "Starter", price: "€500/mo", blurb: "3 deals / month" },
  { id: "professional", label: "Professional", price: "€2,000/mo", blurb: "10 deals / month" },
  { id: "enterprise", label: "Enterprise", price: "€8,000/mo", blurb: "50 deals / month + SSO" },
];

export function BillingSection() {
  const [sub, setSub] = useState<Subscription | null>(null);
  const [invoices, setInvoices] = useState<Invoice[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { push } = useToast();

  const load = async () => {
    setError(null);
    try {
      const [s, h] = await Promise.all([getSubscription(), listInvoices()]);
      setSub(s);
      setInvoices(h.invoices);
    } catch (err) {
      if (err instanceof BffError && err.status === 401) {
        setError("Sign in to manage billing.");
      } else {
        setError(err instanceof Error ? err.message : "Failed to load billing");
      }
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const checkout = async (tier: Tier) => {
    setBusy(true);
    try {
      const { checkout_url } = await createCheckout({ tier });
      window.location.href = checkout_url;
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Checkout failed");
    } finally {
      setBusy(false);
    }
  };

  const portal = async () => {
    setBusy(true);
    try {
      const { portal_url } = await createPortalSession();
      window.location.href = portal_url;
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Portal failed");
    } finally {
      setBusy(false);
    }
  };

  if (error) {
    return (
      <section aria-label="Billing" className="space-y-4">
        <p role="alert" className="text-red-600">{error}</p>
      </section>
    );
  }

  if (!sub) {
    return (
      <section aria-label="Billing" className="space-y-4">
        <p className="text-gray-500">Loading billing…</p>
      </section>
    );
  }

  const remaining = Math.max(0, sub.deals_included - sub.deals_used);

  return (
    <section aria-label="Billing" className="space-y-4">
      <CurrentPlanCard
        sub={sub}
        remaining={remaining}
        onPortal={portal}
        disabled={busy}
      />
      <div className="rounded border border-gray-200 bg-white p-4">
        <h2 className="font-semibold text-sm">Change plan</h2>
        <div className="mt-3 grid grid-cols-1 md:grid-cols-3 gap-3">
          {TIERS.map((t) => (
            <TierUpgradeModal
              key={t.id}
              tier={t}
              current={sub.tier}
              onSelect={() => checkout(t.id)}
              disabled={busy}
            />
          ))}
        </div>
      </div>
      <InvoiceHistoryTable invoices={invoices} />
    </section>
  );
}

function CurrentPlanCard({
  sub,
  remaining,
  onPortal,
  disabled,
}: {
  sub: Subscription;
  remaining: number;
  onPortal: () => void;
  disabled: boolean;
}) {
  return (
    <div className="rounded border border-gray-200 bg-white p-4">
      <div className="flex items-baseline justify-between">
        <h2 className="font-semibold text-sm">Current plan</h2>
        <span className="text-xs uppercase tracking-wide text-gray-500">
          {sub.status}
        </span>
      </div>
      <div className="mt-2 flex items-baseline gap-3">
        <span className="text-2xl font-semibold capitalize">{sub.tier}</span>
        <span className="text-sm text-gray-500">
          {sub.deals_used} / {sub.deals_included} deals used this period
        </span>
      </div>
      <p className="text-sm text-gray-500 mt-1">
        {remaining} deal credit{remaining === 1 ? "" : "s"} remaining.
      </p>
      <button
        type="button"
        onClick={onPortal}
        disabled={disabled}
        className="mt-3 px-3 py-1.5 rounded border border-gray-300 text-sm hover:bg-gray-50 disabled:opacity-50"
      >
        Manage subscription
      </button>
    </div>
  );
}

function TierUpgradeModal({
  tier,
  current,
  onSelect,
  disabled,
}: {
  tier: { id: Tier; label: string; price: string; blurb: string };
  current: Tier;
  onSelect: () => void;
  disabled: boolean;
}) {
  const isCurrent = tier.id === current;
  return (
    <div className="rounded border border-gray-200 p-3 flex flex-col gap-2">
      <div className="flex items-baseline justify-between">
        <span className="font-medium text-sm">{tier.label}</span>
        <span className="text-sm text-gray-500">{tier.price}</span>
      </div>
      <p className="text-xs text-gray-500">{tier.blurb}</p>
      <button
        type="button"
        onClick={onSelect}
        disabled={disabled || isCurrent}
        className="mt-1 px-3 py-1.5 rounded bg-blue-600 text-white text-sm hover:bg-blue-700 disabled:opacity-50"
      >
        {isCurrent ? "Current plan" : "Choose"}
      </button>
    </div>
  );
}

function InvoiceHistoryTable({ invoices }: { invoices: Invoice[] }) {
  if (invoices.length === 0) {
    return (
      <div className="rounded border border-gray-200 bg-white p-4">
        <h2 className="font-semibold text-sm">Invoice history</h2>
        <p className="text-sm text-gray-500 mt-1">No invoices yet.</p>
      </div>
    );
  }
  return (
    <div className="rounded border border-gray-200 bg-white p-4">
      <h2 className="font-semibold text-sm">Invoice history</h2>
      <table className="mt-3 w-full text-sm">
        <thead>
          <tr className="text-left text-gray-500">
            <th className="py-1">Date</th>
            <th className="py-1">Amount</th>
            <th className="py-1">Status</th>
            <th className="py-1">Invoice</th>
          </tr>
        </thead>
        <tbody>
          {invoices.map((inv) => (
            <tr key={inv.id} className="border-t border-gray-100">
              <td className="py-1">{new Date(inv.invoice_date).toLocaleDateString()}</td>
              <td className="py-1">
                {(inv.amount_cents / 100).toFixed(2)} {inv.currency}
              </td>
              <td className="py-1 capitalize">{inv.status}</td>
              <td className="py-1">
                {inv.invoice_pdf_url ? (
                  <a
                    href={inv.invoice_pdf_url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-blue-600 hover:underline"
                  >
                    PDF
                  </a>
                ) : (
                  "—"
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
