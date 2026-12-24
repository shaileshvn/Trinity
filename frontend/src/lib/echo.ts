/**
 * Heard text that is Trinity's own recent words coming back through a mic.
 * An echo repeats its words in order, so a heard word counts only inside a run
 * of 3+ consecutive words that Trinity also said in a row (first 4 letters is
 * enough: recognizers mishear a little). Echo = 4+ words, 70% of them in such
 * runs. You reusing a few of its words in your own sentence is not an echo.
 * Same rule as the server's is_own_echo.
 */
export function isPastEcho(heard: string, said: string[]): boolean {
  const words = (s: string) => s.toLowerCase().match(/[a-z0-9'\u0900-\u097f]+/g) ?? [];
  const h = words(heard);
  const p = words(said.join(' '));
  if (h.length < 4) return false;
  const same = (a: string, b: string) => a === b || (a.length >= 4 && b.startsWith(a.slice(0, 4)));
  const cut = new Array(h.length).fill(false);
  for (let i = 0; i < h.length; i++) {
    for (let j = 0; j < p.length; j++) {
      let k = 0;
      while (i + k < h.length && j + k < p.length && same(h[i + k], p[j + k])) k++;
      if (k >= 3) for (let n = i; n < i + k; n++) cut[n] = true;
    }
  }
  return cut.filter(Boolean).length >= 0.7 * h.length;
}

const CONSONANTS: Record<string, string> = {
  क: 'k', ख: 'k', ग: 'g', घ: 'g', च: 'c', छ: 'c', ज: 'j', झ: 'j', ट: 't', ठ: 't', ड: 'd', ढ: 'd', ण: 'n', त: 't', थ: 't',
  द: 'd', ध: 'd', न: 'n', प: 'p', फ: 'p', ब: 'b', भ: 'b', म: 'm', य: 'y', र: 'r', ल: 'l', व: 'v', श: 's', ष: 's', स: 's', ह: 'h', 'ं': 'n', 'ँ': 'n',
};

/** A word by its consonants, the same in both scripts: her Hindi comes back through the
 *  mic as "dekh rahi hoon" when the browser is listening for English. */
function bones(word: string): string {
  if (/[\u0900-\u097f]/.test(word))
    return [...word.normalize('NFD').replace(/\u093c/g, '')].map((c) => CONSONANTS[c] ?? '').join('').replace(/(.)\1+/g, '$1').replace(/n$/, '');
  return word.replace(/ph|f/g, 'p').replace(/w/g, 'v').replace(/ch/g, 'c').replace(/sh/g, 's').replace(/z/g, 'j').replace(/q/g, 'k')
    .replace(/([kgtdbj])h/g, '$1').replace(/[^bcdghjklmnprstvxy]/g, '').replace(/(.)\1+/g, '$1').replace(/n$/, '');
}

const wordsOf = (s: string): string[] => s.toLowerCase().match(/[a-z0-9'\u0900-\u097f]+/g) ?? [];
/** Said to her, never by her in the middle of a reply: one of these is enough to stop. */
const TO_HER = new Set(
  ('stop wait no nope listen hey trinity hold enough quiet cancel leave ruk ruko suno sun nahi nahin bas chup are arey chhodo rehne ' +
    'रुक रुको रुकिए सुन सुनो सुनिए नहीं नही ना बस चुप अरे ट्रिनिटी त्रिनिटी छोड़ छोड़ो रहने मत').split(' '),
);
const NOISE = new Set('hmm hm uh um ah oh mm huh the a i to of and so हम्म उम आ अ'.split(' '));

/** The words that aren't hers: what you said over her. */
export function yours(heard: string, speaking: string): string[] {
  const said = wordsOf(speaking);
  const spoken = new Set(said);
  const skeleton = new Set(said.map(bones).filter((b) => b.length > 1));
  // "mein", "hoon" have one consonant: enough only against her words in the other script
  const hindi = (w: string) => /[\u0900-\u097f]/.test(w);
  const other = (w: string) => said.some((r) => hindi(r) !== hindi(w) && bones(r) === bones(w));
  return wordsOf(heard).filter(
    (w) => !NOISE.has(w) && !spoken.has(w) && !skeleton.has(bones(w)) && !other(w) && !(w.length >= 4 && said.some((r) => r.startsWith(w.slice(0, 4)))),
  );
}

/**
 * You talking over Trinity, so she stops at once: one word that is said *to* her ("no",
 * "सुनो", "Trinity"), or any two words that aren't hers and aren't just her own voice
 * misheard. It used to take three long words, which most Hindi sentences don't have.
 */
export function isBargeIn(heard: string, speaking: string): boolean {
  const mine = yours(heard, speaking);
  const spoken = wordsOf(speaking);
  if (wordsOf(heard).some((w) => TO_HER.has(w) && !spoken.includes(w))) return true;
  return mine.length >= 2 && mine.length >= 0.4 * wordsOf(heard).length;
}

/** All of it is her own voice, still coming back just after she spoke. */
export function isOwnVoice(heard: string, speaking: string): boolean {
  const all = wordsOf(heard);
  return all.length > 0 && !!speaking && yours(heard, speaking).length < 0.34 * all.length;
}

/** What you said, without the pieces of her reply around it: runs of 3+ of her words. */
export function withoutEcho(heard: string, speaking: string): string {
  const reply = wordsOf(speaking);
  const parts = heard.match(/\S+/g) ?? [];
  const clean = parts.map((p) => wordsOf(p).join(''));
  const same = (a: string, b: string) => a === b || (a.length >= 4 && b.startsWith(a.slice(0, 4))) || (bones(a).length > 1 && bones(a) === bones(b));
  const cut = new Array(parts.length).fill(false);
  for (let i = 0; i < parts.length; i++)
    for (let j = 0; j < reply.length; j++) {
      let k = 0;
      while (i + k < parts.length && j + k < reply.length && clean[i + k] && same(clean[i + k], reply[j + k])) k++;
      if (k >= 3) for (let n = i; n < i + k; n++) cut[n] = true;
    }
  return parts.filter((_, n) => !cut[n]).join(' ');
}

/**
 * A reply of 1-2 words ("yes", "stop", "cancel it") is too short to tell whose voice
 * it is: its clip is mostly room noise or Trinity's own last words, which made voice ID
 * reject the owner's "yes" while "I said yes" passed. Counted by the recognized
 * words, not the audio, so background noise can't make it look longer.
 */
export function tooShortToJudge(heard: string): boolean {
  return (heard.match(/[\p{L}\p{N}']+/gu) ?? []).length <= 2;
}
