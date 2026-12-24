import { afterEach, describe, expect, it, vi } from 'vitest';
import { streamReport, streamTrinity } from './sse';

const body = (...parts: string[]) => new ReadableStream({ start(c) { parts.forEach((p) => c.enqueue(new TextEncoder().encode(p))); c.close(); } });
afterEach(() => vi.unstubAllGlobals());

describe('the chat with Trinity herself', () => {
  it('gives her words and steps as the chat understands them, in her own conversation', async () => {
    const f = vi.fn(async (_u: string, _o: RequestInit) => new Response(body('\x1e{"type":"tool","name":"web_search","phase":"start"}\n', '\x1e{"type":"tool","name":"web_search","phase":"end"}\nTo', 'kyo.')));
    vi.stubGlobal('fetch', f);
    const got = [];
    for await (const e of streamTrinity([{ role: 'user', content: 'capital of Japan' }], 'c1')) got.push(e);
    expect(got.map((e) => e.event ?? JSON.parse(e.data).choices[0].delta.content)).toEqual(['tool_call_start', 'tool_call_end', 'To', 'kyo.']);
    expect(JSON.parse(got[0].data).tool).toBe('Looking it up online');
    const sent = JSON.parse(f.mock.calls[0][1].body as string);
    expect(sent.conversation_id).toBe('chat-c1');
    expect(sent.messages.at(-1).content).toBe('capital of Japan');
  });
  it('stops her work, not only the reading, when you press stop', async () => {
    const f = vi.fn(async (u: string) => (u.endsWith('/stop') ? new Response('{}') : new Response(body('a'))));
    vi.stubGlobal('fetch', f);
    const c = new AbortController();
    const it = streamTrinity([{ role: 'user', content: 'x' }], 'c1', c.signal);
    await it.next();
    c.abort();
    expect(f.mock.calls.some(([u]) => String(u).endsWith('/v1/trinity/stop'))).toBe(true);
  });
  it('says why a report failed', async () => {
    vi.stubGlobal('fetch', vi.fn(async (_u: string, o?: RequestInit) => new Response(JSON.stringify(o?.method === 'POST' ? { id: 'x', status: 'queued', step: '' } : { id: 'x', status: 'failed', step: '', error: 'No internet' }))));
    const got = [];
    for await (const e of streamReport('tea')) got.push(e);
    expect(got).toEqual([{ type: 'error', message: 'No internet' }]);
  });
});
