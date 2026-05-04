"""Embeddings service with sentence-transformers and safe fallback."""
import hashlib
import logging
from typing import List

try:
    from sentence_transformers import SentenceTransformer
except ImportError:  # pragma: no cover - environment-specific dependency
    SentenceTransformer = None  # type: ignore[assignment]

from app.core.config import settings

logger = logging.getLogger(__name__)


class EmbeddingsService:
    """Generate embeddings using local sentence-transformers.

    Falls back to a deterministic hash vector when the optional dependency
    is not installed, so the app can still boot in lightweight environments.
    """

    def __init__(self):
        """Load the embedding model."""
        self.model = None
        self._use_fallback = SentenceTransformer is None
        self._model_ready = False
        self._is_loading = False

        if self._use_fallback:
            logger.warning(
                "sentence-transformers not installed; using deterministic fallback embeddings"
            )
            return

        # Start loading in background immediately
        self._start_background_load()

    def _start_background_load(self):
        """Start loading the model in a background thread."""
        if self._is_loading or self._model_ready:
            return
        
        import threading
        self._is_loading = True
        
        def load():
            try:
                logger.info("Background loading embeddings model: %s", settings.embeddings_model_name)
                # This call can block/download
                model = SentenceTransformer(
                    settings.embeddings_model_name,
                    cache_folder=settings.embeddings_cache_dir,
                )
                self.model = model
                self._model_ready = True
                logger.info("Embeddings model loaded successfully in background.")
            except Exception as e:
                logger.error("Failed to load embeddings model in background: %s", e)
                self._use_fallback = True
            finally:
                self._is_loading = False

        thread = threading.Thread(target=load, daemon=True)
        thread.start()

    def _ensure_model(self):
        """Check if model is ready, trigger load if not."""
        if self._use_fallback or self._model_ready:
            return
        
        if not self._is_loading:
            self._start_background_load()

    @staticmethod
    def _fallback_embed(text: str) -> List[float]:
        """Create a deterministic pseudo-embedding from a text hash."""
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        # Convert bytes into normalized floats in [-1, 1].
        return [((b / 255.0) * 2.0) - 1.0 for b in digest]

    def embed_text(self, text: str) -> List[float]:
        """Generate embedding for a single text."""
        # Use fallback immediately if model isn't ready yet
        if not self._model_ready:
            if not self._use_fallback and not self._is_loading:
                self._start_background_load()
            return self._fallback_embed(text)

        try:
            # Model is ready, use it
            embedding = self.model.encode(text, convert_to_numpy=False)
            return embedding.tolist()
        except Exception as e:
            logger.error("Failed to embed text: %s", e)
            return self._fallback_embed(text)

    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings for multiple texts (batch)."""
        if self._use_fallback:
            return [self._fallback_embed(text) for text in texts]
        try:
            embeddings = self.model.encode(texts, convert_to_numpy=False)
            return [emb.tolist() for emb in embeddings]
        except Exception as e:
            logger.error("Failed to embed texts: %s", e)
            raise


# Global instance (lazy loaded)
_embeddings_service: EmbeddingsService | None = None


def get_embeddings_service() -> EmbeddingsService:
    """Get or create global embeddings service instance."""
    global _embeddings_service
    if _embeddings_service is None:
        _embeddings_service = EmbeddingsService()
    return _embeddings_service
