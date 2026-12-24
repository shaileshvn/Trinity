import { describe, expect, it } from 'vitest';
import { isBargeIn, isOwnVoice, isPastEcho, tooShortToJudge, withoutEcho } from './echo';

const SAID = [
  'I started a change to add a restart button in the desktop app and the browser.',
  'Self test passed: all 20 checks good in 39 seconds. Say show the report to see every check.',
];

describe('isPastEcho', () => {
  it("ignores Trinity's own words coming back through the mic", () => {
    expect(isPastEcho('self test passed all 20 checks good', SAID)).toBe(true);
    expect(isPastEcho('say show the report to see every check', SAID)).toBe(true);
    expect(isPastEcho('a restart button in the desktop app and the browser', SAID)).toBe(true);
  });
  it('lets the user through, even reusing its words', () => {
    expect(isPastEcho('Trinity, can you add a restart button in desktop app as well as browser?', SAID)).toBe(false);
    expect(isPastEcho('make sure the restart button change is minimal', SAID)).toBe(false);
    expect(isPastEcho('show the report', SAID)).toBe(false); // short command
    expect(isPastEcho('self test passed all checks', [])).toBe(false); // nothing said
  });
});

describe('isBargeIn', () => {
  const NOW = 'I started a change to add a restart button in the desktop app and the browser.';
  it('stops for you', () => {
    expect(isBargeIn('wait open chrome instead please', NOW)).toBe(true);
  });
  const HI = 'WhatsApp में देख रही हूँ। इस नाम की 2 चैट मिलीं। किसे भेजूँ? पहला या दूसरा बोलिए।';
  it('stops for short Hindi and for one word said to her', () => {
    for (const w of ['रुक जा', 'सुनो', 'नहीं', 'अरे ये मत कर', 'यूट्यूब खोलो', 'no', 'Trinity', 'gaana chalao'])
      expect([w, isBargeIn(w, HI)]).toEqual([w, true]);
    expect(isBargeIn('open youtube', NOW)).toBe(true);
  });
  it('knows her own Hindi, also when it is heard as English', () => {
    for (const w of ['में देख रही हूँ', 'mein dekh rahi hoon', 'kise bhejoon pehla ya dusra', 'is naam ki 2 chat'])
      expect([w, isBargeIn(w, HI)]).toEqual([w, false]);
    expect(isOwnVoice('pehla ya dusra boliye', HI)).toBe(true);
    expect(isOwnVoice('दूसरे वाले को भेज दो', HI)).toBe(false);
  });
  it('takes her words out of yours', () => {
    expect(withoutEcho('इस नाम की 2 चैट यूट्यूब खोलो', HI)).toBe('यूट्यूब खोलो');
  });
  it('keeps talking for its own voice, misheard or not, and for noise', () => {
    expect(isBargeIn('started change restart button', NOW)).toBe(false);
    expect(isBargeIn('restart button desktop browser lyrtron', NOW)).toBe(false);
    expect(isBargeIn('hmm so', NOW)).toBe(false);
  });
});

describe('tooShortToJudge', () => {
  it('lets one- and two-word replies through without a voice check', () => {
    for (const s of ['Yes.', 'yes please', 'Stop!', 'हाँ', 'cancel it']) expect(tooShortToJudge(s)).toBe(true);
  });
  it('still checks the voice of real sentences', () => {
    for (const s of ['I said yes.', 'close the calculator', 'send it to Ravi']) expect(tooShortToJudge(s)).toBe(false);
  });
});
