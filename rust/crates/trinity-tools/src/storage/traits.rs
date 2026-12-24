//! MemoryBackend trait for all storage backends.

use trinity_core::{TrinityError, RetrievalResult};
use serde_json::Value;

pub trait MemoryBackend: Send + Sync {
    fn backend_id(&self) -> &str;
    fn store(
        &self,
        content: &str,
        source: &str,
        metadata: Option<&Value>,
    ) -> Result<String, TrinityError>;
    fn retrieve(
        &self,
        query: &str,
        top_k: usize,
    ) -> Result<Vec<RetrievalResult>, TrinityError>;
    fn delete(&self, doc_id: &str) -> Result<bool, TrinityError>;
    fn clear(&self) -> Result<(), TrinityError>;
    fn count(&self) -> Result<usize, TrinityError>;
}
