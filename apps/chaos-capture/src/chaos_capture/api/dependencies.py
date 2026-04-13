from functools import lru_cache

from chaos_capture.settings import Settings
from chaos_capture.storage.sqlite import Database
from chaos_capture.transcription.whisper_runner import WhisperRunner


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


@lru_cache(maxsize=1)
def get_db() -> Database:
    return Database(get_settings().db_path)


@lru_cache(maxsize=1)
def get_whisper() -> WhisperRunner:
    """Lazily loaded Whisper model — loads on first audio request, stays in memory."""
    return WhisperRunner()


@lru_cache(maxsize=1)
def get_email_service():
    from chaos_capture.email.email_service import EmailService
    svc = EmailService(
        data_dir=get_settings().data_dir,
        db=get_db(),
    )
    svc.start()  # no-op if not configured
    return svc


@lru_cache(maxsize=1)
def get_folder_watcher():
    from chaos_capture.watcher.folder_watcher import FolderWatcher
    return FolderWatcher(
        db=get_db(),
        data_dir=get_settings().data_dir,
        whisper=get_whisper(),
    )
