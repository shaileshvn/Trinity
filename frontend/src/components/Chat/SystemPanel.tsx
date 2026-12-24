import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router';
import { authHeaders, getBase } from '../../lib/api';
import { ago } from '../../lib/deck';
import { useDeck } from '../ControlDeck';

type Stats = {
  cpu: number; ram_used: number; ram_total: number; model: string; reply_ms: number; uptime_s: number;
  actions: { ts: number; tool: string; result: string }[];
};

/** Beside the chat: how she is, what she is working on, what she did last. */
export function SystemPanel() {
  const navigate = useNavigate();
  const deck = useDeck();
  const [stats, setStats] = useState<Stats | null>(null);
  useEffect(() => {
    const load = () =>
      fetch(`${getBase()}/v1/trinity/stats`, { headers: authHeaders() })
        .then((r) => (r.ok ? r.json() : null)).then(setStats).catch(() => setStats(null));
    load();
    const id = setInterval(load, 4000);
    return () => clearInterval(id);
  }, []);
  const ram = stats ? (100 * stats.ram_used) / stats.ram_total : 0;
  const connected = deck.apps.filter((a) => a.connected);

  return (
    <aside className="sh-panel" aria-label="Trinity now">
      <header><h2>Trinity now</h2></header>

      <section>
        {stats ? (
          <>
            <Bar label="Processor" pct={stats.cpu} value={`${Math.round(stats.cpu)}%`} />
            <Bar label="Memory" pct={ram} value={`${stats.ram_used} of ${stats.ram_total} GB`} />
            {ram > 85 && <p>This PC is nearly out of memory. Closing browser tabs makes her quicker.</p>}
            <dl>
              <dt>Her AI</dt><dd>{stats.model ? stats.model.split('/').pop() : 'Starts with your first message'}</dd>
              {stats.reply_ms > 0 && <><dt>First word after</dt><dd>{(stats.reply_ms / 1000).toFixed(1)} s</dd></>}
            </dl>
          </>
        ) : <p>I can’t reach her just now.</p>}
      </section>

      <section>
        <h3>Reports</h3>
        {deck.reports.slice(0, 4).map((r) => {
          const going = r.status === 'working' || r.status === 'queued';
          return (
            <button key={r.id} className="sh-row" data-state={going ? 'going' : r.status} onClick={() => navigate('/dashboard', { state: { report: r.id } })}>
              <b>{r.title}</b><span>{going ? r.step : r.status === 'done' ? ago(r.finished ?? r.created) : r.error || 'Stopped'}</span>
            </button>
          );
        })}
        {!deck.reports.length && <p>None yet. Ask for trending videos, a script or research.</p>}
      </section>

      <section>
        <h3>Connected apps</h3>
        <p>{connected.length ? connected.map((a) => a.name).join(', ') : 'None yet'}</p>
        <button className="sh-text" onClick={() => navigate('/dashboard', { state: { apps: true } })}>Connect an app</button>
      </section>

      <section>
        <h3>What she did last</h3>
        <ol>
          {(stats?.actions ?? []).slice(0, 5).map((a) => (
            <li key={a.ts}><b>{a.tool.replace(/[_:]/g, ' ')}</b><time>{ago(a.ts)}</time><span>{a.result.replace(/^UNTRUSTED DATA from ([^:(]+)[\s\S]*/, 'Looked at $1')}</span></li>
          ))}
        </ol>
        {!stats?.actions?.length && <p>Nothing since she started.</p>}
      </section>
    </aside>
  );
}

const Bar = ({ label, pct, value }: { label: string; pct: number; value: string }) => (
  <div className="sh-meter" data-high={pct > 85}>
    <span>{label}</span><b>{value}</b><i><i style={{ width: `${Math.min(100, Math.max(2, pct))}%` }} /></i>
  </div>
);
