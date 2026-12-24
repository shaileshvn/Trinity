import type { ResearchEvent, SSEEvent } from '../types';
import { getBase, authHeaders } from './api';
import { splitStatusFrames } from './orbStates';
import { timeZoneHeaders } from './timezone';
import { doingNow } from './working';

export interface ChatRequest {
  model: string;
  messages: Array<{ role: string; content: string }>;
  stream: true;
  temperature?: number;
  max_tokens?: number;
}

export async function* streamChat(
  request: ChatRequest,
  signal?: AbortSignal,
): AsyncGenerator<SSEEvent> {
  const base = getBase();
  const response = await fetch(`${base}/v1/chat/completions`, {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json', ...timeZoneHeaders() }),
    body: JSON.stringify(request),
    signal,
  });

  if (!response.ok) {
    throw new Error(`Chat request failed: ${response.status}`);
  }

  const reader = response.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop() || '';

      let currentEvent: string | undefined;

      for (const line of lines) {
        if (line.startsWith('event: ')) {
          currentEvent = line.slice(7).trim();
        } else if (line.startsWith('data: ')) {
          const data = line.slice(6);
          if (data === '[DONE]') return;
          yield { event: currentEvent, data };
          currentEvent = undefined;
        } else if (line.trim() === '') {
          currentEvent = undefined;
        }
      }
    }
  } finally {
    reader.releaseLock();
  }
}

export async function* streamResearch(
  query: string,
  model?: string,
  signal?: AbortSignal,
): AsyncGenerator<ResearchEvent> {
  // /api/research is mounted at the server root — strip any trailing /v1
  // from the base so configurations like "http://host:8000/v1" still resolve.
  const base = getBase().replace(/\/v1\/?$/, '');
  const response = await fetch(`${base}/api/research`, {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ query, ...(model ? { model } : {}) }),
    signal,
  });

  if (!response.ok) {
    throw new Error(`Research request failed: ${response.status}`);
  }

  const reader = response.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop() || '';

      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        const data = line.slice(6);
        if (data === '[DONE]') return;
        try {
          const parsed = JSON.parse(data) as ResearchEvent;
          yield parsed;
          if (parsed.type === 'done') return;
        } catch {
          // skip malformed chunks
        }
      }
    }
  } finally {
    reader.releaseLock();
  }
}

const root = () => getBase().replace(/\/v1\/?$/, '');
const post = (path: string, body: object, signal?: AbortSignal) =>
  fetch(`${root()}/v1/trinity/${path}`, {
    method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify(body), signal,
  });

const TYPED_CHAT = {
  role: 'system',
  content:
    'You are Trinity, the user\'s personal AI assistant. This is a typed chat, read on screen: you may use short markdown. ' +
    'You are female: in Hindi say करती हूँ, not करता हूँ.',
};

/** Trinity herself, with her tools, as the same events the other models give. */
export async function* streamTrinity(
  messages: Array<{ role: string; content: string }>,
  chat: string,
  signal?: AbortSignal,
): AsyncGenerator<SSEEvent> {
  const conversation_id = `chat-${chat}`;
  const run = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
  // Closing the stream isn't enough: she would finish the step she is on.
  const stop = () => void post('stop', { conversation_id, run }).catch(() => undefined);
  signal?.addEventListener('abort', stop, { once: true });
  try {
    const r = await post('reply/stream', { conversation_id, run, messages: [TYPED_CHAT, ...messages.slice(-16)], events: true }, signal);
    if (!r.ok || !r.body) throw new Error("Trinity didn't answer. Try again.");
    const reader = r.body.getReader();
    const decoder = new TextDecoder();
    const hindi = /[\u0900-\u097f]/.test(messages[messages.length - 1]?.content ?? '');
    let rest = '';
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return;
      const got = splitStatusFrames(rest + decoder.decode(value, { stream: true }));
      rest = got.rest;
      for (const e of got.events) {
        if (e.type !== 'tool') continue;
        const tool = doingNow(e.name, hindi).replace('…', '');
        yield e.phase === 'start'
          ? { event: 'tool_call_start', data: JSON.stringify({ tool, arguments: {} }) }
          : { event: 'tool_call_end', data: JSON.stringify({ tool, success: true }) };
      }
      if (got.text) yield { data: JSON.stringify({ choices: [{ delta: { content: got.text } }] }) };
    }
  } finally {
    signal?.removeEventListener('abort', stop);
  }
}

type WebReport = { id: string; status: string; step: string; error?: string; text?: string; sources?: { title: string; url: string }[] };

/** A web report on any question. It is saved on the dashboard as well. */
export async function* streamReport(topic: string, signal?: AbortSignal): AsyncGenerator<ResearchEvent> {
  const r = await post('reports', { kind: 'web', topic }, signal);
  const made = (await r.json()) as WebReport & { detail?: string };
  if (!r.ok) {
    yield { type: 'error', message: made.detail || 'The research could not start' };
    return;
  }
  const stop = () => void post(`reports/${made.id}/stop`, {}).catch(() => undefined);
  signal?.addEventListener('abort', stop, { once: true });
  let step = '';
  try {
    for (;;) {
      await new Promise((ok) => setTimeout(ok, 900));
      if (signal?.aborted) throw new DOMException('Stopped', 'AbortError');
      const got = await fetch(`${root()}/v1/trinity/reports/${made.id}`, { headers: authHeaders(), signal });
      if (!got.ok) throw new Error('That report is gone');
      const now = (await got.json()) as WebReport;
      if (now.step && now.step !== step && now.status === 'working') {
        if (step) yield { type: 'search_result', num_hits: 0 };
        step = now.step;
        yield { type: 'search_call', arguments: { query: step } };
      }
      if (now.status === 'done') {
        if (step) yield { type: 'search_result', num_hits: now.sources?.length ?? 0 };
        const list = (now.sources ?? []).map((s, i) => `${i + 1}. [${s.title.replace(/[[\]]/g, '').slice(0, 90)}](${s.url})`).join('\n');
        yield { type: 'synthesis', text: `${now.text ?? ''}\n\n**Sources**\n\n${list}` };
        yield { type: 'done' };
        return;
      }
      if (now.status === 'failed' || now.status === 'stopped') {
        yield { type: 'error', message: now.error || 'Stopped' };
        return;
      }
    }
  } finally {
    signal?.removeEventListener('abort', stop);
  }
}
