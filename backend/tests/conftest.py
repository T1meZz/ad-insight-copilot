import os
import tempfile
from pathlib import Path

# Must be set before app modules are imported: the engine is built at import time.
_TMP = Path(tempfile.mkdtemp(prefix="adinsight-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP / 'test.db'}"
os.environ["CHROMA_DIR"] = str(_TMP / "chroma")
os.environ["ENVIRONMENT"] = "test"
os.environ["LLM_PROVIDER"] = "mock"
os.environ["EMBEDDING_PROVIDER"] = "hash"  # fast, no model download; retrieval quality is measured separately
os.environ["CONNECTOR_BACKOFF_S"] = "0"
os.environ.pop("LLM_API_KEY", None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402


@pytest.fixture()
def client():
    with TestClient(create_app()) as c:
        yield c
