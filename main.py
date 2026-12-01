import argparse
import asyncio
import sys
from dataclasses import replace

from config import Settings
from core.agent import TournamentAgent
from core.browser import BrowserSession
from core.registration_engine import RegistrationEngine
from core.tournament_scanner import TournamentScanner
from database.db_manager import Database


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Scan FCM tournaments once and optionally "
            "register the current UID."
        )
    )

    parser.add_argument(
        "--start",
        type=int,
        help="First event ID (inclusive)",
    )
    parser.add_argument(
        "--end",
        type=int,
        help="Last event ID (inclusive)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        help="Delay between event detail requests (seconds)",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help=(
            "Use the existing persistent browser session "
            "without interactive login"
        ),
    )
    parser.add_argument(
        "--keep-browser-open",
        action="store_true",
    )
    parser.add_argument(
        "--register",
        action="store_true",
        help="Authorize registration for this one-shot run",
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Required together with --register",
    )
    parser.add_argument(
        "--login",
        action="store_true",
        help=(
            "Open visible Chromium to create/refresh "
            "the persistent login session"
        ),
    )

    return parser


async def run() -> None:
    parser = build_parser()
    args = parser.parse_args()

    settings = Settings.from_env()

    if args.confirm and not args.register:
        parser.error("--confirm requires --register")

    if args.register and not args.confirm:
        parser.error(
            "Registration requires both --register and --confirm"
        )

    if args.login and (
        args.register
        or args.confirm
        or args.keep_browser_open
    ):
        parser.error(
            "--login cannot be combined with "
            "--register/--confirm/--keep-browser-open"
        )

    # First-time login or session refresh.
    if args.login:
        async with BrowserSession(
            settings.browser_profile_dir,
            settings.base_url,
            headless=False,
        ) as browser:
            await browser.ensure_login()

        print("[LOGIN] Persistent browser profile saved.")
        return

    start_id = (
        settings.start_id
        if args.start is None
        else args.start
    )
    end_id = (
        settings.end_id
        if args.end is None
        else args.end
    )
    request_delay = (
        settings.request_delay_seconds
        if args.delay is None
        else args.delay
    )

    if start_id > end_id:
        parser.error(
            "--start must be less than or equal to --end"
        )

    if request_delay < 0:
        parser.error("--delay cannot be negative")

    if not settings.event_detail_endpoint_template:
        parser.error(
            "Set EVENT_DETAIL_ENDPOINT_TEMPLATE in .env"
        )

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

    async with BrowserSession(
        settings.browser_profile_dir,
        settings.base_url,
        headless=args.headless,
    ) as browser:

        if not args.headless and sys.stdin.isatty():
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

        agent = TournamentAgent(
            settings,
            database,
            scanner,
            registration_engine,
        )

        # One process invocation = one scan cycle.
        # No daemon and no periodic loop.
        result = await agent.run_scan_cycle(
            allow_registration=args.register
        )

        if result.stop_reason:
            print(
                f"[RUN] Stopped safely: {result.stop_reason}"
            )

        print(
            f"[RUN] Finished one cycle: "
            f"{len(result.scan_results)} scan result(s), "
            f"{len(result.registration_results)} "
            "registration attempt(s)."
        )

        if args.keep_browser_open:
            print("Browser is still open for inspection.")
            input(
                "Press Enter in this terminal to close "
                "the browser..."
            )


if __name__ == "__main__":
    asyncio.run(run())