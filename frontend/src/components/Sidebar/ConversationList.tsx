import { Trash2 } from 'lucide-react';
import { useNavigate } from 'react-router';
import { useAppStore } from '../../lib/store';

interface Props {
  searchQuery: string;
}

function formatRelativeTime(timestamp: number): string {
  const diff = Date.now() - timestamp;
  const minutes = Math.floor(diff / 60000);
  if (minutes < 1) return 'Just now';
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 7) return `${days}d ago`;
  return new Date(timestamp).toLocaleDateString();
}

export function ConversationList({ searchQuery }: Props) {
  const navigate = useNavigate();
  const conversations = useAppStore((s) => s.conversations);
  const activeId = useAppStore((s) => s.activeId);
  const streamingConversationId = useAppStore((s) =>
    s.streamState.isStreaming ? s.streamState.conversationId : null,
  );
  const selectConversation = useAppStore((s) => s.selectConversation);
  const deleteConversation = useAppStore((s) => s.deleteConversation);

  const filtered = searchQuery
    ? conversations.filter((c) =>
        c.title.toLowerCase().includes(searchQuery.toLowerCase()),
      )
    : conversations;

  if (filtered.length === 0) return <p>{searchQuery ? 'No chat with that name' : 'Your chats will be here'}</p>;

  return (
    <ul>
      {filtered.map((conv) => {
        const streaming = conv.id === streamingConversationId;
        return (
          <li key={conv.id} data-on={conv.id === activeId}>
            <button onClick={() => { selectConversation(conv.id); navigate('/'); }}>
              <b>{conv.title}</b><span>{formatRelativeTime(conv.updatedAt)}</span>
            </button>
            <button className="sh-icon" onClick={() => deleteConversation(conv.id)} disabled={streaming}
              aria-label={`Delete ${conv.title}`} title={streaming ? 'She is still answering in this chat' : 'Delete chat'}>
              <Trash2 size={15} />
            </button>
          </li>
        );
      })}
    </ul>
  );
}
