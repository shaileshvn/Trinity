"""Data source connectors for Deep Research."""

from trinity.connectors._stubs import (
    Attachment,
    BaseConnector,
    Document,
    SyncStatus,
)
from trinity.connectors.store import KnowledgeStore

__all__ = ["Attachment", "BaseConnector", "Document", "KnowledgeStore", "SyncStatus"]

# Auto-register built-in connectors
import trinity.connectors.obsidian  # noqa: F401

try:
    import trinity.connectors.gmail  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.gmail_imap  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.gdrive  # noqa: F401
except ImportError:
    pass  # httpx may not be installed

try:
    import trinity.connectors.notion  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.granola  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.gcontacts  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.imessage  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.apple_notes  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.apple_music  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.apple_contacts  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.apple_calendar  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.slack_connector  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.outlook  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.imap  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.gcalendar  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.dropbox  # noqa: F401
except ImportError:
    pass  # httpx may not be installed

try:
    import trinity.connectors.whatsapp  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.oura  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.apple_health  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.strava  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.spotify  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.google_tasks  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.weather  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.github_notifications  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.hackernews  # noqa: F401
except ImportError:
    pass

try:
    import trinity.connectors.news_rss  # noqa: F401
except ImportError:
    pass
