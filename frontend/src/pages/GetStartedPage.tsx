import { useNavigate } from 'react-router';
import { useAppStore } from '../lib/store';

type Part = { name: string; what: string; say?: string[]; go?: string; button?: string; note?: string };

const PARTS: Part[] = [
  {
    name: 'Chat', go: '/', button: 'Open chat',
    what: 'Type to Trinity. She answers and does things on this PC, just as she does by voice. Your chats are kept in the menu on the left.',
    say: ['Open WhatsApp and search Rahul', 'Find my newest PDF', 'What is the weather tomorrow?'],
  },
  {
    name: 'Trinity live', go: '/trinity', button: 'Talk to her',
    what: 'The humanoid screen. Talk to her hands-free in Hindi or English, and speak over her to stop her.',
    say: ['Trinity, यूट्यूब खोलो', 'रुको'],
  },
  {
    name: 'Dashboard', go: '/dashboard', button: 'Open dashboard',
    what: 'Work she does in the background: trending videos, a channel’s most popular videos, scripts and web research. You also connect your apps here.',
    say: ['Find 10 trending videos on space', 'Find this channel’s top 10 videos and write the 8th one’s script'],
  },
  {
    name: 'Who answers', button: 'Choose',
    what: 'At the bottom of the menu. Trinity is the best choice, because only she can use your PC and apps. You can also pick another model, or change the AI she thinks with.',
  },
  {
    name: 'Settings', go: '/settings', button: 'Open settings',
    what: 'Colours, text size, sound and memory for this window. Her voice, speed and wake word are in the settings of Trinity live.',
  },
  {
    name: 'Activity log', go: '/logs', button: 'Open log',
    what: 'What happened in this chat window since you opened it. Useful when something goes wrong.',
  },
  {
    name: 'Agents and Data sources', go: '/agents', button: 'Open agents',
    what: 'For advanced use: helpers that work alone on a schedule, and searching your own mail or notes.',
    note: 'Searching your own data needs an extra part that isn’t installed on this PC. For everyday work use the Dashboard.',
  },
];

/** What each part of this window is for, in plain words. */
export function GetStartedPage() {
  const navigate = useNavigate();
  const choose = useAppStore((s) => s.setCommandPaletteOpen);
  const ask = (say: string) => {
    navigate('/');
    setTimeout(() => window.dispatchEvent(new CustomEvent('trinity-draft', { detail: say })), 150);
  };
  return (
    <div className="sh-guide">
      <h1>What you can do here</h1>
      <p>Press any example to put it in the chat box.</p>
      {PARTS.map((p) => (
        <section key={p.name}>
          <h2>{p.name}</h2>
          <div>
            <p>{p.what}</p>
            {p.note && <p className="sh-dim">{p.note}</p>}
            {p.say && <ul>{p.say.map((s) => <li key={s}><button className="sh-chip" onClick={() => ask(s)}>{s}</button></li>)}</ul>}
          </div>
          <button className="sh-btn" onClick={() => (p.go ? navigate(p.go) : choose(true))}>{p.button}</button>
        </section>
      ))}
    </div>
  );
}
