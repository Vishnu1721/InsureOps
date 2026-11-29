import React, { useEffect, useRef, useState } from "react";
import type { Room } from "livekit-client";
import { QuoteComparison } from "./quotes";

type Answer = { value: string | number; excerpt: string; confirmation_excerpt: string };
type Application = {
  id: string;
  questionnaire_version: string;
  mode: "text" | "voice";
  status: "collecting" | "review" | "approved";
  answers: Record<string, Answer>;
};
type Turn = { turn_id: string; caller_text: string; reply: string };
type Intake = { id: string; greeting: string; voice: { url: string; token: string } | null };

async function api<T>(path = "", body?: object, signal?: AbortSignal): Promise<T> {
  const response = await fetch("/api/onboarding" + path, {
    signal,
    ...(body !== undefined && {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(typeof error.detail === "string" ? error.detail : "The intake request failed.");
  }
  return response.json();
}

export function Onboarding() {
  const [active, setActive] = useState<Intake>();
  const [selected, setSelected] = useState<string>();
  const [drafts, setDrafts] = useState<Application[]>([]);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [callConnected, setCallConnected] = useState(false);
  const [audioBlocked, setAudioBlocked] = useState(false);
  const roomRef = useRef<Room | undefined>(undefined);
  const audioRef = useRef<HTMLDivElement>(null);
  const mounted = useRef(false);
  const pendingTurn = useRef<{ turn_id: string; text: string } | undefined>(undefined);
  const current = drafts.find((draft) => draft.id === selected);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      void roomRef.current?.disconnect();
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let timer: number;
    async function poll() {
      try {
        const [items, transcript] = await Promise.all([
          api<Application[]>("", undefined, controller.signal),
          selected ? api<Turn[]>(`/${selected}/turns`, undefined, controller.signal) : Promise.resolve([]),
        ]);
        if (!controller.signal.aborted) {
          setDrafts(items);
          setTurns(transcript);
        }
      } catch (error) {
        if (!controller.signal.aborted) setError((error as Error).message);
      } finally {
        if (!controller.signal.aborted) timer = window.setTimeout(poll, 1500);
      }
    }
    void poll();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [selected]);

  async function start(mode: "text" | "voice") {
    setBusy(true);
    setError("");
    pendingTurn.current = undefined;
    try {
      const intake = await api<Intake>("", { mode });
      if (!mounted.current) return;
      setActive(intake);
      setSelected(intake.id);
      setTurns([]);
      if (!intake.voice) return;
      const { Room, RoomEvent } = await import("livekit-client");
      if (!mounted.current) return;
      const room = new Room();
      roomRef.current = room;
      room.on(RoomEvent.TrackSubscribed, (track) => {
        if (track.kind === "audio") audioRef.current?.appendChild(track.attach());
      });
      room.on(RoomEvent.TrackUnsubscribed, (track) => {
        track.detach().forEach((element) => element.remove());
      });
      room.on(RoomEvent.AudioPlaybackStatusChanged, () => setAudioBlocked(!room.canPlaybackAudio));
      room.on(RoomEvent.Disconnected, () => {
        setCallConnected(false);
        setAudioBlocked(false);
      });
      await room.connect(intake.voice.url, intake.voice.token);
      if (!mounted.current) {
        await room.disconnect();
        return;
      }
      await room.localParticipant.setMicrophoneEnabled(true);
      setCallConnected(true);
    } catch (error) {
      await roomRef.current?.disconnect();
      setError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function sendTurn(id: string) {
    setBusy(true);
    setError("");
    if (pendingTurn.current?.text !== text) {
      pendingTurn.current = { turn_id: crypto.randomUUID(), text };
    }
    try {
      await api(`/${id}/turns`, pendingTurn.current);
      pendingTurn.current = undefined;
      setText("");
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function approve(id: string) {
    setBusy(true);
    setError("");
    try {
      await api(`/${id}/approve`, {});
      setDrafts((items) => items.map((item) => item.id === id ? { ...item, status: "approved" } : item));
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const ready = current && ["business_name", "state", "employees", "solar"].every((field) => current.answers[field]) &&
    (current.answers.solar.value !== "yes" || current.answers.solar_share);
  const activeSelected = active?.id === selected;

  return <>
    <h1>Contractor onboarding</h1>
    {error && <p role="alert" className="alert">{error}</p>}
    <div ref={audioRef} />
    <div className="workspace">
      <section aria-label="Intake sessions">
        <div className="details">
          <p>Use fictional details for this roofing intake.</p>
          <div className="button-group">
            <button className="action" disabled={busy || callConnected} onClick={() => void start("voice")}>Start voice call</button>
            <button className="secondary" disabled={busy || callConnected} onClick={() => void start("text")}>Start text demo</button>
            {callConnected && <button className="secondary" onClick={() => void roomRef.current?.disconnect()}>End call</button>}
            {audioBlocked && <button className="secondary" onClick={() => void roomRef.current?.startAudio().catch((error: Error) => setError(error.message))}>Enable audio</button>}
          </div>
        </div>
        {drafts.map((draft) => <button key={draft.id} className="row" aria-pressed={selected === draft.id} disabled={busy}
          onClick={() => { if (selected !== draft.id) { setTurns([]); setSelected(draft.id); } }}>
          <span><strong>{draft.answers.business_name?.value ?? "Unnamed contractor"}</strong><small>{draft.mode} · {draft.questionnaire_version}</small></span>
          <span className="status">{draft.status === "review" ? "Operator review" : draft.status}</span>
        </button>)}
      </section>
      <section className="details" aria-label="Intake details">
        {selected ? <>
          <h2>Application draft</h2>
          {current && Object.entries(current.answers).map(([field, answer]) => <details key={field}>
            <summary>{field.replaceAll("_", " ")} · {answer.value}</summary>
            <p>Caller: {answer.excerpt}<br />Confirmation: {answer.confirmation_excerpt}</p>
          </details>)}
          {current?.status === "review" && <p>
            {ready ? <button className="action" disabled={busy} onClick={() => void approve(current.id)}>Approve demo draft</button> : "Operator follow-up needed to complete the draft."}
          </p>}
          {current?.status === "approved" && <QuoteComparison key={current.id} applicationId={current.id} />}
          <h3>Transcript</h3>
          {activeSelected && <p>{active?.greeting}</p>}
          {turns.map((turn) => <div key={turn.turn_id}><p><strong>Caller</strong> {turn.caller_text}</p><p><strong>Agent</strong> {turn.reply}</p></div>)}
          {activeSelected && !active?.voice && (!current || current.status === "collecting") &&
            <form onSubmit={(event) => { event.preventDefault(); void sendTurn(selected); }}>
              <label htmlFor="intake-text">Your answer</label>
              <textarea id="intake-text" value={text} maxLength={1000} onChange={(event) => setText(event.target.value)} />
              <button className="action" disabled={busy || !text.trim()}>Send answer</button>
            </form>}
        </> : <p>Start an intake or select an application draft.</p>}
      </section>
    </div>
  </>;
}
