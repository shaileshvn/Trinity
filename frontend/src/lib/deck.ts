/** What the dashboard shows and how it is worked out, apart from drawing it. */

export type App = {
  id: string; name: string; how: 'own' | 'mine' | 'key'; url: string; does: string; help?: string; hint?: string;
  fields?: { name: string; label: string; secret: boolean }[]; custom: boolean; connected: boolean; note: string;
};
export type ReportLine = {
  id: string; title: string; kind: string; status: 'queued' | 'working' | 'done' | 'failed' | 'stopped';
  step: string; created: number; finished: number | null; error?: string; seen?: boolean;
};
export type Video = { id: string; title: string; views: number; views_text: string; age: string; channel: string; length: string; url: string; thumb: string };
export type Report = Omit<ReportLine, 'seen'> & {
  ask?: { said?: string; script_of?: number };
  videos?: Video[]; ideas?: { title: string; why: string }[]; text?: string; notes?: string[];
  sources?: { title: string; url: string }[];
  script?: { text: string; by: string; n: number | null; source: { title: string; url: string; channel: string } | null };
};

export type Upload = { id: string; title: string; at: number; views: number; likes?: number; short: boolean; url: string };
export type Place = 'youtube' | 'instagram';
export type Channel = {
  id: string; kind: Place; name: string; url: string; error: string; needs_user?: boolean; following?: number;
  subscribers: number; subscribers_text: string; views: number;
  videos: number; week: number; week_shorts: number; week_full: boolean; last7: number; uploads: Upload[];
  pace: { subscribers?: number | null; views?: number | null };
};
export type Goal = {
  id: string; channel: string; channel_name: string; kind?: Place; metric: 'subscribers' | 'views' | 'videos_week'; target: number; by: string;
  now: number; left: number; percent: number; reached: boolean; days_left: number | null; need: number | null;
  pace: number | null; on_track: boolean | null; eta: string;
};
/** The daily brief, milestone alerts and Sunday report: what is on, when, and what she last said. */
export type Brief = {
  on: boolean; at: string; alerts: boolean; sunday: boolean; sunday_at: string;
  last_text: string; last_at: number; told: { text: string; at: number }[];
};
export type CreatorView = { channels: Channel[]; goals: Goal[]; week_start: number; at: number; brief?: Brief };

/** One video idea: it waits (no day), is planned (a day) or is done. */
export type Idea = {
  id: string; text: string; channel: string; channel_name: string; kind: Place | ''; day: string; done: boolean;
  at: number; done_at: number;
};
export type IdeaView = { ideas: Idea[]; today: string; channels: { id: string; name: string; kind: Place }[] };

const DAY_MS = 86400000;
const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
// a day is a date, not a moment: counted in UTC so no time zone can move it
const utc = (day: string) => { const [y, m, d] = day.split('-').map(Number); return Date.UTC(y, m - 1, d); };

/** The seven days, Monday first, of the week `offset` weeks from the one `today` is in. */
export function weekDays(today: string, offset = 0): string[] {
  const at = utc(today);
  const monday = at - ((new Date(at).getUTCDay() + 6) % 7) * DAY_MS + offset * 7 * DAY_MS;
  return Array.from({ length: 7 }, (_, n) => new Date(monday + n * DAY_MS).toISOString().slice(0, 10));
}

