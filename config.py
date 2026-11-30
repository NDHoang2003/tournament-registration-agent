import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    base_url: str
    event_detail_endpoint_template: str
    registration_endpoint: str
    current_uid: str
    start_id: int
    end_id: int
    request_delay_seconds: float
    registration_delay_seconds: float
    request_timeout_ms: int
    browser_profile_dir: str
    database_path: str
    report_dir: str
    scan_interval_seconds: int
    auto_register_enabled: bool
    auto_register_confirmation: str

    @classmethod
    def from_env(cls) -> "Settings":
        project_dir = Path(__file__).resolve().parent
        load_dotenv(project_dir / ".env")

        return cls(
            base_url=os.getenv("BASE_URL", "https://giaidau.fcmobile.garena.vn").rstrip("/"),
            event_detail_endpoint_template=os.getenv("EVENT_DETAIL_ENDPOINT_TEMPLATE", "").strip(),
            registration_endpoint=os.getenv("REGISTRATION_ENDPOINT", "/api/app/event/register").strip(),
            current_uid=os.getenv("CURRENT_UID", "").strip(),
            start_id=int(os.getenv("START_ID", "7335")),
            end_id=int(os.getenv("END_ID", "8406")),
            request_delay_seconds=float(os.getenv("REQUEST_DELAY_SECONDS", "2")),
            registration_delay_seconds=float(os.getenv("REGISTRATION_DELAY_SECONDS", "3")),
            request_timeout_ms=int(os.getenv("REQUEST_TIMEOUT_MS", "15000")),
            browser_profile_dir=os.getenv("BROWSER_PROFILE_DIR", "browser-profile"),
            database_path=os.getenv("DATABASE_PATH", "data/tournaments.sqlite3"),
            report_dir=os.getenv("REPORT_DIR", "reports"),
            scan_interval_seconds=max(60, int(os.getenv("SCAN_INTERVAL_SECONDS", "300"))),
            auto_register_enabled=os.getenv("AUTO_REGISTER_ENABLED", "false").strip().lower() == "true",
            auto_register_confirmation=os.getenv("AUTO_REGISTER_CONFIRMATION", "").strip(),
        )

    @property
    def daemon_registration_authorized(self) -> bool:
        return (
            self.auto_register_enabled
            and self.auto_register_confirmation == "I_UNDERSTAND"
        )
