"""Shared test setup: a throw-away database, and storage switched off unless a test turns it on."""
import pytest

import database
import storage


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    # Tests must never use the real keys loaded by setkey.bat (they would call the live services).
    for name in ("LLAMA_CLOUD_API_KEY", "LLAMAPARSE_TIER", "GEMINI_API_KEY", "PARALLEL_API_KEY", "AI_PROVIDER"):
        monkeypatch.delenv(name, raising=False)
    for name in ("S3_BUCKET", "S3_ENDPOINT_URL", "S3_REGION"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))   # never touch the real medlabel.db
    monkeypatch.delenv("MAX_UPLOAD_MB", raising=False)
    # Most tests upload fake bytes; test_upload_limits.py switches the first-bytes check back on.
    monkeypatch.setenv("UPLOAD_CHECK_CONTENT", "0")
    storage.reset_client()
    yield
    storage.reset_client()