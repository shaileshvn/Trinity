import { useState } from 'react';
import { useLocation, useNavigate } from 'react-router';
import {
  AudioLines, Bot, ChevronsUpDown, Database, HelpCircle, LayoutDashboard, Loader2, MessageSquare, Moon, PanelLeft,
  PanelLeftClose, Plus, ScrollText, Search, Settings, Sun,
} from 'lucide-react';
import { ConversationList } from './ConversationList';
import { useAppStore } from '../../lib/store';
import { TRINITY, modelName } from '../../lib/models';

const MAIN = [
  { path: '/', icon: MessageSquare, label: 'Chat' },
  { path: '/trinity', icon: AudioLines, label: 'Trinity live' },
  { path: '/dashboard', icon: LayoutDashboard, label: 'Dashboard' },
];
const MORE = [
  { path: '/agents', icon: Bot, label: 'Agents' },
  { path: '/data-sources', icon: Database, label: 'Data sources' },
  { path: '/logs', icon: ScrollText, label: 'Activity log' },
  { path: '/settings', icon: Settings, label: 'Settings' },
  { path: '/get-started', icon: HelpCircle, label: 'What can I do here?' },
];

export function Sidebar() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [searchQuery, setSearchQuery] = useState('');
  const sidebarOpen = useAppStore((s) => s.sidebarOpen);
  const toggleSidebar = useAppStore((s) => s.toggleSidebar);
  const createConversation = useAppStore((s) => s.createConversation);
  const selectedModel = useAppStore((s) => s.selectedModel);
  const setCommandPaletteOpen = useAppStore((s) => s.setCommandPaletteOpen);
  const modelLoading = useAppStore((s) => s.modelLoading);
  const theme = useAppStore((s) => s.settings.theme);
  const updateSettings = useAppStore((s) => s.updateSettings);
  const messages = useAppStore((s) => s.messages);
  const light = theme === 'light';

  const newChat = () => {
    if (messages.length) createConversation(selectedModel); // an empty one is new already
    navigate('/');
  };
  const link = (item: (typeof MAIN)[number]) => (
    <button key={item.path} className="sh-link" aria-current={pathname === item.path ? 'page' : undefined} onClick={() => navigate(item.path)}>
      <item.icon size={18} /> {item.label}
    </button>
  );

  return (
    <>
      {!sidebarOpen && (
        <button className="sh-icon sh-reopen" onClick={toggleSidebar} aria-label="Show menu" title="Show menu"><PanelLeft size={18} /></button>
      )}
      <aside className="sh-side" data-open={sidebarOpen} inert={!sidebarOpen}>
        <div>
          <header>
            <b>Trinity</b>
            <button className="sh-icon" onClick={() => updateSettings({ theme: light ? 'dark' : 'light' })} aria-label={light ? 'Dark colours' : 'Light colours'} title={light ? 'Dark colours' : 'Light colours'}>
              {light ? <Moon size={17} /> : <Sun size={17} />}
            </button>
            <button className="sh-icon" onClick={toggleSidebar} aria-label="Hide menu" title="Hide menu"><PanelLeftClose size={18} /></button>
          </header>

          <nav aria-label="Main">{MAIN.map(link)}</nav>

          <div className="sh-chats">
            <button className="sh-new" onClick={newChat}><Plus size={17} /> New chat</button>
            <label className="sh-find">
              <Search size={15} aria-hidden /><span className="sr-only">Search chats</span>
              <input id="find-chat" value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)} placeholder="Search chats" autoComplete="off" />
            </label>
            <div className="sh-list"><ConversationList searchQuery={searchQuery} /></div>
          </div>

          <nav aria-label="More" className="sh-more">{MORE.map(link)}</nav>

          <button className="sh-who" onClick={() => setCommandPaletteOpen(true)} title="Choose who answers in the chat (Ctrl+K)">
            {modelLoading ? <Loader2 size={18} className="animate-spin" /> : <i aria-hidden />}
            <span><small>Answering now</small>{modelLoading ? 'Checking it' : modelName(selectedModel || TRINITY)}</span>
            <ChevronsUpDown size={16} aria-hidden />
          </button>
        </div>
      </aside>
    </>
  );
}
