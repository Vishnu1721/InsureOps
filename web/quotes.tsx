import React, { useEffect, useState } from "react";

type Quote = {
  carrier: string;
  status: "quoted";
  annual_premium_cents: number;
  occurrence_limit_dollars: number;
  deductible_dollars: number;
  coverage: string;
};

type Decision = {
  carrier: string;
  status: "ineligible" | "timed_out" | "error";
  reasons: string[];
};
type Run = { results: (Quote | Decision)[] | null; rules_version: string };

const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const PORTAL_STATUSES = { ineligible: "Ineligible", timed_out: "Timed out", error: "Error" };

async function quoteRequest<T>(applicationId: string, method = "GET", signal?: AbortSignal): Promise<T> {
  const response = await fetch(`/api/quotes/${applicationId}`, { method, signal });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(typeof error.detail === "string" ? error.detail : "Quote request failed.");
  }
  return response.json();
}

export function QuoteComparison({ applicationId }: { applicationId: string }) {
  const [run, setRun] = useState<Run | null>();
  const [requested, setRequested] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    let timer: number;
    async function poll() {
      try {
        const result = await quoteRequest<Run | null>(applicationId, "GET", controller.signal);
        if (controller.signal.aborted) return;
        setRun(result);
        setError("");
        if (result && !result.results) timer = window.setTimeout(poll, 1000);
      } catch (error) {
        if (!controller.signal.aborted) {
          setError((error as Error).message);
          timer = window.setTimeout(poll, 3000);
        }
      }
    }
    void poll();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [applicationId, requested]);

  async function request() {
    setBusy(true);
    setError("");
    try {
      await quoteRequest(applicationId, "POST");
      setRequested(true);
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const quotes = run?.results?.filter((result): result is Quote => result.status === "quoted")
    .sort((a, b) => a.annual_premium_cents - b.annual_premium_cents) ?? [];
  const decisions = run?.results?.filter((result): result is Decision => result.status !== "quoted") ?? [];

  return <div className="quote-comparison">
    <h3>Simulated carrier quotes</h3>
    <p>Roofing · General liability</p>
    {error && <p role="alert" className="alert">{error}</p>}
    {run === null && !requested && <button className="action" disabled={busy} onClick={() => void request()}>Match carriers and request quotes</button>}
    {(requested || run) && !run?.results && <p role="status">Waiting for carrier results…</p>}
    {run?.results && <>
      <p><small>Eligibility rules {run.rules_version}</small></p>
      {quotes.length > 0 ? <div className="quote-table"><table>
        <caption>Quotes by annual premium</caption>
        <thead><tr><th scope="col">Carrier</th><th scope="col">Annual premium</th><th scope="col">Per-occurrence limit</th><th scope="col">Deductible</th></tr></thead>
        <tbody>{quotes.map((quote) => <tr key={quote.carrier}>
          <th scope="row">{quote.carrier}</th><td>{money.format(quote.annual_premium_cents / 100)}</td>
          <td>{money.format(quote.occurrence_limit_dollars)}</td><td>{money.format(quote.deductible_dollars)}</td>
        </tr>)}</tbody>
      </table></div> : <p>No carrier returned a quote.</p>}
      {decisions.length > 0 && <ul>{decisions.map((decision) => <li key={decision.carrier}>
        <strong>{decision.carrier} · {PORTAL_STATUSES[decision.status]}</strong> · {decision.reasons.join(". ")}
      </li>)}</ul>}
    </>}
  </div>;
}
