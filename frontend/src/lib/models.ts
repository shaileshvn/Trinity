import type { ModelInfo } from '../types';

/** Trinity herself as the one who answers in the chat: her brain, with all her tools. */
export const TRINITY = 'trinity';
const TRINITY_MODEL = { id: TRINITY, object: 'model', created: 0, owned_by: 'trinity' } as ModelInfo;

// What a service lists beside chat models: code completion, picture and safety checkers,
// translators. Chosen for a chat, each of these only gives an error.
const NOT_CHAT = /embed|rerank|clip\b|detector|gliner|guard|topic-control|safety|translate|calibration|starcoder|decider|decision|cosmos|whisper|parakeet|tts|ocr|reward/i;

export const isChatModel = (id: string): boolean => !NOT_CHAT.test(id);

export const withTrinity = (models: ModelInfo[]): ModelInfo[] => [TRINITY_MODEL, ...models.filter((m) => m.id !== TRINITY && isChatModel(m.id))];

export const modelName = (id: string): string => (id === TRINITY ? 'Trinity' : id.split('/').pop() || id);

/** Will a model of this size (GB) run on a PC with this much memory and no graphics card? */
export function fits(sizeGb: number, ramGb: number): 'good' | 'slow' | 'no' {
  if (!ramGb) return 'slow';
  if (sizeGb <= ramGb * 0.3) return 'good';
  return sizeGb <= ramGb * 0.6 ? 'slow' : 'no';
}
