import { describe, expect, it } from 'vitest';
import { asksHowItGoes, asksSomething, firstPhrase, doingNow, stillWorking, stopped } from './working';

describe('while she works', () => {
  it('shows the step in the language you used', () => {
    expect(doingNow('whatsapp_message', true)).toContain('WhatsApp में');
    expect(doingNow('desktop_click', false)).toBe('Working on the screen…');
    expect(doingNow('anything', true)).toContain('काम');
  });
  it('answers you instead of dropping the work', () => {
    expect(stillWorking('अरे क्या कर रही हो')).toContain('रुको');
    expect(stillWorking('what are you doing')).toContain('stop');
    expect(stopped('रुको')).toContain('रोक दिया');
  });
  it('tells a question about the work from a new command', () => {
    expect(asksHowItGoes('अरे क्या कर रही हो अभी तक')).toBe(true);
    expect(asksHowItGoes('are you done')).toBe(true);
    expect(asksHowItGoes('यूट्यूब खोलो')).toBe(false);
    expect(asksHowItGoes('what is the time')).toBe(false);
  });
  it('starts with the first phrase of a long sentence only', () => {
    expect(firstPhrase('मैं आपका काम कर रही हूँ, और जैसे')?.[1]).toBe('मैं आपका काम कर रही हूँ,');
    expect(firstPhrase('Yes, opening it now')).toBeNull();
    expect(firstPhrase('It cost 1,000 rupees in all')).toBeNull();
    expect(firstPhrase('Done. I opened it, and then')).toBeNull();
  });
  it('knows when she waits for an answer', () => {
    expect(asksSomething('किसे भेजूँ? पहला या दूसरा बोलिए।')).toBe(true);
    expect(asksSomething('Brother को क्या लिखूँ?')).toBe(true);
    expect(asksSomething('WhatsApp to X: “hi”. Say yes to send it, or no to remove it.')).toBe(true);
    expect(asksSomething('Brother को भेज दिया।')).toBe(false);
  });
});