/** "2026-12-25" -> "Fri 25 Dec" */
export function dayLabel(day: string): string {
  const d = new Date(utc(day));
  return `${WEEKDAYS[(d.getUTCDay() + 6) % 7]} ${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
}

/** The ideas of the shown week by day, and the rest: late (planned before today, still open), waiting, done. */
export function sortIdeas(ideas: Idea[], today: string, days: string[]) {
  return {
    byDay: Object.fromEntries(days.map((d) => [d, ideas.filter((i) => i.day === d)])) as Record<string, Idea[]>,
    late: ideas.filter((i) => !i.done && !!i.day && i.day < today && !days.includes(i.day)),
    waiting: ideas.filter((i) => !i.done && !i.day),
    done: ideas.filter((i) => i.done && !days.includes(i.day)),
  };
}

/** "09:00" -> "9 AM", "19:30" -> "7:30 PM". */
export function clock12(at: string): string {
  const [h, m] = at.split(':').map(Number);
  if (!(h >= 0 && h <= 23) || !(m >= 0 && m <= 59)) return at;
  return `${h % 12 || 12}${m ? `:${String(m).padStart(2, '0')}` : ''} ${h < 12 ? 'AM' : 'PM'}`;
}
export const METRICS: Record<Goal['metric'], string> = { subscribers: 'subscribers', views: 'views', videos_week: 'uploads a week' };
const PAGE_METRICS: Partial<Record<Goal['metric'], string>> = { subscribers: 'followers', videos_week: 'posts a week' };

/** What a goal counts, in the words of where it is: an Instagram page has followers and posts, and no total views. */
export function metricsOf(kind?: Place): Partial<Record<Goal['metric'], string>> {
  return kind === 'instagram' ? PAGE_METRICS : METRICS;
}

/** What one upload or post drew, as far as it is known: "9,000 plays", "120 likes", "1,000 views". */
export function drew(u: Upload, kind?: Place): string {
  if (kind !== 'instagram') return `${u.views.toLocaleString()} views`;
  return u.views ? `${u.views.toLocaleString()} plays` : u.likes ? `${u.likes.toLocaleString()} likes` : '';
}

/** 12345 -> "12.3K": a count short enough to read at a glance. */
export function compact(n: number): string {
  for (const [size, name] of [[1e9, 'B'], [1e6, 'M'], [1e3, 'K']] as const) {
    if (Math.abs(n) >= size) return `${(n / size).toFixed(1).replace(/\.0$/, '')}${name}`;
  }
  return String(Math.round(n));
}

/** "100k", "1.5 lakh", "2 crore", "1,00,000" -> the number. NaN when it isn't one. */
export function parseTarget(text: string): number {
  const m = text.trim().toLowerCase().replace(/,/g, '').match(/^(\d+(?:\.\d+)?)\s*(k|m|b|thousand|lakh|lac|million|crore|billion)?$/);
  if (!m) return NaN;
  const times = { k: 1e3, thousand: 1e3, lakh: 1e5, lac: 1e5, m: 1e6, million: 1e6, crore: 1e7, b: 1e9, billion: 1e9 }[m[2] ?? ''] ?? 1;
  return Math.round(Number(m[1]) * times);
}

const aDay = (x: number): string => (Math.abs(x) >= 10 ? compact(x) : x.toFixed(1).replace(/\.0$/, ''));

/** Where a goal stands, in a line: what is left, what it needs a day, and the verdict. */
export function goalNote(g: Goal): string {
  if (g.metric === 'videos_week') return g.reached ? 'Met for this week.' : `${g.left} more by Sunday.`;
  if (g.reached) return 'Reached.';
  if (g.days_left !== null && g.days_left <= 0) return 'The day you set has passed.';
  const pace = g.pace === null ? 'Her pace shows after a few days of notes.' : '';
  if (g.need !== null) {
    const need = `${g.days_left} days left: needs ${aDay(g.need)} a day`;
    return g.pace === null ? `${need}. ${pace}` : `${need}, you gain about ${aDay(g.pace)} a day: ${g.on_track ? 'on track' : 'behind'}.`;
  }
  if (g.pace !== null && g.eta) return `At about ${aDay(g.pace)} a day you reach it around ${g.eta}.`;
  return pace || 'No day set, and no growth in her notes yet.';
}

export type AskKind = 'topic_videos' | 'channel_videos' | 'script' | 'web';
export const KINDS: Record<AskKind, { label: string; ask: string; go: string; field: 'topic' | 'channel' }> = {
  topic_videos: { label: 'Trending', ask: 'Topic, e.g. black holes', go: 'Find videos', field: 'topic' },
  channel_videos: { label: 'Channel', ask: 'Channel name, @handle or link', go: 'Find videos', field: 'channel' },
  script: { label: 'Script', ask: 'What the video is about', go: 'Write script', field: 'topic' },
  web: { label: 'Research', ask: 'Any question', go: 'Research it', field: 'topic' },
};

export function missing(kind: AskKind, text: string): string {
  if (text.trim()) return '';
  return kind === 'channel_videos' ? 'Which channel?' : kind === 'web' ? 'What should she find out?' : 'Which topic?';
}

export function ago(at: number, now = Date.now() / 1000): string {
  const s = Math.max(0, now - at);
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  const d = Math.floor(s / 86400);
  return d === 1 ? 'yesterday' : `${d} days ago`;
}

export const bar = (views: number, top: number): string => `${Math.max(1, Math.round((100 * views) / top))}%`;

export type Spot = { id: string; name: string; connected: boolean; x: number; y: number; wire: string };

/** Where each app floats: an arc on either side of her head, and a last spot to add one. */
export function placeApps(apps: App[], w: number, h: number): Spot[] {
  if (w < 320 || h < 260) return [];
  const all = [...apps.slice(0, 9), { id: 'add', name: 'Add app', connected: false }];
  const left = all.filter((_, i) => i % 2 === 0);
  const right = all.filter((_, i) => i % 2 === 1);
  const cx = w / 2, cy = h * 0.42;
  const side = (list: typeof all, dir: -1 | 1): Spot[] =>
    list.map((a, i) => {
      const t = list.length === 1 ? 0.5 : i / (list.length - 1);
      const y = 46 + t * (h - 120);
      const bend = Math.sin(Math.PI * t); // out in the middle, in at the ends
      const out = Math.min(w / 2 - 48, Math.max(150, h * 0.4) + bend * 46);
      const x = cx + dir * out;
      const near = cx + dir * Math.min(90, w * 0.16);
      return { id: a.id, name: a.name, connected: a.connected, x, y, wire: `M${x - dir * 28} ${y}Q${(x + near) / 2} ${y} ${near} ${cy + (y - cy) * 0.35}` };
    });
  return [...side(left, -1), ...side(right, 1)];
}

/** Her written reports: headings, list lines and paragraphs. Anything else is just text. */
export function blocks(text: string): { kind: 'h' | 'li' | 'p'; text: string }[] {
  return text.split('\n').map((l) => l.trim()).filter((l) => l && !/^[-*_]{3,}$/.test(l)).map((l) => {
    const clean = (s: string) => s.replace(/\*\*(.+?)\*\*/g, '$1').replace(/`(.+?)`/g, '$1').trim();
    if (/^#{1,6}\s/.test(l) || /^\*\*[^*]+\*\*:?$/.test(l)) return { kind: 'h' as const, text: clean(l.replace(/^#+\s*/, '')) };
    if (/^([-*•]|\d+[.)])\s/.test(l)) return { kind: 'li' as const, text: clean(l.replace(/^([-*•]|\d+[.)])\s+/, '')) };
    return { kind: 'p' as const, text: clean(l) };
  });
}

/** The whole report as plain text, to copy or save. */
export function reportText(r: Report): string {
  const out = [r.title];
  if (r.script) out.push(r.script.text);
  if (r.ideas?.length) out.push('Video ideas\n' + r.ideas.map((i) => `- ${i.title}: ${i.why}`).join('\n'));
  if (r.videos?.length) out.push(r.videos.map((v, i) => `${i + 1}. ${v.title}\n   ${[v.channel, `${v.views_text} views`, v.age].filter(Boolean).join(', ')}\n   ${v.url}`).join('\n'));
  if (r.text) out.push(r.text);
  if (r.sources?.length) out.push('Sources\n' + r.sources.map((s, i) => `[${i + 1}] ${s.title} ${s.url}`).join('\n'));
  return out.join('\n\n') + '\n';
}

const HINDI = /[\u0900-\u097f]/;

/** What she says about a report when you open it: that it is there, and the best of it. */
export function reportTalk(r: Report): string {
  const hi = HINDI.test(r.ask?.said ?? '') || (HINDI.test(r.text ?? '') && !r.videos);
  const first = r.videos?.[0];
  const cut = (s: string, n = 90) => (s.length > n ? `${s.slice(0, n).trimEnd()}…` : s);
  if (r.status === 'failed') return hi ? `यह रिपोर्ट नहीं बन पाई। ${r.error ?? ''}` : `I couldn't finish this one. ${r.error ?? ''}`.trim();
  if (r.status !== 'done') return hi ? 'इस पर मैं अभी काम कर रही हूँ।' : "I'm still working on this one.";
  const out = [hi ? 'आपकी रिपोर्ट तैयार है।' : 'Your report is ready.'];
  if (r.script && !r.videos) out[0] = hi ? 'आपकी स्क्रिप्ट तैयार है।' : 'Your script is ready.';
  if (first) {
    const top = r.kind === 'channel_videos';
    out.push(hi ? `${top ? 'सबसे ज़्यादा देखा गया' : 'सबसे तेज़ बढ़ता'} वीडियो है “${cut(first.title)}”, ${first.views_text} views के साथ।`
      : `The ${top ? 'most viewed' : 'fastest growing'} video is “${cut(first.title)}”, with ${first.views_text} views.`);
  }
  if (r.script && r.videos) out.push(hi ? `नंबर ${r.script.n} की नई स्क्रिप्ट भी लिख दी है।` : `I also wrote a new script from number ${r.script.n}.`);
  if (r.ideas?.length) out.push(hi ? `साथ में ${r.ideas.length} वीडियो आइडिया भी हैं।` : `There are ${r.ideas.length} video ideas too.`);
  if (r.text && !r.videos) {
    const lead = blocks(r.text).find((b) => b.kind === 'p')?.text.replace(/\s*\[[\d, ]+\]/g, '') ?? '';
    out.push((lead.match(/^[\s\S]*?[.!?।](?=\s|$)/)?.[0] ?? cut(lead, 200)).trim());
  }
  return out.filter(Boolean).join(' ');
}
