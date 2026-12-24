import { describe, expect, it } from 'vitest';
import { napKind } from './nap';

describe('sleep and wake', () => {
  it('hears both, in either order and language', () => {
    for (const s of ['Wake up Trinity', 'Trinity, wake up!', 'hey Trinity wake up', 'वेक अप ट्रिनिटी', 'ट्रिनिटी जाग जाओ', 'wake up Trinity and open YouTube', 'Trinity utho'])
      expect([s, napKind(s)]).toEqual([s, 'wake']);
    for (const s of ['Sleep Trinity', 'Trinity sleep', 'Trinity, go to sleep.', 'go to sleep', 'ट्रिनिटी सो जाओ', 'स्लीप ट्रिनिटी', 'Trinity sleep mode', 'so jao Trinity'])
      expect([s, napKind(s)]).toEqual([s, 'sleep']);
  });
  it('leaves other sentences alone', () => {
    for (const s of ['sleep', 'wake up', 'put the PC to sleep', 'Trinity, how much sleep do I need?', 'set an alarm to wake up at 7', 'Trinity, play sleep music', 'Trinity wake me up at 6'])
      expect([s, napKind(s)]).toEqual([s, '']);
  });
});
