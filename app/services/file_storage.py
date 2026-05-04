"""File storage service for product images."""
import logging
import os
import shutil
from pathlib import Path
from typing import Optional

from app.core.config import settings

logger = logging.getLogger(__name__)


class FileStorageService:
    """Local file storage for images."""

    def __init__(self):
        """Initialize file storage."""
        self.base_path = Path(settings.file_storage_path)
        self.base_path.mkdir(parents=True, exist_ok=True)
        logger.info("File storage initialized at: %s", self.base_path)

    def save_file(self, file_path: str, destination_filename: str) -> Optional[str]:
        """Save a file to storage and return the stored path."""
        try:
            source = Path(file_path)
            if not source.exists():
                logger.error("Source file not found: %s", file_path)
                return None

            dest = self.base_path / destination_filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest)

            logger.info("Saved file to: %s", dest)
            return f"/static/images/{destination_filename}"
        except Exception as e:
            logger.error("Failed to save file: %s", e)
            return None

    def delete_file(self, relative_path: str) -> bool:
        """Delete a file from storage."""
        try:
            # Remove leading /static/images/ if present
            if relative_path.startswith("/static/images/"):
                relative_path = relative_path.replace("/static/images/", "")

            file_path = self.base_path / relative_path
            if file_path.exists():
                file_path.unlink()
                logger.info("Deleted file: %s", file_path)
                return True
            return False
        except Exception as e:
            logger.error("Failed to delete file: %s", e)
            return False


# Global instance
_file_storage: Optional[FileStorageService] = None


def get_file_storage() -> FileStorageService:
    """Get or create global file storage instance."""
    global _file_storage
    if _file_storage is None:
        _file_storage = FileStorageService()
    return _file_storage
