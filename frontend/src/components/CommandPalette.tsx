import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { toast } from 'sonner';
import { Check, Download, ExternalLink, Loader2, Search, Trash2, X } from 'lucide-react';
import { useAppStore } from '../lib/store';
import { authHeaders, deleteModel, fetchModels, getBase, preloadModel, pullModel } from '../lib/api';
import { TRINITY, fits, modelName } from '../lib/models';
import { loadBrain, type BrainState } from './BrainSetup';

/** Who answers in the chat: Trinity, another model, or one that runs on this PC. */

const DOWNLOADS = [
  { id: 'qwen3.5:0.8b', gb: 1, what: 'Tiny and quick, for simple questions' },
  { id: 'qwen3.5:2b', gb: 2.7, what: 'Small all-rounder' },
  { id: 'gemma3:latest', gb: 3.3, what: 'Gemma 3 4B, good at languages' },
  { id: 'qwen3.5:4b', gb: 3.4, what: 'The best size for a PC without a graphics card' },
  { id: 'mistral:latest', gb: 4.1, what: 'Mistral 7B' },
  { id: 'deepseek-r1:7b', gb: 4.7, what: 'DeepSeek R1 7B, thinks step by step' },
  { id: 'llama3.3:latest', gb: 4.9, what: 'Llama 3.3 8B' },
  { id: 'qwen3.5:9b', gb: 6.6, what: 'Larger and better, slower' },
  { id: 'phi4:latest', gb: 9.1, what: 'Phi-4 14B' },
  { id: 'qwen3.5:27b', gb: 17, what: 'Needs a strong graphics card' },
];
const FIT = { good: 'Runs on this PC', slow: 'Will be slow on this PC', no: 'Too big for this PC' };
type LocalAi = { running: boolean; installed: boolean; ram_gb: number };
type Tab = 'who' | 'pc' | 'keys';

/** Does it answer at all? Many models a service lists don't, on a free key. */
async function answers(model: string): Promise<boolean> {
  try {
    const r = await fetch(`${getBase()}/v1/chat/completions`, {
      method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }), signal: AbortSignal.timeout(20000),
      body: JSON.stringify({ model, messages: [{ role: 'user', content: 'Say hello.' }], max_tokens: 200 }),
    });
    return r.ok;
  } catch {
    return false;
  }
}

