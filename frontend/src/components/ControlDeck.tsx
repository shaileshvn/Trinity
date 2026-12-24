import { useCallback, useEffect, useMemo, useRef, useState, type ComponentType, type FormEvent } from 'react';
import {
  Bell, Bot, CalendarDays, Camera, Check, ChevronLeft, ChevronRight, Copy, Download, ExternalLink, FileText, Globe, Mail, MessageCircle, MonitorPlay, Plug, PlugZap, Plus,
  RefreshCw, Search, Sparkles, Square, Trash2, TrendingUp, Tv, Volume2, VolumeX, X,
} from 'lucide-react';
import { authHeaders } from '../lib/api';
import { hub, onPhone } from '../lib/phone';
import {
  KINDS, ago, bar, blocks, clock12, compact, dayLabel, drew, goalNote, metricsOf, missing, parseTarget, placeApps, reportTalk, reportText, sortIdeas, weekDays,
  type App, type AskKind, type Brief, type CreatorView, type Idea, type IdeaView, type Goal, type Place, type Report, type ReportLine,
} from '../lib/deck';

/** The dashboard around Trinity: the apps wired to her, missions she runs in the
 *  background, and the reports they bring back. */

export type DeckView = '' | 'reports' | 'apps' | 'creator' | 'ideas';

async function call<T>(path: string, body?: object): Promise<T> {
  const r = await fetch(`${hub()}/v1/trinity/${path}`, body
    ? { method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify(body) }
    : { headers: authHeaders() });
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new Error(typeof data?.detail === 'string' ? data.detail : "Trinity didn't answer. Try again.");
  return data as T;
}

const ICONS: Record<string, ComponentType<{ size?: number }>> = {
  chatgpt: Bot, ytstudio: MonitorPlay, instagram: Camera, gmail: Mail, calendar: CalendarDays, whatsapp: MessageCircle,
};
const KIND_ICONS: Record<AskKind, ComponentType<{ size?: number }>> = { topic_videos: TrendingUp, channel_videos: Tv, script: FileText, web: Search };
const AppIcon = ({ id, size = 20 }: { id: string; size?: number }) => {
  const I = ICONS[id] ?? Globe;
  return <I size={size} />;
};

/** Everything the deck shows, kept fresh while the page is open. */
export function useDeck() {
  const [reports, setReports] = useState<ReportLine[]>([]);
  const [apps, setApps] = useState<App[]>([]);
  const [view, setView] = useState<DeckView>('');
  const [open, setOpen] = useState('');
  const load = useCallback(() => {
    call<ReportLine[]>('reports').then(setReports).catch(() => undefined);
  }, []);
  const loadApps = useCallback(() => {
    call<App[]>('connections').then(setApps).catch(() => undefined);
  }, []);
  const busy = reports.some((r) => r.status === 'working' || r.status === 'queued');
  useEffect(() => {
    if (onPhone()) return;
    load();
    const id = setInterval(load, busy ? 1500 : 6000);
    return () => clearInterval(id);
  }, [load, busy]);
  useEffect(() => {
    if (onPhone()) return;
    loadApps();
    const id = setInterval(loadApps, 30000);
    return () => clearInterval(id);
  }, [loadApps]);
  const show = useCallback((id: string) => {
    setOpen(id);
    setView('reports');
  }, []);
  return { reports, apps, setApps, view, setView, open, setOpen, show, load, busy };
}
export type Deck = ReturnType<typeof useDeck>;

/** Behind everything: a targeting frame around her head, over the hologram's own scene. */
export function DeckBackdrop({ busy }: { busy: boolean }) {
  return (
    <div className={`dk-sky ${busy ? 'dk-busy' : ''}`} aria-hidden>
      <DeckStyle />
      <svg className="dk-reticle" viewBox="-300 -300 600 600">
        <g className="dk-slow"><circle r="282" strokeDasharray="2 12" /><circle r="268" strokeDasharray="120 300" strokeWidth="2" /></g>
        <g className="dk-back"><circle r="250" strokeDasharray="1 7" /><circle r="236" strokeDasharray="64 180" strokeWidth="3" className="dk-amber" /></g>
        <path d="M-292-40v80M292-40v80M-40-292h80M-40 292h80" strokeWidth="2" />
      </svg>
      <i className="dk-floor" />
      <i className="dk-scan" />
      <i className="dk-edge dk-left" /><i className="dk-edge dk-rightedge" />
    </div>
  );
}

/** The connected apps, floating around her and wired into her head. */
export function AppOrbit({ deck }: { deck: Deck }) {
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const spots = useMemo(() => placeApps(deck.apps, size.w, size.h), [deck.apps, size]);
  return (
    <div ref={box} className="dk-orbit" role="group" aria-label="Connected apps">
      <svg width={size.w} height={size.h} aria-hidden>
        {spots.map((s) => (
          <g key={s.id} className={s.connected ? 'dk-live' : ''}>
            <path d={s.wire} />
            {s.connected && <path d={s.wire} className="dk-flow" pathLength={100} />}
          </g>
        ))}
      </svg>
      {spots.map((s) => (
        <button key={s.id} className={`dk-node ${s.connected ? 'dk-on' : ''}`} style={{ left: s.x, top: s.y }}
          onClick={() => deck.setView('apps')} title={s.connected ? `${s.name} is connected` : `Connect ${s.name}`}>
          <span>{s.id === 'add' ? <Plus size={20} /> : <AppIcon id={s.id} />}</span>
          <b>{s.name}</b>
        </button>
      ))}
    </div>
  );
}

