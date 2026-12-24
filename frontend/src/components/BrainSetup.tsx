import { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { authHeaders } from '../lib/api';

/** Where the owner gives Trinity her brain: pick an AI, paste its key. Keys go only to
 *  Trinity's own server on this PC, which checks and saves them; it never sends one back. */

type Provider = { id: string; label: string; url: string; has_key: boolean; sees: boolean };
export type SavedKey = { id: string; provider: string; name: string; ends: string; model: string; strong: string; main: boolean; state: string; known: boolean };
type Audio = { id: string; label: string; url: string; voices: string; hears: boolean; speaks: boolean; has_key: boolean };
export type BrainState = {
  provider: string;
  ready: boolean;
  model: string;
  providers: Provider[];
  keys: SavedKey[]; // every AI key, without the key
  via: string; // the service that answered last
  creator: string; // who made this version of her, from the keys file
  hear: string; // an audio service's id, or '' for this PC
  hear_trouble: string; // why that service can't listen, or ''
  speak: string; // or '' for the free voice
  voice_id: string;
  audio_base: string;
  hear_model: string;
  speak_model: string;
  audio: Audio[];
  note?: string;
};

const FIRST = 'gemini'; // free to start, sees the screen, good at Hindi

export async function loadBrain(): Promise<BrainState | null> {
  const r = await fetch('/v1/trinity/brain', { headers: authHeaders() }).catch(() => null);
  return r?.ok ? r.json() : null;
}

export function BrainSetup({ state, onSaved, onClose }: { state: BrainState; onSaved: (s: BrainState) => void; onClose: () => void }) {
  const [provider, setProvider] = useState(state.provider || FIRST);
  const [key, setKey] = useState('');
  const [hear, setHear] = useState(state.hear);
  const [speak, setSpeak] = useState(state.speak);
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [voiceId, setVoiceId] = useState(state.voice_id);
  const [base, setBase] = useState(state.audio_base);
  const [hearModel, setHearModel] = useState(state.hear_model);
  const [speakModel, setSpeakModel] = useState(state.speak_model);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const pick = state.providers.find((p) => p.id === provider);
  useEffect(() => setMsg(null), [provider, hear, speak]);
  const used = state.audio.filter((a) => a.id === hear || a.id === speak); // whose keys to ask for
  const speaker = state.audio.find((a) => a.id === speak);
  const custom = hear === 'custom' || speak === 'custom';

  const save = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const wantsBrain = !!key.trim() || (!!pick?.has_key && provider !== state.provider);
      const r = await fetch('/v1/trinity/brain', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders() },
        body: JSON.stringify({
          provider: wantsBrain ? provider : '', key, hear, speak, voice_id: voiceId,
          audio_keys: Object.fromEntries(used.map((a) => [a.id, keys[a.id] ?? ''])),
          audio_base: base, hear_model: hearModel, speak_model: speakModel,
        }),
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.detail || `error ${r.status}`);
      setKey('');
      setKeys({});
      onSaved(d);
      setMsg({ ok: !d.hear_trouble, text: d.note || (d.ready ? 'Saved. My brain is on: ask me anything.' : 'Saved.') });
    } catch (e) {
      setMsg({ ok: false, text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="jv-scrim jv-tour-scrim">
      <form
        className="jv-panel jv-tour jv-brain"
        role="dialog"
        aria-modal="true"
        aria-label="Brain and voice keys"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <header>
          <h2>{state.ready ? 'Brain and voice' : 'Give me a brain'}</h2>
          <button type="button" className="jv-icon" onClick={onClose} aria-label="Close"><X size={18} /></button>
        </header>
        <p>
          {state.ready
            ? `I am thinking with ${state.model}.`
            : 'Without an AI key I only know simple commands. Paste one key and I can talk, plan and run your PC.'}
        </p>
        <label>
          AI to think with
          <select value={provider} onChange={(e) => setProvider(e.target.value)}>
            {state.providers.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}{p.id === FIRST ? ', best to start' : ''}{p.has_key ? ' · key saved' : ''}
              </option>
            ))}
          </select>
        </label>
        <label>
          Its key
          <input type="password" autoComplete="off" spellCheck={false} value={key} onChange={(e) => setKey(e.target.value)}
            placeholder={pick?.has_key ? 'Saved. Paste a new one to replace it' : 'Paste the key here'} />
        </label>
        <p className="jv-hint">
          {pick && <a href={pick.url} target="_blank" rel="noopener noreferrer">Get a key</a>}
          {pick?.sees
            ? '. This AI can also see: it gets a picture of the window I work in while I drive the PC, of the window in front when you ask about your screen, and of the camera in vision mode. Never one showing a password box or a key I recognise.'
            : '. This AI only reads names of buttons, so it is weaker at driving the PC than Gemini, OpenAI or Claude.'}
          {provider === FIRST && ' On its free plan, Google may use what you send to improve its products.'}
        </p>
        <h2>Sound</h2>
        <div className="jv-brain-two">
          <label>
            Listen with
            <select value={hear} onChange={(e) => (setHear(e.target.value), setHearModel(''))}>
              <option value="">This PC (free, private, slower)</option>
              {state.audio.filter((a) => a.hears).map((a) => <option key={a.id} value={a.id}>{a.label}{a.has_key ? ' · key saved' : ''}</option>)}
            </select>
          </label>
          <label>
            Speak with
            <select value={speak} onChange={(e) => (setSpeak(e.target.value), setVoiceId(''), setSpeakModel(''))}>
              <option value="">Free voice (good in Hindi)</option>
              {state.audio.filter((a) => a.speaks).map((a) => <option key={a.id} value={a.id}>{a.label}{a.has_key ? ' · key saved' : ''}</option>)}
            </select>
          </label>
        </div>
        {custom && (
          <label>
            The service’s address, ending in /v1
            <input value={base} onChange={(e) => setBase(e.target.value)} placeholder="https://api.example.com/v1" spellCheck={false} />
          </label>
        )}
        {used.map((a) => (
          <label key={a.id}>
            <span>{a.id === 'custom' ? 'Its key (if it needs one)' : `${a.label} key`}{a.url && <> · <a href={a.url} target="_blank" rel="noopener noreferrer">get a key</a></>}</span>
            <input type="password" autoComplete="off" spellCheck={false} value={keys[a.id] ?? ''} onChange={(e) => setKeys({ ...keys, [a.id]: e.target.value })}
              placeholder={a.has_key ? 'Saved. Paste a new one to replace it' : 'Paste the key here'} />
          </label>
        ))}
        {speaker && (
          <label>
            <span>Voice ID (optional){speaker.voices && <> · <a href={speaker.voices} target="_blank" rel="noopener noreferrer">find a voice</a></>}</span>
            <input value={voiceId} onChange={(e) => setVoiceId(e.target.value)} placeholder="Empty: its usual voice" spellCheck={false} />
          </label>
        )}
        {custom && (
          <div className="jv-brain-two">
            {hear === 'custom' && <label>Listening model<input value={hearModel} onChange={(e) => setHearModel(e.target.value)} placeholder="whisper-1" spellCheck={false} /></label>}
            {speak === 'custom' && <label>Speaking model<input value={speakModel} onChange={(e) => setSpeakModel(e.target.value)} placeholder="tts-1" spellCheck={false} /></label>}
          </div>
        )}
        <p className="jv-hint">
          {hear ? 'What you say after “Trinity” goes to that service to be written down.' : 'Your speech stays on this PC. A service hears Hindi better and sooner.'} If a service fails, I go back to this PC and the free voice.
        </p>
        {msg && <p role="status" className={msg.ok ? 'jv-ok' : 'jv-bad'}>{msg.text}</p>}
        <div className="jv-brain-go">
          <button type="button" className="jv-reset" onClick={onClose}>{state.ready ? 'Close' : 'Later'}</button>
          <button type="submit" className="jv-reset jv-go" disabled={busy}>{busy ? 'Checking…' : 'Save'}</button>
        </div>
      </form>
    </div>
  );
}
