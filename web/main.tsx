import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
import { CancellationQueue } from "./cancellations";
import { Onboarding } from "./onboarding";

type Order = {
  id: string;
  business: string;
  recorded_plan: string;
  signed_plan: string;
  funding_status: string | null;
  observed_at: string | null;
  activated_at: string | null;
  check_result: string;
};
type Audit = { action: string; reason: string; occurred_at: string };

type Evidence = {
  source: string;
  observed_at: string;
  ingested_at: string;
  normalized_value: string;
  raw_payload: string;
};

const labels: Record<string, string> = {
  ready: "Ready",
  payment_plan_mismatch: "Payment plan mismatch",
  missing_lender_record: "Lender record missing",
  stale_lender_record: "Lender record out of date",
  carrier_plan_conflict: "Carrier payment plan conflicts with signed plan",
  stale_carrier_record: "Carrier record out of date",
  funding_pending: "Funding pending",
};
const date = (value: string) => new Date(value).toLocaleString();
const readable = (value: string) => value.replaceAll("_", " ");

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch("/api/orders" + path, options);
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(labels[error.detail] ?? (typeof error.detail === "string" ? error.detail : "Request failed. Try again."));
  }
  return response.json();
}

function Queue() {
  const [orders, setOrders] = useState<Order[]>([]);
  const [selected, setSelected] = useState<string>();
  const [history, setHistory] = useState<Audit[]>([]);
  const [evidence, setEvidence] = useState<Evidence[]>([]);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const order = orders.find((item) => item.id === selected);
  const refresh = () => request<Order[]>("").then(setOrders);

  useEffect(() => {
    refresh().catch((error: Error) => setError(error.message));
  }, []);

  useEffect(() => {
    if (!selected) return;
    const controller = new AbortController();
    Promise.all([
      request<Audit[]>(`/${selected}/audit`, { signal: controller.signal }),
      request<Evidence[]>(`/${selected}/evidence`, { signal: controller.signal }),
    ]).then(([audit, records]) => {
      if (controller.signal.aborted) return;
      setHistory(audit);
      setEvidence(records);
    })
      .catch((error: Error) => {
        if (!controller.signal.aborted) setError(error.message);
      });
    return () => controller.abort();
  }, [selected]);

  async function perform(id: string, action: "correct" | "activate" | "refresh") {
    setBusy(true);
    setError("");
    try {
      await request(`/${id}/${action}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: action === "correct" ? JSON.stringify({ reason }) : undefined,
      });
      setReason("");
      await refresh();
      const [audit, records] = await Promise.all([
        request<Audit[]>(`/${id}/audit`),
        request<Evidence[]>(`/${id}/evidence`),
      ]);
      setHistory(audit);
      setEvidence(records);
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return <>
    <h1>Activation queue</h1>
    {error && <p role="alert" className="alert">{error}</p>}
    <div className="workspace">
      <section aria-label="Orders">
        {orders.map((item) => <button className="row" key={item.id}
          disabled={busy} aria-pressed={selected === item.id}
          onClick={() => {
            if (selected === item.id) return;
            setReason("");
            setHistory([]);
            setEvidence([]);
            setError("");
            setSelected(item.id);
          }}>
          <span><small>{item.id}</small><strong>{item.business}</strong></span>
          <span className="status">{item.activated_at ? "Activated" : labels[item.check_result]}</span>
        </button>)}
      </section>
      <section className="details" aria-label="Order details">
        {order ? <>
          <small>{order.id}</small>
          <h2>{order.business}</h2>
          <dl>
            <dt>Recorded payment plan</dt><dd>{readable(order.recorded_plan)}</dd>
            <dt>Signed payment plan</dt><dd>{readable(order.signed_plan)}</dd>
            <dt>Lender funding</dt><dd>{order.funding_status ?? "Unavailable"}</dd>
            <dt>Lender record observed</dt><dd>{order.observed_at ? date(order.observed_at) : "Unavailable"}</dd>
          </dl>
          {order.activated_at ? <p>Activated {date(order.activated_at)}</p>
          : <>
            <p><strong>{labels[order.check_result]}</strong></p>
            {order.check_result === "payment_plan_mismatch" && <form onSubmit={(event) => {
              event.preventDefault();
              void perform(order.id, "correct");
            }}>
              <label htmlFor="reason">Reason for correction</label>
              <textarea id="reason" required maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
              <button className="action" disabled={busy || !reason.trim()}>Apply signed payment plan</button>
            </form>}
            {order.check_result === "ready" && <button className="action" disabled={busy}
              onClick={() => void perform(order.id, "activate")}>Activate demo order</button>}
          </>}
          <h3>Partner evidence</h3>
          <button className="action" disabled={busy}
            onClick={() => void perform(order.id, "refresh")}>Refresh partner records</button>
          {evidence.length ? <ul>{evidence.map((item) => <li key={item.source + item.observed_at}>
            <details>
              <summary>{item.source} · {readable(item.normalized_value)} · {date(item.observed_at)}</summary>
              <small>Retrieved {date(item.ingested_at)}</small>
              <pre>{item.raw_payload}</pre>
            </details>
          </li>)}</ul> : <p>No partner records retrieved.</p>}
          <h3>Audit history</h3>
          {history.length ? <ul>{history.map((entry, index) => <li key={index}>
            <strong>{readable(entry.action)}</strong> · {entry.reason} <small>{date(entry.occurred_at)}</small>
          </li>)}</ul> : <p>No actions recorded.</p>}
        </> : <p>Select an order to review its activation evidence.</p>}
      </section>
    </div>
  </>;
}

function App() {
  const [view, setView] = useState<"activation" | "cancellations" | "onboarding">("activation");
  return <main>
    <header><strong>InsureOps</strong><span>Synthetic demo</span></header>
    <nav className="button-group" aria-label="Workflows">
      <button className="secondary" aria-pressed={view === "activation"} onClick={() => setView("activation")}>Activation</button>
      <button className="secondary" aria-pressed={view === "cancellations"} onClick={() => setView("cancellations")}>Cancellation triage</button>
      <button className="secondary" aria-pressed={view === "onboarding"} onClick={() => setView("onboarding")}>Onboarding</button>
    </nav>
    {view === "activation" && <Queue />}
    {view === "cancellations" && <CancellationQueue />}
    {view === "onboarding" && <Onboarding />}
  </main>;
}

createRoot(document.getElementById("root")!).render(<App />);
