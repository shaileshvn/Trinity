/** "Sleep Trinity" and "wake up Trinity", the same rules as the server's nap.py. */

const NAME = "(?:trinity'?s?|trinit(?:i|ie|ee|y)+|trinidy|trinty|trini ?t(?:y|ee|i)|tr[ea]nity|treenity|thinity|tri ?nity|(?:ट्|त्|थ्)र[िीे][नण][िीे]?(?:ट्)?ट[िीे]|ट्रिनटी)";
const END = '(?![\\w\\u0900-\\u097f])';
const GAP = '[\\s,.!?।]*';
const MORE = `(?:(?:hey|ok|okay|please|now|again|just|अब|अभी|प्लीज़|प्लीज|हे|अरे|सुनो|ab|abhi|arey?)${END}${GAP})*`;
const WAKE = '(?:wake ?up|woke up|get up|वेक ?अप|जाग(?:ो| जाओ| जा)|उठ(?:ो| जाओ| जा)|jaa?go|jaa?g ja+o?|utho|uth ja+o?)';
const SLEEP = '(?:(?:go|get|turn)(?: back)?(?: in)?(?: ?to)?(?: the)? sleep(?: mode)?|sleep mode(?: on)?|sleep(?:ing)?|slip|सो जा(?:ओ|इए|ना)?|स्लीप(?: मोड)?(?: (?:में|पर|ऑन))?(?: (?:जाओ|चली जाओ|हो जाओ|करो|कर दो))?|so ja+(?:o|iye)?)';
const both = (word: string) => `(?:${NAME}${END}${GAP}${MORE}${word}${END}|${word}${END}${GAP}${MORE}${NAME}${END})`;
const TO_WAKE = new RegExp(`^[^\\w\\u0900-\\u097f]*${MORE}${both(WAKE)}`, 'i');
const TO_SLEEP = new RegExp(`^[^\\w\\u0900-\\u097f]*${MORE}(?:${both(SLEEP)}|(?:go(?: back)? to sleep|sleep mode(?: on)?|सो जाओ|स्लीप मोड|so jao)${END})${GAP}${MORE}$`, 'i');

export function napKind(said: string): 'wake' | 'sleep' | '' {
  return TO_WAKE.test(said) ? 'wake' : TO_SLEEP.test(said) ? 'sleep' : '';
}
