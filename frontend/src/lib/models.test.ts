import { describe, expect, it } from 'vitest';
import type { ModelInfo } from '../types';
import { TRINITY, fits, modelName, withTrinity } from './models';

describe('who answers in the chat', () => {
  const list = ['bigcode/starcoder2-15b', 'nvidia/nvclip', 'nvidia/llama-3.1-nemoguard-8b-topic-control', 'qwen/qwen4-35b-a3b', 'llama3.3:latest'];
  it('puts Trinity first and leaves out what cannot chat', () => {
    const ids = withTrinity(list.map((id) => ({ id }) as ModelInfo)).map((m) => m.id);
    expect(ids).toEqual([TRINITY, 'qwen/qwen4-35b-a3b', 'llama3.3:latest']);
  });
  it('names them shortly', () => {
    expect([modelName(TRINITY), modelName('qwen/qwen4-35b-a3b')]).toEqual(['Trinity', 'qwen4-35b-a3b']);
  });
  it('says what this PC can run', () => {
    expect([fits(2.7, 15.4), fits(6.6, 15.4), fits(17, 15.4)]).toEqual(['good', 'slow', 'no']);
  });
});
