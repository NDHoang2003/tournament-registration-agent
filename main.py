import argparse
import asyncio
from dataclasses import replace

from config import Settings
from core.agent import TournamentAgent, run_daemon
from core.browser import BrowserSession
from core.registration_engine import RegistrationEngine
from core.tournament_scanner import TournamentScanner
from database.db_manager import Database


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scan FCM tournaments and optionally register the current UID."
    )
    parser.add_argument("--start", type=int)
    parser.add_argument("--end", type=int)
    parser.add_argument("--delay", type=float)
    parser.add_argument("--headless", action="store_true", help="Use an existing browser session without interactive login")
    parser.add_argument("--keep-browser-open", action="store_true")
    parser.add_argument("--register", action="store_true", help="Authorize registration for this one-shot run")
    parser.add_argument("--confirm", action="store_true", help="Required together with --register")
    parser.add_argument("--login", action="store_true", help="Open visible Chromium to create/refresh the persistent login session")
    parser.add_argument("--daemon", action="store_true", help="Run repeated periodic scan cycles")
    return parser


async def run() -> None:
    parser = build_parser()
    args = parser.parse_args()
    settings = Settings.from_env()

    start_id = settings.start_id if args.start is None else args.start
    end_id = settings.end_id if args.end is None else args.end
    request_delay = settings.request_delay_seconds if args.delay is None else args.delay
    if start_id > end_id:
        parser.error("--start must be less than or equal to --end")
    if request_delay < 0:
        parser.error("--delay cannot be negative")

    if args.confirm and not args.register:
        parser.error("--confirm requires --register")
    if args.register and not args.confirm:
        parser.error("Registration requires both --register and --confirm")
    if args.login and (args.daemon or args.register or args.confirm):
        parser.error("--login cannot be combined with --daemon/--register/--confirm")
    if args.daemon and (args.register or args.confirm):
        parser.error("Daemon registration is controlled only by the explicit .env opt-in settings")
    if args.keep_browser_open and args.daemon:
        parser.error("--keep-browser-open is not available in daemon mode")

    if args.login:
        async with BrowserSession(settings.browser_profile_dir, settings.base_url, headless=False) as browser:
            await browser.ensure_login()
        print("[LOGIN] Persistent browser profile saved.")
        return

    if not settings.event_detail_endpoint_template:
        parser.error("Set EVENT_DETAIL_ENDPOINT_TEMPLATE in .env")
    if not settings.current_uid:
        parser.error("Set CURRENT_UID in .env")

    settings = replace(
        settings,
        start_id=start_id,
        end_id=end_id,
        request_delay_seconds=request_delay,
    )

    database = Database(settings.database_path)
    database.initialize()

    # The daemon uses the saved persistent profile and does not prompt in Terminal.
    # Registration stays disabled unless both environment opt-ins match exactly.
    headless = True if args.daemon else args.headless
    async with BrowserSession(settings.browser_profile_dir, settings.base_url, headless=headless) as browser:
        if not args.daemon and not args.headless:
            await browser.ensure_login()

        scanner = TournamentScanner(
            browser.page,
            settings.event_detail_endpoint_template,
            settings.current_uid,
            settings.request_timeout_ms,
        )
        registration_engine = RegistrationEngine(
            browser.page,
            settings.registration_endpoint,
            settings.current_uid,
            settings.request_timeout_ms,
        )
        agent = TournamentAgent(settings, database, scanner, registration_engine)

        if args.daemon:
            allow_registration = settings.daemon_registration_authorized
            if settings.auto_register_enabled and not allow_registration:
                print("[DAEMON] AUTO_REGISTER_ENABLED ignored: confirmation token is missing or invalid. Scan-only mode.")
            mode = "AUTO-REGISTER ENABLED" if allow_registration else "SCAN-ONLY"
            print(f"[DAEMON] Mode: {mode}; interval={settings.scan_interval_seconds}s")
            await run_daemon(agent, settings.scan_interval_seconds, allow_registration)
        else:
            result = await agent.run_scan_cycle(allow_registration=args.register)
            if result.stop_reason:
                print(f"[RUN] Stopped safely: {result.stop_reason}")
            if args.keep_browser_open:
                print("Browser is still open for inspection.")
                input("Press Enter in this terminal to close the browser...")


if __name__ == "__main__":
    asyncio.run(run())