export function CommandPalette() {
  const [tab, setTab] = useState<Tab>('who');
  const [query, setQuery] = useState('');
  const [busy, setBusy] = useState('');
  const box = useRef<HTMLDivElement>(null);
  const models = useAppStore((s) => s.models);
  const setModels = useAppStore((s) => s.setModels);
  const selected = useAppStore((s) => s.selectedModel);
  const setSelected = useAppStore((s) => s.setSelectedModel);
  const setOpen = useAppStore((s) => s.setCommandPaletteOpen);
  const [brain, setBrain] = useState<BrainState | null>(null);
  const [local, setLocal] = useState<LocalAi | null>(null);

  useEffect(() => {
    box.current?.focus();
    void loadBrain().then(setBrain);
    fetch(`${getBase()}/v1/trinity/local-ai`, { headers: authHeaders() }).then((r) => (r.ok ? r.json() : null)).then(setLocal).catch(() => undefined);
  }, []);

  const shown = useMemo(() => models.filter((m) => m.id !== TRINITY && m.id.toLowerCase().includes(query.toLowerCase())), [models, query]);
  const refresh = async () => setModels(await fetchModels().catch(() => models));

  const choose = async (id: string, owner?: string) => {
    if (id === TRINITY || id === selected) {
      setSelected(id);
      return setOpen(false);
    }
    setBusy(id);
    const ok = owner === 'ollama' ? await preloadModel(id, owner).then(() => true, () => false) : await answers(id);
    setBusy('');
    if (!ok) return void toast.error(`${modelName(id)} isn’t answering now, so ${modelName(selected || TRINITY)} stays.`);
    setSelected(id);
    setOpen(false);
  };
  const download = async (id: string) => {
    setBusy(id);
    try {
      await pullModel(id);
      await refresh();
      toast.success(`${id} is ready`);
    } catch (e) {
      toast.error((e as Error).message || 'The download failed');
    } finally {
      setBusy('');
    }
  };
  const remove = async (id: string) => {
    setBusy(id);
    await deleteModel(id).catch((e) => toast.error((e as Error).message));
    if (selected === id) setSelected(TRINITY);
    await refresh();
    setBusy('');
  };

  return (
    <div className="sh-scrim" onClick={() => setOpen(false)}>
      <div ref={box} tabIndex={-1} className="sh-pick" role="dialog" aria-modal aria-label="Who answers in the chat"
        onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.key === 'Escape' && setOpen(false)}>
        <header>
          <h2>Who answers in the chat?</h2>
          <button className="sh-icon" onClick={() => setOpen(false)} aria-label="Close"><X size={18} /></button>
        </header>
        <div role="tablist" className="sh-tabs">
          {([['who', 'Choose'], ['pc', 'Run on this PC'], ['keys', 'AI keys']] as [Tab, string][]).map(([id, label]) => (
            <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>{label}</button>
          ))}
        </div>

        {tab === 'who' && (
          <div className="sh-scroll">
            <button className="sh-her" aria-pressed={selected === TRINITY} onClick={() => choose(TRINITY)}>
              <i aria-hidden />
              <span><b>Trinity</b>Uses your PC, your apps, WhatsApp, files and the web{brain?.model ? `. Thinks with ${brain.model.split('/').pop()}` : ''}.</span>
              <em>{selected === TRINITY ? 'In use' : 'Best choice'}</em>
            </button>
            <h3>Only chat, without her tools</h3>
            <label className="sh-find"><Search size={15} aria-hidden /><span className="sr-only">Search models</span>
              <input id="find-model" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search models" autoComplete="off" /></label>
            <p>Each one is tried when you pick it. Free services often list models that don’t answer.</p>
            <ul>
              {shown.map((m) => (
                <li key={m.id}>
                  <button className="sh-model" aria-pressed={selected === m.id} disabled={!!busy} onClick={() => choose(m.id, m.owned_by)}>
                    <b>{modelName(m.id)}</b><span>{m.owned_by === 'ollama' ? 'on this PC' : m.id.includes('/') ? m.id.split('/')[0] : m.owned_by}</span>
                    {busy === m.id ? <em><Loader2 size={15} className="animate-spin" /> Trying</em> : selected === m.id && <em><Check size={15} /> In use</em>}
                  </button>
                  {m.owned_by === 'ollama' && <button className="sh-icon" disabled={!!busy} onClick={() => remove(m.id)} aria-label={`Delete ${m.id}`}><Trash2 size={16} /></button>}
                </li>
              ))}
              {!shown.length && <li><p>{query ? 'No model with that name.' : 'No other models yet.'}</p></li>}
            </ul>
          </div>
        )}

        {tab === 'pc' && (
          <div className="sh-scroll">
            <p className="sh-lead">A model on this PC is private and works without internet, but it is slower and less clever than Trinity’s online AI.{local ? ` This PC has ${local.ram_gb} GB of memory.` : ''}</p>
            {local && !local.running && (
              <div className="sh-note">
                <b>{local.installed ? 'Ollama is installed but not running' : 'First install Ollama'}</b>
                <span>{local.installed ? 'Open Ollama from the Start menu, then come back here.' : 'It is the free program that runs these models. Install it, open it, then come back here.'}</span>
                {!local.installed && <a href="https://ollama.com/download" target="_blank" rel="noopener noreferrer">Get Ollama <ExternalLink size={14} aria-hidden /></a>}
              </div>
            )}
            <ul>
              {DOWNLOADS.map((d) => {
                const fit = fits(d.gb, local?.ram_gb ?? 0);
                const have = models.some((m) => m.id === d.id);
                return (
                  <li key={d.id} className="sh-get" data-fit={fit}>
                    <div><b>{d.id.replace(':latest', '')}</b><span>{d.what}. {d.gb} GB</span><small>{FIT[fit]}</small></div>
                    <button className="sh-btn" disabled={!!busy || have || fit === 'no' || !local?.running} onClick={() => download(d.id)}>
                      {busy === d.id ? <><Loader2 size={15} className="animate-spin" /> Downloading</> : have ? <><Check size={15} /> Here</> : <><Download size={15} /> Download</>}
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        )}

        {tab === 'keys' && <Keys brain={brain} onBrain={setBrain} />}
      </div>
    </div>
  );
}

const STATE: Record<string, string> = {
  ready: 'Ready',
  'limit reached': 'Limit reached, resting',
  'no credit': 'No credit left',
  refused: 'Key refused',
  'not on this key': 'Model not on this key',
  'not answering': 'Slow just now, resting',
};

/** Every AI key she may use. Keys go only to her own server on this PC, never back. */
function Keys({ brain, onBrain }: { brain: BrainState | null; onBrain: (b: BrainState) => void }) {
  const [provider, setProvider] = useState('gemini');
  const [key, setKey] = useState('');
  const [name, setName] = useState('');
  const [base, setBase] = useState('');
  const [model, setModel] = useState('');
  const [strong, setStrong] = useState('');
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => {
    const id = setInterval(() => void loadBrain().then((b) => b && onBrain(b)), 5000);
    return () => clearInterval(id);
  }, [onBrain]);
  const send = async (path: string, body: object, done: string) => {
    setBusy(true);
    setMsg(null);
    try {
      const r = await fetch(`${getBase()}/v1/trinity/${path}`, {
        method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify(body),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'That did not work');
      onBrain(d);
      setMsg({ ok: true, text: d.note || done });
      return true;
    } catch (e) {
      setMsg({ ok: false, text: (e as Error).message });
      return false;
    } finally {
      setBusy(false);
    }
  };
  if (!brain) return <div className="sh-scroll"><p className="sh-lead">Keys can only be changed on the PC she runs on.</p></div>;
  const custom = provider === 'custom';
  const label = (id: string) => (id === 'custom' ? 'Other service' : brain.providers.find((p) => p.id === id)?.label.replace(/ \(.*/, '') ?? id);
  const pick = brain.providers.find((p) => p.id === provider);
  const add = async (e: FormEvent) => {
    e.preventDefault();
    if (!key.trim()) return setMsg({ ok: false, text: 'Paste the key first' });
    if (await send('keys', { provider, key: key.trim(), name, base, model, strong }, 'Saved. She uses it when it is needed.')) {
      setKey('');
      setName('');
      setBase('');
      setModel('');
      setStrong('');
    }
  };
  return (
    <div className="sh-scroll">
      <p className="sh-lead">
        Add as many keys as you like. When one reaches its limit or runs out of credit, she moves to the next by herself.
        For work that needs thinking she tries each key’s stronger model first.
      </p>
      {msg && <p role="status" className={msg.ok ? 'sh-msg' : 'sh-bad'}>{msg.text}</p>}
      <ul>
        {brain.keys.map((k) => (
          <li key={k.id} className="sh-key" data-state={k.state === 'ready' ? 'ok' : 'rest'}>
            <div>
              <b>{k.name || label(k.provider)}{k.ends && <small> key ending {k.ends}</small>}</b>
              <span>{k.model.split('/').pop()}{k.strong && `, and ${k.strong.split('/').pop()} for hard work`}</span>
              <em>{STATE[k.state] ?? k.state}{k.main ? ' · asked first' : ''}{brain.via === k.provider && k.state === 'ready' ? ' · answered last' : ''}</em>
            </div>
            {!k.main && k.known && <button className="sh-text" disabled={busy} onClick={() => send('brain', { provider: k.provider, key: '' }, 'She now asks this one first.')}>Ask first</button>}
            <button className="sh-icon" disabled={busy} onClick={() => send(`keys/${k.id}/remove`, {}, 'Removed.')} aria-label={`Remove the ${label(k.provider)} key`} title="Remove this key"><Trash2 size={16} /></button>
          </li>
        ))}
        {!brain.keys.length && <li><p>No key yet. Add one below: Google Gemini and NVIDIA are free to start.</p></li>}
      </ul>

      <form className="sh-addkey" onSubmit={add}>
        <h3>Add a key</h3>
        <label htmlFor="key-service">Service
          <select id="key-service" value={provider} onChange={(e) => { setProvider(e.target.value); setMsg(null); }}>
            {brain.providers.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
            <option value="custom">Another service (Groq, Mistral, Together, LM Studio…)</option>
          </select>
        </label>
        {custom && (
          <>
            <label htmlFor="key-name">Name<input id="key-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Groq" autoComplete="off" /></label>
            <label htmlFor="key-base">Address<input id="key-base" value={base} onChange={(e) => setBase(e.target.value)} placeholder="https://api.groq.com/openai/v1" autoComplete="off" inputMode="url" /></label>
            <label htmlFor="key-model">Model<input id="key-model" value={model} onChange={(e) => setModel(e.target.value)} placeholder="The model’s name, as the service writes it" autoComplete="off" /></label>
          </>
        )}
        <label htmlFor="key-new">Key<input id="key-new" type="password" value={key} onChange={(e) => setKey(e.target.value)} placeholder="Paste the key" autoComplete="off" /></label>
        {more && (
          <>
            {!custom && <label htmlFor="key-model2">Usual model (optional)<input id="key-model2" value={model} onChange={(e) => setModel(e.target.value)} placeholder="Leave empty for the best free one" autoComplete="off" /></label>}
            <label htmlFor="key-strong">Model for hard work (optional)<input id="key-strong" value={strong} onChange={(e) => setStrong(e.target.value)} placeholder="A stronger model on the same key" autoComplete="off" /></label>
          </>
        )}
        <div>
          <button className="sh-btn" disabled={busy}>{busy ? 'Trying the key' : 'Add key'}</button>
          {!more && <button type="button" className="sh-text" onClick={() => setMore(true)}>Choose models</button>}
          {pick?.url && !custom && <a href={pick.url} target="_blank" rel="noopener noreferrer">Get a {label(provider)} key <ExternalLink size={14} aria-hidden /></a>}
        </div>
        <p>The key is tried once, saved only on this PC, and never shown again.</p>
      </form>
    </div>
  );
}