/** Left panel: give her something to find, and see how it is going. */
export function Missions({ deck }: { deck: Deck }) {
  const [kind, setKind] = useState<AskKind>('topic_videos');
  const [text, setText] = useState('');
  const [count, setCount] = useState(10);
  const [scriptOf, setScriptOf] = useState('');
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const k = KINDS[kind];
  const send = async (e: FormEvent) => {
    e.preventDefault();
    const why = missing(kind, text);
    if (why) return setMsg(why);
    setBusy(true);
    setMsg('');
    try {
      await call('reports', {
        kind, [k.field]: text.trim(), count,
        ...(kind.endsWith('videos') && Number(scriptOf) ? { script_of: Number(scriptOf) } : {}),
      });
      setText('');
      deck.load();
    } catch (err) {
      setMsg((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <form className="dk-ask" onSubmit={send}>
        <div className="dk-kinds" role="radiogroup" aria-label="What to find">
          {(Object.keys(KINDS) as AskKind[]).map((id) => {
            const I = KIND_ICONS[id];
            return (
              <button key={id} type="button" role="radio" aria-checked={kind === id} onClick={() => { setKind(id); setMsg(''); }}>
                <I size={16} /> {KINDS[id].label}
              </button>
            );
          })}
        </div>
        <label className="sr-only" htmlFor="dk-what">{k.ask}</label>
        <input id="dk-what" value={text} onChange={(e) => setText(e.target.value)} placeholder={k.ask} autoComplete="off" />
        <div className="dk-row">
          {kind.endsWith('videos') && (
            <>
              <label>Videos <input id="dk-count" type="number" min={1} max={30} value={count} onChange={(e) => setCount(Math.min(30, Math.max(1, Number(e.target.value) || 1)))} /></label>
              <label>Script of no. <input id="dk-nth" type="number" min={1} max={30} value={scriptOf} placeholder="–" onChange={(e) => setScriptOf(e.target.value)} /></label>
            </>
          )}
          <button className="dk-go" disabled={busy}>{busy ? 'Starting' : k.go}</button>
        </div>
        {msg && <p className="dk-err" role="alert">{msg}</p>}
      </form>
      <ul className="dk-list">
        {deck.reports.slice(0, 6).map((r) => <ReportRow key={r.id} r={r} onOpen={() => deck.show(r.id)} />)}
        {!deck.reports.length && <li className="dk-empty">Nothing yet. Ask here, or say “Trinity, find 10 trending videos on space”.</li>}
      </ul>
      {deck.reports.length > 6 && <button className="dk-link" onClick={() => deck.setView('reports')}>All {deck.reports.length} reports</button>}
      <button className="dk-link" onClick={() => deck.setView('creator')}>My channels and goals</button>
      <button className="dk-link" onClick={() => deck.setView('ideas')}>Ideas and calendar</button>
    </>
  );
}

function ReportRow({ r, onOpen, on }: { r: ReportLine; onOpen: () => void; on?: boolean }) {
  const going = r.status === 'working' || r.status === 'queued';
  return (
    <li>
      <button className={`dk-item dk-${r.status} ${on ? 'dk-sel' : ''}`} onClick={onOpen}>
        <b>{r.title}</b>
        <span>{going ? r.step : r.status === 'done' ? `${r.seen ? 'Ready' : 'New'}, ${ago(r.finished ?? r.created)}` : r.status === 'stopped' ? 'Stopped' : r.error}</span>
        {going && <i aria-hidden />}
      </button>
    </li>
  );
}

/** The big glass panel over the middle: reports, or connections. */
export function DeckSheet({ deck, page, onSay }: { deck: Deck; page?: boolean; onSay?: (text: string) => void }) {
  const { view, setView } = deck;
  if (!view) return null;
  return (
    <section className="dk-sheet" role={page ? undefined : 'dialog'} aria-label={view === 'apps' ? 'Connections' : view === 'creator' ? 'My channels' : view === 'ideas' ? 'Ideas' : 'Reports'}>
      <header>
        <div role="tablist">
          <button role="tab" aria-selected={view === 'reports'} onClick={() => setView('reports')}>Reports</button>
          <button role="tab" aria-selected={view === 'creator'} onClick={() => setView('creator')}>My channels</button>
          <button role="tab" aria-selected={view === 'ideas'} onClick={() => setView('ideas')}>Ideas</button>
          <button role="tab" aria-selected={view === 'apps'} onClick={() => setView('apps')}>Connections</button>
        </div>
        {!page && <button className="dk-x" onClick={() => setView('')} aria-label="Close"><X size={20} /></button>}
      </header>
      {view === 'apps' ? <Connections deck={deck} /> : view === 'creator' ? <Creator deck={deck} /> : view === 'ideas' ? <Ideas /> : <Reports deck={deck} onSay={onSay} />}
    </section>
  );
}

/** Say it in her voice, on a page where she isn't listening. Returns how to stop it. */
function speak(text: string): () => void {
  const stop = new AbortController();
  const audio = new Audio();
  void (async () => {
    const rate = Number(JSON.parse(localStorage.getItem('trinity.settings') || '{}').rate) || 1.05;
    for (const part of text.match(/[^.!?।]+[.!?।]*[”"]?\s*/g) ?? [text]) {
      const r = await fetch(`${hub()}/v1/trinity/speak`, {
        method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }), signal: stop.signal, body: JSON.stringify({ text: part, speed: rate }),
      });
      if (!r.ok) return;
      audio.src = URL.createObjectURL(await r.blob());
      await new Promise<void>((done, fail) => {
        audio.onended = () => done();
        audio.onerror = fail;
        stop.signal.addEventListener('abort', fail, { once: true });
        audio.play().catch(fail);
      }).finally(() => URL.revokeObjectURL(audio.src));
    }
  })().catch(() => undefined);
  return () => { stop.abort(); audio.pause(); };
}

const TOLD = 'trinity.told'; // reports she has talked about already
const MUTE = 'trinity.dash.quiet';

/** Trinity herself, in the corner of the dashboard: her face, telling what the report says. */
function Teller({ r, onSay }: { r: Report; onSay?: (text: string) => void }) {
  const text = reportTalk(r);
  const [n, setN] = useState(0);
  const [shut, setShut] = useState(false);
  const [quiet, setQuiet] = useState(() => localStorage.getItem(MUTE) === '1');
  const stop = useRef<(() => void) | null>(null);
  const say = useCallback((t: string) => {
    stop.current?.();
    if (onSay) onSay(t);
    else stop.current = speak(t);
  }, [onSay]);
  const sayRef = useRef(say);
  sayRef.current = say;
  useEffect(() => {
    setN(0);
    setShut(false);
    const id = setInterval(() => setN((x) => (x >= text.length ? x : x + 2)), 45);
    return () => clearInterval(id);
  }, [text]);
  useEffect(() => {
    const told: string[] = JSON.parse(localStorage.getItem(TOLD) || '[]');
    if (r.status === 'done' && !told.includes(r.id)) {
      localStorage.setItem(TOLD, JSON.stringify([...told.slice(-80), r.id]));
      if (localStorage.getItem(MUTE) !== '1') sayRef.current(text); // aloud the first time only
    }
  }, [r.id, r.status, text]);
  useEffect(() => () => stop.current?.(), [r.id]);
  if (shut) return <button className="dk-face dk-small" onClick={() => setShut(false)} aria-label="Show Trinity"><img src="/trinity-face.webp" alt="" /></button>;
  return (
    <aside className="dk-teller" aria-label="Trinity">
      <p><span className="sr-only">{text}</span><span aria-hidden>{text.slice(0, n)}{n < text.length && <i />}</span></p>
      <div>
        <button onClick={() => { const q = !quiet; setQuiet(q); localStorage.setItem(MUTE, q ? '1' : ''); if (q) stop.current?.(); else say(text); }}
          aria-label={quiet ? 'Let her speak' : 'Keep her quiet'} title={quiet ? 'Let her speak' : 'Keep her quiet'}>{quiet ? <VolumeX size={16} /> : <Volume2 size={16} />}</button>
        <button onClick={() => { stop.current?.(); setShut(true); }} aria-label="Hide" title="Hide"><X size={16} /></button>
      </div>
      <button className="dk-face" onClick={() => say(text)} title="Say it again" aria-label="Say it again"><img src="/trinity-face.webp" alt="" /></button>
    </aside>
  );
}

function Reports({ deck, onSay }: { deck: Deck; onSay?: (text: string) => void }) {
  const line = deck.reports.find((r) => r.id === deck.open) ?? deck.reports[0];
  const [full, setFull] = useState<Report | null>(null);
  const [msg, setMsg] = useState('');
  const id = line?.id, state = line?.status, step = line?.step;
  useEffect(() => {
    if (!id) return setFull(null);
    let on = true;
    setMsg('');
    call<Report>(`reports/${id}`).then((r) => on && setFull(r)).catch((e) => on && setMsg((e as Error).message));
    return () => { on = false; };
  }, [id, state, step]);
  const act = async (what: string) => {
    try {
      const r = await call<{ id?: string }>(`reports/${id}/${what}`, {});
      if (r.id) deck.setOpen(r.id);
      deck.load();
    } catch (e) {
      setMsg((e as Error).message);
    }
  };
  const scriptFrom = async (n: number) => {
    try {
      const r = await call<ReportLine>('reports', { kind: 'script', report: id, script_of: n });
      deck.setOpen(r.id);
      deck.load();
    } catch (e) {
      setMsg((e as Error).message);
    }
  };
  if (!line) return <p className="dk-empty dk-pad">No reports yet. Give her a mission on the left, or just ask her.</p>;
  return (
    <div className="dk-split">
      <ul className="dk-list">{deck.reports.map((r) => <ReportRow key={r.id} r={r} on={r.id === id} onOpen={() => deck.setOpen(r.id)} />)}</ul>
      <article className="dk-doc">
        {msg && <p className="dk-err" role="alert">{msg}</p>}
        {full && full.id === id && <Doc r={full} onAct={act} onScript={scriptFrom} />}
      </article>
      {full && full.id === id && <Teller key={full.id} r={full} onSay={onSay} />}
    </div>
  );
}

function Doc({ r, onAct, onScript }: { r: Report; onAct: (what: string) => void; onScript: (n: number) => void }) {
  const [copied, setCopied] = useState(false);
  const [sure, setSure] = useState(false);
  const going = r.status === 'working' || r.status === 'queued';
  const top = Math.max(1, ...(r.videos ?? []).map((v) => v.views));
  const copy = async () => {
    await navigator.clipboard.writeText(reportText(r)).catch(() => undefined);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  const save = () => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([reportText(r)], { type: 'text/plain;charset=utf-8' }));
    a.download = `${r.title.replace(/[^\p{L}\p{N} -]/gu, '').slice(0, 60).trim() || 'report'}.txt`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  };
  return (
    <>
      <h2>{r.title}</h2>
      <div className="dk-tools">
        {r.status === 'done' && <button onClick={copy}>{copied ? <Check size={16} /> : <Copy size={16} />} {copied ? 'Copied' : 'Copy'}</button>}
        {r.status === 'done' && <button onClick={save}><Download size={16} /> Save as text</button>}
        {going && <button onClick={() => onAct('stop')}><Square size={14} /> Stop</button>}
        {!going && <button onClick={() => onAct('again')}><RefreshCw size={16} /> {r.status === 'done' ? 'Run again' : 'Try again'}</button>}
        {!going && <button onClick={() => (sure ? onAct('remove') : setSure(true))} onBlur={() => setSure(false)}><Trash2 size={16} /> {sure ? 'Remove it?' : 'Remove'}</button>}
      </div>
      {going && <p className="dk-step"><i aria-hidden />{r.step}</p>}
      {r.status === 'failed' && <p className="dk-err">{r.error}</p>}
      {r.notes?.map((n) => <p key={n} className="dk-note">{n}</p>)}
      {r.script && (
        <section>
          <h3>{r.script.n ? `Script from number ${r.script.n}` : 'Script'}</h3>
          <p className="dk-by">
            Written by {r.script.by}{r.script.source && <>, from <a href={r.script.source.url} target="_blank" rel="noopener noreferrer">{r.script.source.title}</a></>}
          </p>
          <div className="dk-script">{r.script.text}</div>
        </section>
      )}
      {!!r.ideas?.length && (
        <section>
          <h3>Video ideas that fit now</h3>
          <ul className="dk-ideas">{r.ideas.map((i) => <li key={i.title}><b>{i.title}</b><span>{i.why}</span></li>)}</ul>
        </section>
      )}
      {!!r.videos?.length && (
        <section>
          <h3>{r.kind === 'channel_videos' ? 'Most viewed' : r.kind === 'creator' ? 'Uploaded or posted this week' : 'Growing fastest'}</h3>
          <ol className="dk-videos">
            {r.videos.map((v, i) => (
              <li key={v.id}>
                <em>{i + 1}</em>
                {v.thumb ? <img src={v.thumb} alt="" loading="lazy" width={128} height={72} /> : <span className="dk-nothumb" aria-hidden>{v.length || 'Post'}</span>}
                <div>
                  <a href={v.url} target="_blank" rel="noopener noreferrer">{v.title} <ExternalLink size={13} aria-hidden /></a>
                  <span>{[v.channel, /[a-z]$/i.test(v.views_text) ? v.views_text : v.views_text && `${v.views_text} views`, v.age, v.length].filter(Boolean).join(' · ')}</span>
                  <i style={{ width: bar(v.views, top) }} aria-hidden />
                </div>
                <button onClick={() => onScript(i + 1)}><Sparkles size={15} /> Write script</button>
              </li>
            ))}
          </ol>
        </section>
      )}
      {r.text && <section className="dk-text">{blocks(r.text).map((b, i) => (b.kind === 'h' ? <h3 key={i}>{b.text}</h3> : b.kind === 'li' ? <p key={i} className="dk-li">{b.text}</p> : <p key={i}>{b.text}</p>))}</section>}
      {!!r.sources?.length && (
        <section>
          <h3>Sources</h3>
          <ol className="dk-src">{r.sources.map((s) => <li key={s.url}><a href={s.url} target="_blank" rel="noopener noreferrer">{s.title || s.url}</a></li>)}</ol>
        </section>
      )}
    </>
  );
}

/** The user's own channels: public figures, this week's uploads, and how the goals stand. */
/** A time of day that saves itself: when the field is left, or a moment after the last change. */
function TimeField({ id, value, disabled, onSave }: { id: string; value: string; disabled: boolean; onSave: (at: string) => void }) {
  const [at, setAt] = useState(value);
  const save = useRef(onSave);
  save.current = onSave;
  useEffect(() => setAt(value), [value]);
  useEffect(() => {
    if (at === value || !/^\d\d:\d\d$/.test(at)) return;
    const wait = setTimeout(() => save.current(at), 1200);
    return () => clearTimeout(wait);
  }, [at, value]);
  return (
    <input id={id} type="time" value={at} disabled={disabled} onChange={(e) => setAt(e.target.value)}
      onBlur={() => { if (at !== value && /^\d\d:\d\d$/.test(at)) save.current(at); }} />
  );
}

function Creator({ deck }: { deck: Deck }) {
  const [view, setV] = useState<CreatorView | null>(null);
  const [who, setWho] = useState('');
  const [kind, setKind] = useState<Place>('youtube');
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState('');
  const [goal, setGoal] = useState<{ channel: string; metric: Goal['metric']; target: string; by: string }>({ channel: '', metric: 'subscribers', target: '', by: '' });
  const load = useCallback(async (fresh = false) => {
    try {
      setV(await call<CreatorView>(fresh ? 'creator?fresh=true' : 'creator'));
    } catch (err) {
      setMsg((err as Error).message);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);
  const act = async (what: string, path: string, body: object, after?: () => void) => {
    setBusy(what);
    setMsg('');
    try {
      await call(path, body);
      after?.();
      await load();
    } catch (err) {
      setMsg((err as Error).message);
    } finally {
      setBusy('');
    }
  };
  const add = (e: FormEvent) => {
    e.preventDefault();
    if (!who.trim()) return setMsg(kind === 'instagram' ? 'Type the page name or paste its link first' : 'Type the channel name, @handle or link first');
    void act('add', 'creator/channels', { who, kind }, () => setWho(''));
  };
  const addGoal = (e: FormEvent) => {
    e.preventDefault();
    const target = parseTarget(goal.target);
    if (!(target >= 1)) return setMsg('Type the goal as a number, like 100000 or 100K');
    void act('goal', 'creator/goals', { ...goal, channel: goalOf?.id ?? '', metric, target }, () => setGoal((g) => ({ ...g, target: '', by: '' })));
  };
  const report = async () => {
    setBusy('report');
    setMsg('');
    try {
      const made = await call<{ id: string }>('creator/report', {});
      deck.load();
      deck.show(made.id);
    } catch (err) {
      setMsg((err as Error).message);
    } finally {
      setBusy('');
    }
  };
  const sayBrief = async () => {
    setBusy('say');
    setMsg('');
    try {
      await call('creator/brief/now', {});
      await load();
    } catch (err) {
      setMsg((err as Error).message);
    } finally {
      setBusy('');
    }
  };
  const setBrief = (change: Partial<Brief>) => void act('brief', 'creator/brief', change);
  const day = (at: number) => new Date(at * 1000).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' });
  const chans = view?.channels ?? [];
  const brief = view?.brief;
  const goalOf = chans.find((c) => c.id === goal.channel) ?? chans[0];
  const metrics = metricsOf(goalOf?.kind);
  const metric = goal.metric in metrics ? goal.metric : 'subscribers';
  return (
    <div className="dk-pad dk-scroll">
      <p className="dk-lead">Your own YouTube channels and Instagram pages. YouTube numbers are the public ones; an Instagram page is read in her own browser. She notes the numbers every day, so the pace and the goals get sharper after a few days.</p>
      <div className="dk-row">
        <button disabled={!!busy} onClick={() => { setBusy('fresh'); void load(true).finally(() => setBusy('')); }}><RefreshCw size={15} /> {busy === 'fresh' ? 'Reading' : 'Update now'}</button>
        <button className="dk-go" disabled={!!busy || !chans.length} onClick={() => void report()}><FileText size={15} /> {busy === 'report' ? 'Starting' : 'Report with a plan'}</button>
      </div>
      {msg && <p className="dk-err" role="alert">{msg}</p>}
      {!view && !msg && <p className="dk-empty">Reading your channels…</p>}
      {view && !chans.length && <p className="dk-empty">No channel or page yet. Add yours below, or say “Trinity, add my channel” or “add my Instagram page” and its name.</p>}
      <div className="dk-apps">
        {chans.map((c) => (
          <article key={c.id} className="dk-chan">
            <h3><a href={c.url} target="_blank" rel="noreferrer">{c.name}</a>{c.kind === 'instagram' && <small>Instagram</small>}</h3>
            {c.error && <p className="dk-err">{c.error}</p>}
            {c.needs_user && <button onClick={() => deck.setView('apps')}><Plug size={14} /> Open Connections</button>}
            {c.kind === 'instagram' ? (
              <dl>
                <div><dt>Followers</dt><dd>{c.subscribers_text || (c.subscribers < 1e6 ? c.subscribers.toLocaleString() : compact(c.subscribers))}</dd></div>
                <div><dt>Posts</dt><dd>{c.videos.toLocaleString()}</dd></div>
                <div><dt>Following</dt><dd>{(c.following ?? 0).toLocaleString()}</dd></div>
                <div><dt>This week</dt><dd>{c.error && !c.uploads.length ? '–' : `${c.week}${c.week_full ? '+' : ''}`}</dd></div>
              </dl>
            ) : (
              <dl>
                <div><dt>Subscribers</dt><dd>{c.subscribers_text || compact(c.subscribers)}</dd></div>
                <div><dt>Views</dt><dd>{compact(c.views)}</dd></div>
                <div><dt>Videos</dt><dd>{c.videos.toLocaleString()}</dd></div>
                <div><dt>This week</dt><dd>{c.week}{c.week_full ? '+' : ''}</dd></div>
              </dl>
            )}
            <p>{c.pace.subscribers != null || c.pace.views != null
              ? `About ${[c.pace.subscribers != null && `${compact(c.pace.subscribers)} ${c.kind === 'instagram' ? 'followers' : 'subscribers'}`, c.pace.views != null && `${compact(c.pace.views)} views`].filter(Boolean).join(' and ')} a day.`
              : 'A daily pace shows after a few days of her notes.'} {c.error && !c.uploads.length ? '' : `Last 7 days: ${c.last7} ${c.kind === 'instagram' ? 'posted' : 'uploaded'}.`}</p>
            {view && c.uploads.some((u) => u.at >= view.week_start) && (
              <ul>
                {c.uploads.filter((u) => u.at >= view.week_start).slice(0, 6).map((u) => (
                  <li key={u.id}><a href={u.url} target="_blank" rel="noreferrer">{u.title || (u.short ? 'Reel' : 'Post')}</a><span>{[day(u.at), drew(u, c.kind), u.short && (c.kind === 'instagram' ? (u.title ? 'Reel' : '') : 'Short')].filter(Boolean).join(' · ')}</span></li>
                ))}
              </ul>
            )}
            <button disabled={!!busy} onClick={() => void act(`rm-${c.id}`, `creator/channels/${c.id}/remove`, {})}><Trash2 size={14} /> Stop tracking</button>
          </article>
        ))}
      </div>
      <form className="dk-add dk-add1" onSubmit={add}>
        <h3>Add your channel or page</h3>
        <label htmlFor="dk-kind">On<select id="dk-kind" value={kind} onChange={(e) => setKind(e.target.value as Place)}><option value="youtube">YouTube</option><option value="instagram">Instagram</option></select></label>
        <label htmlFor="dk-chan">{kind === 'instagram' ? 'Page name or link' : 'Name, @handle or link'}<input id="dk-chan" value={who} onChange={(e) => setWho(e.target.value)} placeholder={kind === 'instagram' ? 'instagram.com/yourpage' : '@yourchannel'} autoComplete="off" /></label>
        <button className="dk-go" disabled={!!busy}>{busy === 'add' ? 'Finding' : 'Add'}</button>
        {kind === 'instagram' && <p>A public page needs no sign-in. If Instagram asks for one, or the page is private, open Connections and connect Instagram: you sign in there yourself.</p>}
      </form>
      {!!chans.length && (
        <>
          <h3 className="dk-h">Goals</h3>
          {!view?.goals.length && <p className="dk-empty">No goal yet. Set one below, or say “Trinity, my goal is 100 thousand subscribers by June”.</p>}
          <ul className="dk-goals">
            {view?.goals.map((g) => (
              <li key={g.id}>
                <div><strong>{g.channel_name}{g.kind === 'instagram' ? ' · Instagram' : ''}</strong><span>{compact(g.now)} of {compact(g.target)} {metricsOf(g.kind)[g.metric]}{g.by ? `, by ${g.by}` : ''}</span><b>{g.percent}%</b></div>
                <div className={`dk-meter${g.on_track === false ? ' dk-late' : ''}`} role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={g.percent} aria-label={`${g.channel_name} ${metricsOf(g.kind)[g.metric]}`}><i style={{ width: `${g.percent}%` }} /></div>
                <p>{goalNote(g)}</p>
                <button disabled={!!busy} onClick={() => void act(`rg-${g.id}`, `creator/goals/${g.id}/remove`, {})} aria-label={`Remove the ${metricsOf(g.kind)[g.metric]} goal of ${g.channel_name}`}><X size={15} /></button>
              </li>
            ))}
          </ul>
          <form className="dk-add dk-goal" onSubmit={addGoal}>
            <h3>Set a goal</h3>
            <label htmlFor="dk-gc">For<select id="dk-gc" value={goalOf?.id ?? ''} onChange={(e) => setGoal({ ...goal, channel: e.target.value })}>{chans.map((c) => <option key={c.id} value={c.id}>{c.name}{c.kind === 'instagram' ? ' (Instagram)' : ''}</option>)}</select></label>
            <label htmlFor="dk-gm">Of<select id="dk-gm" value={metric} onChange={(e) => setGoal({ ...goal, metric: e.target.value as Goal['metric'] })}>{Object.entries(metrics).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label>
            <label htmlFor="dk-gt">How many<input id="dk-gt" value={goal.target} onChange={(e) => setGoal({ ...goal, target: e.target.value })} placeholder={metric === 'videos_week' ? '5' : '100K'} autoComplete="off" /></label>
            {metric !== 'videos_week' && <label htmlFor="dk-gb">By (optional)<input id="dk-gb" type="date" value={goal.by} onChange={(e) => setGoal({ ...goal, by: e.target.value })} /></label>}
            <button className="dk-go" disabled={!!busy}>{busy === 'goal' ? 'Saving' : 'Set goal'}</button>
          </form>
        </>
      )}
      {!!chans.length && brief && (
        <>
          <h3 className="dk-h">Daily brief and alerts</h3>
          <div className="dk-brief">
            <div>
              <label htmlFor="dk-b-on"><input id="dk-b-on" type="checkbox" checked={brief.on} disabled={!!busy} onChange={(e) => setBrief({ on: e.target.checked })} /> Daily brief</label>
              <label htmlFor="dk-b-at">at<TimeField id="dk-b-at" value={brief.at} disabled={!brief.on} onSave={(at) => setBrief({ at })} /></label>
              <small>Once a day she tells you what changed on your channels and pages and what your goals still need. If she is asleep at {clock12(brief.at)}, you hear it when you wake her.</small>
            </div>
            <div>
              <label htmlFor="dk-b-al"><input id="dk-b-al" type="checkbox" checked={brief.alerts} disabled={!!busy} onChange={(e) => setBrief({ alerts: e.target.checked })} /> Milestone alerts</label>
              <small>She tells you once when a channel, a page or a video passes a round number, or a goal is reached.</small>
            </div>
            <div>
              <label htmlFor="dk-b-su"><input id="dk-b-su" type="checkbox" checked={brief.sunday} disabled={!!busy} onChange={(e) => setBrief({ sunday: e.target.checked })} /> Sunday report</label>
              <label htmlFor="dk-b-sa">at<TimeField id="dk-b-sa" value={brief.sunday_at} disabled={!brief.sunday} onSave={(at) => setBrief({ sunday_at: at })} /></label>
              <small>Every Sunday she writes the week's report with a plan for the next week and puts it under Reports.</small>
            </div>
          </div>
          <div className="dk-row dk-brief-go">
            <button disabled={!!busy} onClick={() => void sayBrief()}><Volume2 size={15} /> {busy === 'say' ? 'Reading' : "Say today's brief now"}</button>
          </div>
          {brief.last_text && <p className="dk-said"><b>Last brief, {ago(brief.last_at)}</b>{brief.last_text}</p>}
          {!!brief.told.length && (
            <ul className="dk-told" aria-label="Latest alerts">
              {brief.told.map((a) => <li key={`${a.at}-${a.text}`}><Bell size={14} /><span>{a.text}</span><time>{ago(a.at)}</time></li>)}
            </ul>
          )}
        </>
      )}
    </div>
  );
}

/** The idea bank and the week's calendar. */
function Ideas() {
  const [view, setV] = useState<IdeaView | null>(null);
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState('');
  const [week, setWeek] = useState(0);
  const [draft, setDraft] = useState({ text: '', channel: '', day: '' });
  const load = useCallback(async () => {
    try {
      setV(await call<IdeaView>('ideas'));
    } catch (err) {
      setMsg((err as Error).message);
    }
  }, []);
  useEffect(() => {
    void load();
    const again = setInterval(() => void load(), 15000); // an idea saved by voice shows up by itself
    return () => clearInterval(again);
  }, [load]);
  const act = async (what: string, path: string, body: object, after?: () => void) => {
    setBusy(what);
    setMsg('');
    try {
      setV(await call<IdeaView>(path, body));
      after?.();
    } catch (err) {
      setMsg((err as Error).message);
    } finally {
      setBusy('');
    }
  };
  const add = (e: FormEvent) => {
    e.preventDefault();
    if (!draft.text.trim()) return setMsg('Type the idea first');
    void act('add', 'ideas', draft, () => setDraft((d) => ({ ...d, text: '', day: '' })));
  };
  const change = (i: Idea, body: object) => void act(i.id, `ideas/${i.id}`, body);
  const remove = (i: Idea) => void act(i.id, `ideas/${i.id}/remove`, {});
  const today = view?.today ?? new Date().toLocaleDateString('en-CA');
  const days = weekDays(today, week);
  const { byDay, late, waiting, done } = sortIdeas(view?.ideas ?? [], today, days);
  const where = (i: Idea) => i.channel_name && <small>{i.channel_name}{i.kind === 'instagram' ? ' · Instagram' : ''}</small>;
  const row = (i: Idea) => (
    <li key={i.id}>
      <span>{i.text}{where(i)}{i.day && !i.done && <small className="dk-late-day">was {dayLabel(i.day)}</small>}</span>
      {!i.done && <label htmlFor={`dk-i-${i.id}`}>Plan on<input id={`dk-i-${i.id}`} type="date" value={i.day} disabled={busy === i.id} onChange={(e) => change(i, { day: e.target.value })} /></label>}
      <button disabled={busy === i.id} onClick={() => change(i, { done: !i.done })}>{i.done ? <><RefreshCw size={14} /> Not done</> : <><Check size={14} /> Done</>}</button>
      <button disabled={busy === i.id} onClick={() => remove(i)} aria-label={`Remove “${i.text}”`} title="Remove"><Trash2 size={14} /></button>
    </li>
  );
  return (
    <div className="dk-pad dk-scroll dk-plan">
      <p className="dk-lead">Your video ideas and the days they are planned on. Tell Trinity an idea and she keeps it here; name a day and she puts it on the calendar. You can do both here too.</p>
      {msg && <p className="dk-err" role="alert">{msg}</p>}
      <form className="dk-add dk-idea-add" onSubmit={add}>
        <label htmlFor="dk-i-text">New idea<input id="dk-i-text" value={draft.text} onChange={(e) => setDraft({ ...draft, text: e.target.value })} placeholder="Why trucks have chains" maxLength={200} autoComplete="off" /></label>
        {!!view?.channels.length && (
          <label htmlFor="dk-i-ch">For<select id="dk-i-ch" value={draft.channel} onChange={(e) => setDraft({ ...draft, channel: e.target.value })}><option value="">Any channel</option>{view.channels.map((c) => <option key={c.id} value={c.id}>{c.name}{c.kind === 'instagram' ? ' · Instagram' : ''}</option>)}</select></label>
        )}
        <label htmlFor="dk-i-day">Day (optional)<input id="dk-i-day" type="date" value={draft.day} onChange={(e) => setDraft({ ...draft, day: e.target.value })} /></label>
        <button className="dk-go" disabled={busy === 'add'}>{busy === 'add' ? 'Saving' : 'Add idea'}</button>
      </form>
      <div className="dk-cal-head">
        <h3 className="dk-h">{week === 0 ? 'This week' : week === 1 ? 'Next week' : week === -1 ? 'Last week' : 'Week'}<small>{dayLabel(days[0])} to {dayLabel(days[6])}</small></h3>
        <button onClick={() => setWeek(week - 1)} aria-label="The week before"><ChevronLeft size={16} /></button>
        <button onClick={() => setWeek(0)} disabled={week === 0}>This week</button>
        <button onClick={() => setWeek(week + 1)} aria-label="The week after"><ChevronRight size={16} /></button>
      </div>
      <ol className="dk-cal">
        {days.map((d) => (
          <li key={d} className={d === today ? 'dk-today' : d < today ? 'dk-past' : undefined}>
            <h4>{dayLabel(d)}{d === today && <small>Today</small>}</h4>
            <div>
              {byDay[d].map((i) => (
                <div key={i.id} className={`dk-idea${i.done ? ' dk-made' : d < today ? ' dk-open' : ''}`}>
                  <label htmlFor={`dk-c-${i.id}`}><input id={`dk-c-${i.id}`} type="checkbox" checked={i.done} disabled={busy === i.id} onChange={(e) => change(i, { done: e.target.checked })} /><span>{i.text}</span></label>
                  {where(i)}
                  <button disabled={busy === i.id} onClick={() => change(i, { day: '' })} aria-label={`Take “${i.text}” off the calendar`} title="Off the calendar"><X size={14} /></button>
                </div>
              ))}
              {!byDay[d].length && <p>Nothing planned</p>}
            </div>
          </li>
        ))}
      </ol>
      {!!late.length && (
        <>
          <h3 className="dk-h">Planned earlier, still open</h3>
          <ul className="dk-bank">{late.map(row)}</ul>
        </>
      )}
      <h3 className="dk-h">Idea bank{!!waiting.length && <small>{waiting.length} waiting</small>}</h3>
      {view && !waiting.length && <p className="dk-empty">No idea is waiting. Add one above, or tell Trinity your next idea.</p>}
      {!view && !msg && <p className="dk-empty">Reading your ideas…</p>}
      <ul className="dk-bank">{waiting.map(row)}</ul>
      {!!done.length && (
        <details className="dk-donelist">
          <summary>Done ({done.length})</summary>
          <ul className="dk-bank">{done.map(row)}</ul>
        </details>
      )}
    </div>
  );
}

function Connections({ deck }: { deck: Deck }) {
  const [name, setName] = useState('');
  const [url, setUrl] = useState('');
  const [msg, setMsg] = useState('');
  const add = async (e: FormEvent) => {
    e.preventDefault();
    if (!url.trim()) return setMsg('Type the website address first');
    try {
      await call('connections', { name, url });
      deck.setApps(await call<App[]>('connections'));
      setName('');
      setUrl('');
      setMsg('');
    } catch (err) {
      setMsg((err as Error).message);
    }
  };
  return (
    <div className="dk-pad dk-scroll">
      <p className="dk-lead">Sign in once and she can use it in the background. You sign in yourself, in an ordinary window; she never gets your password.</p>
      <div className="dk-apps">{deck.apps.map((a) => <AppCard key={a.id} a={a} onApps={deck.setApps} />)}</div>
      <form className="dk-add" onSubmit={add}>
        <h3>Add any website</h3>
        <label htmlFor="dk-site">Name<input id="dk-site" value={name} onChange={(e) => setName(e.target.value)} placeholder="Notion" autoComplete="off" /></label>
        <label htmlFor="dk-url">Address<input id="dk-url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="notion.so" autoComplete="off" inputMode="url" /></label>
        <button className="dk-go">Add</button>
        {msg && <p className="dk-err" role="alert">{msg}</p>}
      </form>
    </div>
  );
}

function AppCard({ a, onApps }: { a: App; onApps: (apps: App[]) => void }) {
  const [busy, setBusy] = useState('');
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [form, setForm] = useState(false);
  const [values, setValues] = useState<Record<string, string>>({});
  const [waiting, setWaiting] = useState(false); // the sign-in window is open
  const go = async (what: string, body: object = {}) => {
    setBusy(what);
    setMsg(null);
    try {
      const r = await call<{ note: string; apps: App[] }>(`connections/${a.id}/${what}`, body);
      onApps(r.apps);
      setMsg(r.note ? { ok: true, text: r.note } : null);
      setWaiting(what === 'connect' && a.how === 'own');
      if (what === 'keys') {
        setForm(false);
        setValues({});
      }
    } catch (e) {
      setMsg({ ok: false, text: (e as Error).message });
    } finally {
      setBusy('');
    }
  };
  return (
    <section className={`dk-app ${a.connected ? 'dk-on' : ''}`}>
      <span className="dk-ico"><AppIcon id={a.id} size={24} /></span>
      <div>
        <h3>{a.name}</h3>
        <p>{a.does}</p>
      </div>
      <strong>{a.connected ? 'Connected' : 'Not connected'}</strong>
      {form && a.fields && (
        <form onSubmit={(e) => { e.preventDefault(); void go('keys', { values }); }}>
          {a.fields.map((f) => (
            <label key={f.name} htmlFor={`dk-${f.name}`}>{f.label}
              <input id={`dk-${f.name}`} type={f.secret ? 'password' : 'text'} value={values[f.name] ?? ''} autoComplete="off"
                onChange={(e) => setValues((v) => ({ ...v, [f.name]: e.target.value }))} />
            </label>
          ))}
          <p>{a.hint} {a.help && <a href={a.help} target="_blank" rel="noopener noreferrer">Get it here</a>}</p>
          <button className="dk-go" disabled={!!busy}>{busy ? 'Checking' : 'Save and check'}</button>
        </form>
      )}
      <div className="dk-tools">
        {!a.connected && !waiting && !form && (
          <button className="dk-go" disabled={!!busy} onClick={() => (a.how === 'key' ? setForm(true) : void go('connect'))}><PlugZap size={16} /> {busy ? 'Opening' : 'Connect'}</button>
        )}
        {(waiting || (a.how !== 'key' && (a.connected || a.note))) && (
          <button className={waiting ? 'dk-go' : ''} disabled={!!busy} onClick={() => go('check')}>{busy === 'check' ? 'Checking' : waiting ? 'I’ve signed in, check it' : 'Check'}</button>
        )}
        {(a.connected || a.custom) && <button disabled={!!busy} onClick={() => go('disconnect')}>{a.custom && !a.connected ? 'Remove' : 'Disconnect'}</button>}
      </div>
      {(msg || a.note) && <p className={msg?.ok ? 'dk-ok' : 'dk-err'} role="status">{msg?.text ?? a.note}</p>}
    </section>
  );
}

export const DeckStyle = () => <style>{CSS}</style>;
const CSS = `
.jv{--amber:#ffb45e}
.dk-sky{position:absolute;inset:0;z-index:0;pointer-events:none;overflow:hidden}
.dk-reticle{position:absolute;left:50%;top:39%;width:min(78vh,60vw);aspect-ratio:1;transform:translate(-50%,-50%);fill:none;stroke:var(--acc);stroke-width:1;opacity:.5}
.dk-reticle g{transform-origin:0 0}
.dk-slow{animation:dk-turn 90s linear infinite}.dk-back{animation:dk-turn 60s linear infinite reverse}
.dk-busy .dk-slow{animation-duration:18s}.dk-busy .dk-back{animation-duration:12s}
.dk-amber{stroke:var(--amber)}
.dk-floor{position:absolute;left:-30%;right:-30%;bottom:-6%;height:34%;transform:perspective(420px) rotateX(62deg);transform-origin:50% 100%;opacity:.35;
  background:repeating-linear-gradient(90deg,var(--acc) 0 1px,transparent 1px 72px),repeating-linear-gradient(0deg,var(--acc) 0 1px,transparent 1px 46px);mask-image:linear-gradient(transparent,#000 80%)}
.dk-scan{position:absolute;inset:0 0 auto;height:22%;background:linear-gradient(transparent,color-mix(in srgb,var(--acc) 9%,transparent) 96%,color-mix(in srgb,var(--acc) 45%,transparent));animation:dk-scan 9s linear infinite}
.dk-edge{position:absolute;top:16%;bottom:16%;width:10px;opacity:.6;background:repeating-linear-gradient(0deg,var(--acc) 0 1px,transparent 1px 9px)}
.dk-left{left:4px}.dk-rightedge{right:4px}
@keyframes dk-turn{to{transform:rotate(1turn)}}
@keyframes dk-scan{from{transform:translateY(-100%)}to{transform:translateY(560%)}}
.jv-left{position:absolute;top:8px;left:24px;bottom:8px;width:min(340px,27vw);display:flex;flex-direction:column;gap:12px;z-index:2}
.jv-left>.jv-panel{position:relative;inset:auto;width:100%;max-height:none}
.jv-left>.jv-log{flex:0 1 auto;max-height:38%}
.jv-left>.dk-missions{flex:0 1 auto;min-height:0}
.dk-missions .jv-body>div{overflow-y:auto;scrollbar-width:thin;scrollbar-color:var(--line) transparent}
.dk-orbit{position:absolute;top:0;bottom:120px;left:calc(min(340px,27vw) + 32px);right:calc(min(320px,26vw) + 32px);pointer-events:none;z-index:1}
.dk-orbit>svg{position:absolute;inset:0;fill:none}
.dk-orbit>svg path{stroke:color-mix(in srgb,var(--amber) 60%,var(--acc));stroke-width:1.5;stroke-dasharray:2 7;stroke-linecap:round;opacity:.75}
.dk-orbit>svg .dk-live path{stroke:var(--amber);stroke-dasharray:none;opacity:.6}
.dk-orbit>svg .dk-live .dk-flow{stroke:#fff1da;stroke-width:3;opacity:1;stroke-linecap:round;stroke-dasharray:5 95;animation:dk-flow 2.8s linear infinite}
@keyframes dk-flow{from{stroke-dashoffset:100}to{stroke-dashoffset:0}}
.dk-node{position:absolute;transform:translate(-50%,-28px);display:grid;justify-items:center;gap:5px;width:92px;padding:0;border:0;background:none;color:var(--muted);cursor:pointer;pointer-events:auto;font:inherit}
.dk-node span{display:grid;place-items:center;width:52px;height:52px;border-radius:50%;border:1px dashed color-mix(in srgb,var(--acc) 60%,transparent);background:rgba(10,2,3,.8);transition:border-color .2s,box-shadow .2s,color .2s}
.dk-node b{color:var(--text);font-weight:500;font-size:13px;line-height:1.2;text-shadow:0 0 6px #000,0 0 2px #000}
.dk-node.dk-on{color:var(--text)}.dk-node.dk-on span{border:1.5px solid var(--amber);color:var(--amber);box-shadow:0 0 16px color-mix(in srgb,var(--amber) 45%,transparent),inset 0 0 12px color-mix(in srgb,var(--amber) 20%,transparent)}
.dk-node:hover span{border-color:var(--acc);color:var(--text);box-shadow:0 0 18px color-mix(in srgb,var(--acc) 60%,transparent)}
.dk-kinds{display:grid;grid-template-columns:1fr 1fr;gap:6px}
.dk-kinds button,.dk-tools button,.dk-videos button{display:inline-flex;align-items:center;justify-content:center;gap:7px;min-height:36px;padding:6px 10px;border:1px solid var(--line);border-radius:8px;background:transparent;color:var(--text);font:inherit;font-size:13px;cursor:pointer}
.dk-kinds button[aria-checked=true]{border-color:var(--acc);background:color-mix(in srgb,var(--acc) 22%,transparent)}
.dk-kinds button:hover,.dk-tools button:hover,.dk-videos button:hover{border-color:var(--acc)}
.dk-ask{display:grid;gap:8px}
.dk-ask input,.dk-add input,.dk-app input{width:100%;min-height:40px;padding:8px 11px;border:1px solid var(--line);border-radius:8px;background:rgba(0,0,0,.45);color:var(--text);font:inherit;font-size:14px}
.dk-ask input::placeholder,.dk-add input::placeholder{color:var(--muted);opacity:.8}
.dk-row{display:flex;flex-wrap:wrap;align-items:center;gap:8px 10px;font-size:13px;color:var(--muted)}
.dk-row label{display:flex;align-items:center;gap:6px}.dk-row input{width:54px;min-height:34px;padding:4px 6px;text-align:center}
:is(.jv,.dk-page) .dk-go{display:inline-flex;align-items:center;justify-content:center;gap:7px;min-height:38px;margin-left:auto;padding:7px 16px;border:1px solid var(--acc);border-radius:8px;background:var(--acc);color:#fff;font:600 14px/1 inherit;cursor:pointer}
:is(.jv,.dk-page) .dk-go:disabled{opacity:.55;cursor:default}
.dk-list{list-style:none;margin:12px 0 0;padding:0;display:grid;gap:6px;align-content:start}
.dk-item{position:relative;display:grid;gap:2px;width:100%;padding:8px 11px;border:1px solid transparent;border-left:2px solid var(--line);border-radius:0 8px 8px 0;background:color-mix(in srgb,var(--acc) 6%,transparent);color:var(--text);text-align:left;font:inherit;font-size:14px;cursor:pointer;overflow:hidden}
.dk-item b{font-weight:600;line-height:1.3;overflow-wrap:anywhere}.dk-item span{font-size:13px;color:var(--muted);overflow-wrap:anywhere}
.dk-item:hover,.dk-item.dk-sel{border-color:var(--line);background:color-mix(in srgb,var(--acc) 16%,transparent)}
.dk-done{border-left-color:var(--amber)}.dk-failed span,.dk-err{color:#ff9d8f}
.dk-working,.dk-queued{border-left-color:var(--acc)}
.dk-item i,.dk-step i{position:absolute;left:0;bottom:0;height:2px;width:40%;background:var(--amber);animation:dk-run 1.6s ease-in-out infinite}
@keyframes dk-run{from{transform:translateX(-100%)}to{transform:translateX(260%)}}
.dk-empty,.dk-note,.dk-by,.dk-lead{margin:0;color:var(--muted);font-size:14px}
.dk-err,.dk-ok{margin:0;font-size:14px}.dk-ok{color:var(--amber)}
.dk-link{margin-top:8px;padding:6px 0;border:0;background:none;color:var(--amber);font:inherit;font-size:14px;cursor:pointer;text-decoration:underline;text-underline-offset:3px}
.dk-sheet{position:absolute;top:8px;bottom:8px;left:calc(min(340px,27vw) + 40px);right:24px;z-index:3;display:flex;flex-direction:column;border:1px solid color-mix(in srgb,var(--acc) 55%,transparent);border-radius:14px;background:rgba(12,3,5,.94);box-shadow:0 0 60px color-mix(in srgb,var(--acc) 22%,transparent);animation:dk-in .28s cubic-bezier(.2,.8,.2,1)}
@keyframes dk-in{from{opacity:0;transform:translateY(12px)}}
.dk-sheet>header{display:flex;align-items:center;justify-content:space-between;padding:10px 12px 0 18px;border-bottom:1px solid var(--line)}
.dk-sheet [role=tab]{min-height:44px;margin-right:18px;padding:6px 2px;border:0;border-bottom:2px solid transparent;background:none;color:var(--muted);font:600 16px/1 inherit;cursor:pointer}
.dk-sheet [role=tab][aria-selected=true]{color:var(--text);border-color:var(--amber)}
.dk-x{display:grid;place-items:center;width:44px;height:44px;border:0;background:none;color:var(--text);cursor:pointer}
.dk-split{display:grid;grid-template-columns:minmax(180px,250px) minmax(0,1fr);flex:1;min-height:0}
.dk-split>.dk-list{margin:0;padding:14px;overflow-y:auto;border-right:1px solid var(--line);scrollbar-width:thin;scrollbar-color:var(--line) transparent}
.dk-doc,.dk-scroll{overflow-y:auto;scrollbar-width:thin;scrollbar-color:var(--line) transparent}
.dk-doc{padding:20px 24px 32px}.dk-pad{padding:18px 22px 28px}
:is(.jv,.dk-page) .dk-doc h2{margin:0 0 12px;font:600 24px/1.2 "Segoe UI Variable Display","Segoe UI",system-ui,sans-serif;letter-spacing:0;text-transform:none;color:var(--text);text-wrap:balance;overflow-wrap:anywhere}
.dk-sheet h3{margin:24px 0 8px;font:600 16px/1.3 inherit;color:var(--amber)}
.dk-tools{display:flex;flex-wrap:wrap;gap:8px}.dk-doc>.dk-tools{margin-bottom:14px}
.dk-step{position:relative;margin:0;padding:12px 14px;border:1px solid var(--line);border-radius:8px;overflow:hidden}
.dk-script,.dk-text{max-width:72ch}.dk-script{margin-top:12px;white-space:pre-wrap;overflow-wrap:anywhere;font-size:16px;line-height:1.65}
.dk-text p{margin:0 0 10px;line-height:1.6}.dk-text .dk-li{position:relative;padding-left:18px}.dk-text .dk-li::before{content:"";position:absolute;left:3px;top:.62em;width:6px;height:6px;border-radius:50%;background:var(--acc)}
.dk-ideas{list-style:none;margin:0;padding:0;display:grid;gap:10px}.dk-ideas li{display:grid;gap:2px}.dk-ideas span{color:var(--muted);font-size:14px}
.dk-videos{list-style:none;margin:0;padding:0}
.dk-videos li{display:grid;grid-template-columns:30px 128px minmax(0,1fr) auto;gap:14px;align-items:center;padding:12px 0;border-top:1px solid var(--line)}
.dk-videos em{font:600 20px/1 inherit;color:var(--amber);text-align:right;font-variant-numeric:tabular-nums}
.dk-videos img{width:128px;height:72px;object-fit:cover;border-radius:6px;background:#1d0a0c}
.dk-videos div{display:grid;gap:4px;min-width:0}.dk-videos a svg{display:inline;vertical-align:-1px;color:var(--muted)}.dk-videos span{font-size:13px;color:var(--muted)}
.dk-videos i{height:4px;min-width:3px;border-radius:2px;background:linear-gradient(90deg,var(--acc),var(--amber))}
.dk-sheet a{color:var(--text);text-decoration-color:var(--line);text-underline-offset:3px;overflow-wrap:anywhere}.dk-sheet a:hover{text-decoration-color:var(--amber)}
.dk-src{margin:0;padding-left:24px;font-size:14px;display:grid;gap:5px}
.dk-lead{max-width:68ch;margin-bottom:16px}
.dk-apps{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:12px}
.dk-app{display:grid;grid-template-columns:48px minmax(0,1fr);gap:10px 14px;align-content:start;padding:16px;border:1px solid var(--line);border-radius:12px;background:color-mix(in srgb,var(--acc) 6%,transparent)}
.dk-app.dk-on{border-color:color-mix(in srgb,var(--amber) 60%,transparent);background:color-mix(in srgb,var(--amber) 7%,transparent)}
.dk-ico{display:grid;place-items:center;width:48px;height:48px;border:1px solid var(--line);border-radius:50%;color:var(--muted)}
.dk-on .dk-ico{color:var(--amber);border-color:var(--amber)}
:is(.jv,.dk-page) .dk-app h3{margin:0;color:var(--text)}.dk-app p{margin:2px 0 0;font-size:14px;color:var(--muted)}.dk-app p.dk-err{color:#ff9d8f}.dk-app p.dk-ok{color:var(--amber)}
.dk-app>:not(.dk-ico):not(div:nth-of-type(1)){grid-column:1/-1}
.dk-app>strong{font-size:13px;font-weight:600;color:var(--muted)}.dk-on>strong{color:var(--amber)}
:is(.jv,.dk-page) .dk-app .dk-go{margin-left:0}
.dk-app form{display:grid;gap:9px}.dk-app label,.dk-add label{display:grid;gap:4px;font-size:13px;color:var(--muted)}
.dk-add{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.6fr) auto;gap:10px;align-items:end;margin-top:22px;max-width:640px}.dk-add h3,.dk-add p{grid-column:1/-1;margin:0}
.dk-row{display:flex;flex-wrap:wrap;gap:10px;margin-bottom:16px}.dk-row button:not(.dk-go),.dk-chan>button{display:inline-flex;align-items:center;gap:7px;min-height:38px;padding:7px 14px;border:1px solid var(--line);border-radius:8px;background:transparent;color:var(--text);font:inherit;font-size:14px;cursor:pointer}.dk-row button:disabled,.dk-chan>button:disabled{opacity:.55;cursor:default}
:is(.jv,.dk-page) .dk-row .dk-go{margin-left:0}
.dk-chan{display:grid;gap:10px;align-content:start;padding:16px;border:1px solid var(--line);border-radius:12px;background:color-mix(in srgb,var(--acc) 6%,transparent)}
:is(.jv,.dk-page) .dk-chan h3{margin:0;font-size:17px;color:var(--text)}.dk-chan p{margin:0;font-size:14px;color:var(--muted)}.dk-chan p.dk-err{color:#ff9d8f}
.dk-chan dl{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:0}.dk-chan dt{font-size:12px;color:var(--muted)}.dk-chan dd{margin:0;font-size:19px;font-weight:600;color:var(--text);font-variant-numeric:tabular-nums}
.dk-chan ul{display:grid;gap:7px;margin:0;padding:0;list-style:none;font-size:14px}.dk-chan li{display:grid;gap:1px}.dk-chan li span{font-size:12.5px;color:var(--muted)}
.dk-chan>button{justify-self:start;min-height:34px;color:var(--muted)}
.dk-brief{display:grid;gap:10px;max-width:760px}.dk-brief>div{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px 14px;align-items:center;padding:13px 15px;border:1px solid var(--line);border-radius:12px}
.dk-brief label{display:flex;align-items:center;gap:9px;font-size:15px;font-weight:600;color:var(--text)}.dk-brief label+label{font-weight:400;font-size:13.5px;color:var(--muted)}
.dk-brief small{grid-column:1/-1;font-size:13.5px;line-height:1.45;color:var(--muted)}.dk-brief input[type=checkbox]{width:18px;height:18px;accent-color:var(--acc)}
.dk-brief input[type=time]{min-height:36px;padding:5px 9px;border:1px solid var(--line);border-radius:8px;background:rgba(0,0,0,.45);color:var(--text);font:inherit;font-size:14px;color-scheme:dark}.light .dk-brief input[type=time]{background:#fff;color-scheme:light}
.dk-brief input:disabled{opacity:.55}.dk-brief-go{margin-top:12px}
.dk-said{max-width:760px;margin:12px 0 0;padding:12px 15px;border-left:3px solid var(--acc);background:color-mix(in srgb,var(--acc) 6%,transparent);border-radius:0 10px 10px 0;font-size:14px;line-height:1.5;color:var(--text)}.dk-said b{display:block;margin-bottom:3px;font-size:12.5px;font-weight:600;color:var(--muted)}
.dk-told{display:grid;gap:6px;max-width:760px;margin:12px 0 0;padding:0;list-style:none}.dk-told li{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:9px;align-items:start;font-size:14px;color:var(--text)}.dk-told svg{margin-top:3px;color:var(--acc)}.dk-told time{font-size:12.5px;color:var(--muted);white-space:nowrap}
.dk-plan{container-type:inline-size}.dk-add.dk-idea-add{display:flex;flex-wrap:wrap;align-items:flex-end;gap:10px 12px;max-width:760px;margin-top:0}.dk-idea-add label{flex:1 1 180px;min-width:0}.dk-idea-add label:first-of-type{flex:1 1 100%}:is(.jv,.dk-page) .dk-idea-add .dk-go{margin-left:0;min-height:40px}
:is(.jv,.dk-page) .dk-h small{margin-left:10px;font-size:13px;font-weight:400;color:var(--muted)}
:is(.jv,.dk-page) .dk-cal-head .dk-h small{display:block;margin:3px 0 0}.dk-link+.dk-link{margin-left:18px}
.dk-cal-head{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:26px 0 10px}:is(.jv,.dk-page) .dk-cal-head .dk-h{margin:0 auto 0 0}
.dk-cal-head button{display:inline-flex;align-items:center;justify-content:center;min-width:36px;min-height:36px;padding:6px 10px;border:1px solid var(--line);border-radius:8px;background:transparent;color:var(--text);font:inherit;font-size:13.5px;cursor:pointer}.dk-cal-head button:disabled{opacity:.5;cursor:default}
.dk-cal{display:grid;gap:6px;margin:0;padding:0;list-style:none;max-width:980px}.dk-cal>li{display:grid;grid-template-columns:104px minmax(0,1fr);gap:4px 12px;align-items:start;padding:10px 12px;border:1px solid var(--line);border-radius:10px}
.dk-cal>li.dk-today{border-color:var(--acc);background:color-mix(in srgb,var(--acc) 7%,transparent)}.dk-cal>li.dk-past>h4{opacity:.6}
:is(.jv,.dk-page) .dk-cal h4{margin:0;padding-top:3px;font-size:14px;font-weight:600;color:var(--text)}.dk-cal h4 small{display:block;margin-top:2px;font-size:12px;font-weight:600;color:var(--acc)}
.dk-cal>li>div{display:grid;gap:6px;min-width:0}.dk-cal>li>div>p{margin:0;padding-top:3px;font-size:13.5px;color:var(--muted)}
.dk-idea{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 8px;align-items:start;padding:7px 8px 7px 10px;border-radius:8px;background:color-mix(in srgb,var(--text) 6%,transparent);font-size:14px}
.dk-idea label{display:flex;align-items:flex-start;gap:8px;min-width:0;color:var(--text);cursor:pointer}.dk-idea label span{overflow-wrap:anywhere}.dk-idea input{flex:none;width:17px;height:17px;margin:2px 0 0;accent-color:var(--acc)}
.dk-idea small{grid-column:1;margin-left:25px;font-size:12.5px;color:var(--muted)}.dk-idea button{grid-column:2;grid-row:1;display:inline-flex;padding:3px;border:0;border-radius:6px;background:none;color:var(--muted);cursor:pointer}.dk-idea button:hover{color:var(--text)}
.dk-idea.dk-made label span{text-decoration:line-through;color:var(--muted)}.dk-idea.dk-open{box-shadow:inset 3px 0 0 var(--amber)}
.dk-bank{display:grid;gap:8px;margin:0;padding:0;list-style:none;max-width:980px}.dk-bank li{display:grid;grid-template-columns:minmax(0,1fr) auto auto auto;gap:8px 10px;align-items:center;padding:10px 12px;border:1px solid var(--line);border-radius:10px;font-size:14px;color:var(--text)}
.dk-bank li>span{min-width:0;overflow-wrap:anywhere}.dk-bank small{margin-left:8px;font-size:12.5px;color:var(--muted)}.dk-bank small.dk-late-day{color:var(--amber)}
.dk-bank label{display:flex;align-items:center;gap:7px;font-size:13px;color:var(--muted);white-space:nowrap}
.dk-bank input[type=date]{min-height:36px;padding:5px 8px;border:1px solid var(--line);border-radius:8px;background:rgba(0,0,0,.45);color:var(--text);font:inherit;font-size:13.5px;color-scheme:dark}.light .dk-bank input[type=date]{background:#fff;color-scheme:light}
.dk-bank button{display:inline-flex;align-items:center;gap:6px;min-height:36px;padding:6px 10px;border:1px solid var(--line);border-radius:8px;background:transparent;color:var(--text);font:inherit;font-size:13.5px;cursor:pointer;white-space:nowrap}.dk-bank button:disabled,.dk-idea button:disabled{opacity:.5}
.dk-donelist{margin-top:18px;max-width:980px}.dk-donelist summary{padding:6px 0;font-size:14px;color:var(--muted);cursor:pointer}.dk-donelist li>span{text-decoration:line-through;color:var(--muted)}
@container (max-width:560px){.dk-bank li{grid-template-columns:minmax(0,1fr) auto auto}.dk-bank li>span{grid-column:1/-1}.dk-idea-add .dk-go{flex:1 1 100%}}
@container (min-width:1000px){.dk-cal{grid-template-columns:repeat(7,minmax(0,1fr));max-width:none}.dk-cal>li{grid-template-columns:1fr;align-content:start;min-height:130px;padding:10px 8px}.dk-cal .dk-idea{padding:7px 8px;font-size:13.5px}.dk-cal .dk-idea label{grid-column:1/-1}.dk-cal .dk-idea small{margin-left:0}.dk-cal .dk-idea button{grid-row:2}}
.dk-add1{grid-template-columns:auto minmax(0,1fr) auto;max-width:560px}.dk-add1 p{font-size:13.5px;color:var(--muted)}.dk-chan h3 small{margin-left:8px;padding:2px 8px;border:1px solid var(--line);border-radius:999px;font-size:11.5px;font-weight:500;color:var(--muted);vertical-align:middle}.dk-nothumb{display:grid;place-items:center;width:128px;height:72px;border:1px solid var(--line);border-radius:8px;font-size:12.5px;color:var(--muted)}.dk-goal{grid-template-columns:repeat(auto-fit,minmax(132px,1fr));max-width:none}
.dk-add select,.dk-add input[type=date]{width:100%;min-height:40px;padding:8px 11px;border:1px solid var(--line);border-radius:8px;background:rgba(0,0,0,.45);color:var(--text);font:inherit;font-size:14px;color-scheme:dark}.light .dk-add select,.light .dk-add input[type=date]{background:#fff;color-scheme:light}
:is(.jv,.dk-page) .dk-h{margin:26px 0 10px;color:var(--text)}
.dk-goals{display:grid;gap:10px;margin:0 0 4px;padding:0;list-style:none;max-width:760px}.dk-goals li{position:relative;display:grid;gap:7px;padding:13px 46px 13px 15px;border:1px solid var(--line);border-radius:12px}
.dk-goals li>div:first-child{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 12px;font-size:14px}.dk-goals strong{color:var(--text)}.dk-goals span{color:var(--muted)}.dk-goals b{margin-left:auto;color:var(--amber);font-variant-numeric:tabular-nums}
.dk-goals p{margin:0;font-size:14px;color:var(--muted)}.dk-goals li>button{position:absolute;top:8px;right:8px;display:grid;place-items:center;width:32px;height:32px;border:0;border-radius:8px;background:transparent;color:var(--muted);cursor:pointer}.dk-goals li>button:hover{color:var(--text)}
.dk-meter{height:8px;border-radius:99px;background:color-mix(in srgb,var(--line) 70%,transparent);overflow:hidden}.dk-meter i{display:block;height:100%;min-width:3px;border-radius:99px;background:var(--amber)}.dk-meter.dk-late i{background:var(--acc)}
@media(max-width:900px){.dk-goal{grid-template-columns:1fr 1fr}.dk-chan dl{grid-template-columns:repeat(2,minmax(0,1fr))}}
.jv-look-humanoid .jv-panel{background:linear-gradient(160deg,color-mix(in srgb,var(--acc) 9%,transparent),transparent 45%),rgba(10,2,3,.62)}
.dk-has-sheet .jv-right,.dk-has-sheet .dk-orbit,.dk-has-sheet .jv-core-wrap{visibility:hidden}
@media(max-width:900px){.dk-orbit{display:none}.dk-sheet{left:12px;right:12px}.dk-split{grid-template-columns:1fr}.dk-split>.dk-list{display:none}.dk-videos li{grid-template-columns:26px 96px minmax(0,1fr)}.dk-videos img{width:96px;height:54px}.dk-videos button{grid-column:3;justify-self:start}.dk-add{grid-template-columns:1fr}}
@media(prefers-reduced-motion:reduce){.dk-sky *,.dk-orbit *,.dk-sheet,.dk-item i,.dk-step i{animation:none!important}}
.dk-page .dk-sheet{position:relative;inset:auto;flex:1;min-width:0;min-height:0;animation:none;box-shadow:none}
.dk-split{position:relative}.dk-doc{padding-bottom:150px}
.dk-teller{position:absolute;right:18px;bottom:16px;z-index:2;display:flex;align-items:flex-end;gap:10px;max-width:min(560px,calc(100% - 36px));animation:dk-in .5s cubic-bezier(.2,.8,.2,1);pointer-events:none}.dk-teller>*{pointer-events:auto}
.dk-teller p{flex:1;margin:0 0 14px;padding:11px 15px;border:1px solid var(--acc);border-radius:14px 14px 2px 14px;background:rgba(12,3,5,.95);color:var(--text);font-size:15px;line-height:1.45;box-shadow:0 0 30px color-mix(in srgb,var(--acc) 25%,transparent)}.light .dk-teller p{background:#fff}
.dk-teller p i{display:inline-block;width:8px;height:1em;margin-left:2px;vertical-align:-2px;background:var(--amber)}
.dk-teller>div{position:absolute;right:0;top:-34px;display:flex;gap:2px}.dk-teller>div button{display:grid;place-items:center;width:32px;height:32px;border-radius:8px;border:0;background:rgba(12,3,5,.85);color:var(--muted);cursor:pointer}.dk-teller>div button:hover{color:var(--text)}
.dk-face{flex:none;width:112px;height:112px;padding:0;border:2px solid var(--amber);border-radius:50%;overflow:hidden;background:#1b0409;box-shadow:0 0 26px color-mix(in srgb,var(--amber) 45%,transparent);cursor:pointer}.dk-face img{display:block;width:100%;height:100%;object-fit:cover}
.dk-small{position:absolute;right:18px;bottom:16px;width:52px;height:52px;opacity:.75}
@media(max-width:620px){.dk-face:not(.dk-small){width:76px;height:76px}}
`;
