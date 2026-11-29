import React, { useEffect, useState } from "react";

type Notice = {
  id: number;
  body: string;
  status: "queued" | "review" | "reviewed";
  attempts: number;
  available_at: string;
  order_id: string | null;
  cure_date: string | null;
  excerpts: Record<string, string> | null;
  recommendation: string | null;
  review_note: string | null;
};
type Event = { action: string; detail: string; occurred_at: string };
const statusLabels = { queued: "Queued", review: "Needs review", reviewed: "Reviewed" };

async function api<T>(path = "", payload?: object, signal?: AbortSignal): Promise<T> {
  const response = await fetch("/api/cancellations" + path, {
    signal,
    ...(payload && {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(typeof error.detail === "string" ? error.detail : "Request failed. Try again.");
  }
  return response.json();
}

export function CancellationQueue() {
  const [notices, setNotices] = useState<Notice[]>([]);
  const [selected, setSelected] = useState<number>();
  const [events, setEvents] = useState<Event[]>([]);
  const [body, setBody] = useState("");
  const [note, setNote] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const notice = notices.find((item) => item.id === selected);

  useEffect(() => {
    let active = true;
    let timer: number;
    const controller = new AbortController();
    async function poll() {
      try {
        const items = await api<Notice[]>("", undefined, controller.signal);
        const history = selected === undefined ? [] : await api<Event[]>(`/${selected}/audit`, undefined, controller.signal);
        if (active) {
          setNotices(items);
          setEvents(history);
        }
      } catch (error) {
        if (active) setError((error as Error).message);
      } finally {
        if (active) timer = window.setTimeout(poll, 2000);
      }
    }
    void poll();
    return () => {
      active = false;
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [selected]);

  async function submit() {
    setBusy(true);
    setMessage("");
    setError("");
    try {
      const result = await api<{ id: number; duplicate: boolean }>("", { body });
      setBody("");
      setNote("");
      setEvents([]);
      setSelected(result.id);
      setMessage(result.duplicate ? `Notice #${result.id} was already received.` : `Notice #${result.id} queued.`);
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function review(id: number) {
    setBusy(true);
    setError("");
    try {
      await api(`/${id}/review`, { note });
      setNote("");
      setMessage(`Review saved for notice #${id}.`);
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return <>
    <h1>Cancellation triage</h1>
    {error && <p role="alert" className="alert">{error}</p>}
    {message && <p role="status">{message}</p>}
    <div className="workspace">
      <section aria-label="Cancellation notices">
        <form className="details" onSubmit={(event) => { event.preventDefault(); void submit(); }}>
          <label htmlFor="notice-body">Synthetic cancellation notice</label>
          <textarea id="notice-body" required maxLength={12000} value={body} onChange={(event) => setBody(event.target.value)} />
          <div className="button-group">
            <button className="action" disabled={busy || !body.trim()}>Queue notice</button>
            <button type="button" className="secondary" onClick={() => {
              const deadline = new Date(Date.now() + 3 * 86400000).toISOString().slice(0, 10);
              setBody(`Notice of intent to cancel\nOrder reference: IO-106\nCure date: ${deadline}\nReason: Missed installment`);
            }}>Load example</button>
          </div>
        </form>
        {notices.map((item) => <button key={item.id} className="row" aria-pressed={item.id === selected}
          disabled={busy} onClick={() => {
            if (item.id === selected) return;
            setSelected(item.id);
            setEvents([]);
            setNote("");
          }}>
          <span><strong>Notice #{item.id}</strong><small>{item.order_id ?? "Order unverified"}</small></span>
          <span className="status">{statusLabels[item.status]}{item.cure_date && <small>Due {item.cure_date}</small>}</span>
        </button>)}
      </section>
      <section className="details" aria-label="Notice details">
        {notice ? <>
          <h2>Notice #{notice.id}</h2>
          <p>{statusLabels[notice.status]} · {notice.attempts} attempts</p>
          {notice.status === "queued" && notice.attempts > 0 &&
            <p>Retry scheduled for {new Date(notice.available_at).toLocaleString()}.</p>}
          {notice.recommendation && <p><strong>{notice.recommendation}</strong></p>}
          {notice.excerpts && Object.values(notice.excerpts).length > 0 &&
            <ul>{Object.entries(notice.excerpts).map(([key, text]) => <li key={key}>{text}</li>)}</ul>}
          <details><summary>Original notice</summary><pre>{notice.body}</pre></details>
          {notice.status === "review" && <form onSubmit={(event) => { event.preventDefault(); void review(notice.id); }}>
            <label htmlFor="review-note">Operator review note</label>
            <textarea id="review-note" required maxLength={500} value={note} onChange={(event) => setNote(event.target.value)} />
            <button className="action" disabled={busy || !note.trim()}>Record review</button>
          </form>}
          <h3>Audit history</h3>
          <ul>{events.map((event, index) => <li key={index}>{event.detail} <small>{new Date(event.occurred_at).toLocaleString()}</small></li>)}</ul>
        </> : <p>Select a notice to review its evidence and activity.</p>}
      </section>
    </div>
  </>;
}
