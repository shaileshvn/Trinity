/** While Trinity is working on something: what to show, and what to do with what you say. */

const HINDI = /[\u0900-\u097f]/;

/** The step she is on, in a few words for the screen. */
export function doingNow(tool: string, hindi: boolean): string {
  if (tool.startsWith('whatsapp_')) return hindi ? 'WhatsApp में देख रही हूँ…' : 'Looking in WhatsApp…';
  if (/^(desktop_|browser_|drive_pc|open_|play_)/.test(tool)) return hindi ? 'स्क्रीन पर काम कर रही हूँ…' : 'Working on the screen…';
  if (tool === 'web_search') return hindi ? 'इंटरनेट पर देख रही हूँ…' : 'Looking it up online…';
  return hindi ? 'काम कर रही हूँ…' : 'Working on it…';
}

/** Only asking how it goes: the work goes on. Anything else said meanwhile is a new command. */
export function asksHowItGoes(heard: string): boolean {
  return /^[\s,.!?।]*((अरे|arey?|hey|trinity|ट्रिनिटी)\s+)*(क्या (कर रही हो|हुआ|हो रहा है|चल रहा है)|हो गया( क्या)?|कहाँ तक|कितना (बाकी|टाइम)|kya (kar rahi ho|hua|ho raha hai)|ho gaya( kya)?|what are you doing|what('?s| is) happening|are you (done|there|working)|done yet|how long)(?![\w\u0900-\u097f])/i.test(heard);
}

/** Said to someone who asks while she works, so the work isn't dropped unheard. */
export function stillWorking(heard: string): string {
  return HINDI.test(heard) ? 'मैं अभी आपका काम कर रही हूँ। रोकना हो तो “रुको” बोलिए।' : 'I\'m still working on it. Say "stop" to stop me.';
}

export function stopped(heard: string): string {
  return HINDI.test(heard) ? 'ठीक है, रोक दिया।' : 'Okay, stopped.';
}

/** Does this reply wait for an answer? Then the wake word isn't needed for a good while. */
export function asksSomething(reply: string): boolean {
  const end = reply.trim().slice(-160);
  return /[?？]\s*$/.test(end) || /\bsay (yes|send|first)\b|बोलिए/i.test(end);
}

/** The start of a reply up to a comma, once it is long enough to say by itself. */
export function firstPhrase(reply: string): RegExpMatchArray | null {
  return reply.match(/^(?=[^.!?…।]{18,})([^.!?…।]{14,}?[,;:])(\s+)/);
}
