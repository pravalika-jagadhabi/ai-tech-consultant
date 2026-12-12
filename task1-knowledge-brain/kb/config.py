from __future__ import annotations
import os
from dataclasses import dataclass, field


def _f(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass
class Settings:
    db_path: str = field(default_factory=lambda: _f("KB_DB_PATH", "kb.sqlite3"))
    sitemap_url: str = field(default_factory=lambda: _f("KB_SITEMAP_URL", "https://support.brilliantdirectories.com/support/sitemap.xml"))
    user_agent: str = field(default_factory=lambda: _f("KB_USER_AGENT", "KnowledgeBrainBot/1.0 (+capstone; polite crawler)"))
    concurrency: int = field(default_factory=lambda: int(_f("KB_CONCURRENCY", "2")))
    delay_seconds: float = field(default_factory=lambda: float(_f("KB_DELAY_SECONDS", "1.0")))
    max_attempts: int = field(default_factory=lambda: int(_f("KB_MAX_ATTEMPTS", "3")))
    timeout: float = field(default_factory=lambda: float(_f("KB_TIMEOUT", "20")))
    max_images_per_article: int = field(default_factory=lambda: int(_f("KB_MAX_IMAGES", "6")))
    page_limit: int = field(default_factory=lambda: int(_f("KB_PAGE_LIMIT", "0")))  # 0 = all (use 10-20 for a first trial)
    api_key: str = field(default_factory=lambda: _f("KB_API_KEY", ""))  # empty = auth disabled (dev)
    use_fixtures: bool = field(default_factory=lambda: _f("KB_USE_FIXTURES", "0") == "1")
    fixtures_dir: str = field(default_factory=lambda: _f("KB_FIXTURES_DIR", "fixtures/helpcenter"))
    daily_refresh: bool = field(default_factory=lambda: _f("KB_DAILY_REFRESH", "0") == "1")
    # model routing: cheap model for vision/simple work, stronger model for answers. Override per env.
    model_fast: str = field(default_factory=lambda: _f("KB_MODEL_FAST", "claude-haiku-5-5"))
    model_smart: str = field(default_factory=lambda: _f("KB_MODEL_SMART", "claude-sonnet-5-5"))
    top_k: int = field(default_factory=lambda: int(_f("KB_TOP_K", "6")))
    min_coverage: float = field(default_factory=lambda: float(_f("KB_MIN_COVERAGE", "0.34")))
    escalation_log: str = field(default_factory=lambda: _f("KB_ESCALATION_EVAL_LOG", "evals/escalated_cases.jsonl"))
