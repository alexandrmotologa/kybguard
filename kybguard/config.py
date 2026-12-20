"""Configuration constants and environment settings for kybguard."""

from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal

from dotenv import load_dotenv

load_dotenv()

UBO_THRESHOLD_PCT = Decimal("25.0000")
UBO_THRESHOLD_BPS = 2500
OWNERSHIP_CAP_PCT = Decimal("100.0000")
MAX_GRAPH_EDGES = 60
MAX_GRAPH_DEPTH = 16
MAX_DIRECTORS = 20

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_UPLOAD_CHARS = 25_000

SANCTIONS_HIT_THRESHOLD = 0.86
SANCTIONS_FUZZY_THRESHOLD = 0.72
LEGAL_NAME_MISMATCH_THRESHOLD = 0.85
ADDRESS_DRIFT_THRESHOLD = 0.45

EMBEDDING_DIM = 384

GLOBAL_WATCHLIST_WORKSPACE = "__global__"

# EU/FATF enhanced-due-diligence high-risk jurisdiction ISO-2 codes (illustrative AML screening list)
HIGH_RISK_JURISDICTIONS: frozenset[str] = frozenset(
    {"AF", "KP", "IR", "MM", "SY", "YE", "VG", "KY", "PA", "BZ", "VU", "SC"}
)

WORKSPACE_ID_PATTERN = r"^[a-zA-Z0-9_-]{3,64}$"


@dataclass(frozen=True)
class Settings:
    supabase_url: str
    supabase_service_role_key: str
    sqlite_path: str
    webhook_secret: str
    allow_http_webhook: bool
    gemini_api_key: str
    gemini_model: str
    openai_api_key: str
    openai_model: str
    rate_limit_per_min: int
    default_workspace: str
    cors_origins: tuple[str, ...]

    @property
    def uses_supabase(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_role_key)


def get_settings() -> Settings:
    raw_origins = os.getenv("KYBGUARD_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    origins = tuple(item.strip() for item in raw_origins.split(",") if item.strip())
    default_sqlite = "/tmp/kybguard.db" if os.getenv("VERCEL") == "1" else "./data/kybguard.db"
    return Settings(
        supabase_url=os.getenv("SUPABASE_URL", "").strip().rstrip("/"),
        supabase_service_role_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip(),
        sqlite_path=os.getenv("KYBGUARD_SQLITE_PATH", default_sqlite).strip() or default_sqlite,
        webhook_secret=os.getenv("KYBGUARD_WEBHOOK_SECRET", "").strip(),
        allow_http_webhook=os.getenv("KYBGUARD_ALLOW_HTTP_WEBHOOK", "false").lower() == "true",
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash",
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini",
        rate_limit_per_min=max(5, min(600, int(os.getenv("KYBGUARD_RATE_LIMIT_PER_MIN", "60")))),
        default_workspace=os.getenv("KYBGUARD_DEFAULT_WORKSPACE", "eu-demo-desk").strip() or "eu-demo-desk",
        cors_origins=origins,
    )
