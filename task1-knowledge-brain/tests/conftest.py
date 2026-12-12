import os, shutil, sys
import pytest
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.pop("ANTHROPIC_API_KEY", None)
from kb.config import Settings
from kb.service import BrainService

SRC = os.path.join(os.path.dirname(os.path.dirname(__file__)), "fixtures", "helpcenter")


@pytest.fixture
def svc(tmp_path):
    root = tmp_path / "hc"
    shutil.copytree(SRC, root)
    cfg = Settings(db_path=str(tmp_path / "kb.sqlite3"), sitemap_url="https://demo-help.example.com/sitemap.xml",
                   use_fixtures=True, fixtures_dir=str(root), delay_seconds=0, escalation_log=str(tmp_path / "esc.jsonl"))
    s = BrainService(cfg)
    s.root = root
    return s
