import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from core.registration_engine import (
    RegistrationEngine,
    RegistrationResult,
)
from core.tournament_scanner import (
    ScanResult,
    TournamentScanner,
)
from reports.exporter import export_xlsx


STOP_STATUSES = {"AUTH_REQUIRED", "RATE_LIMITED"}
STOP_HTTP_CODES = {401, 403, 429}


@dataclass
class CycleResult:
    scan_results: list[ScanResult] = field(default_factory=list)
    registration_results: list[RegistrationResult] = field(
        default_factory=list
    )
    stop_reason: str | None = None

    @property
    def should_stop(self) -> bool:
        return self.stop_reason is not None


class TournamentAgent:
    """Runs exactly one bounded scan cycle."""

    def __init__(
        self,
        settings: Any,
        database: Any,
        scanner: TournamentScanner,
        registration_engine: RegistrationEngine | None = None,
        exporter: Callable[..., None] = export_xlsx,
    ) -> None:
        self.settings = settings
        self.database = database
        self.scanner = scanner
        self.registration_engine = registration_engine
        self.exporter = exporter

    @staticmethod
    def _replace_cycle_scan(
        cycle: CycleResult,
        result: ScanResult,
    ) -> None:
        for index, existing in enumerate(cycle.scan_results):
            if existing.event_id == result.event_id:
                cycle.scan_results[index] = result
                return

    def _export(self, scan_results: list[ScanResult]) -> None:
        report_path = (
            Path(self.settings.report_dir)
            / "tournament_scan.xlsx"
        )

        self.exporter(
            scan_results,
            report_path,
            self.database.list_registration_results(),
        )

    async def run_scan_cycle(
        self,
        allow_registration: bool = False,
    ) -> CycleResult:
        cycle = CycleResult()

        start_id = self.settings.start_id
        end_id = self.settings.end_id
        delay = self.settings.request_delay_seconds
        total = end_id - start_id + 1

        try:
            # Scan the configured event ID range exactly once.
            for index, event_id in enumerate(
                range(start_id, end_id + 1),
                start=1,
            ):
                result = await self.scanner.scan(event_id)

                cycle.scan_results.append(result)
                self.database.upsert_scan_result(result)

                print(
                    f"[SCAN {index}/{total}] "
                    f"{event_id}: {result.status} — "
                    f"{result.event_name or '-'}"
                )

                if result.status in STOP_STATUSES:
                    cycle.stop_reason = result.status
                    break

                if index < total and delay > 0:
                    await asyncio.sleep(delay)

            # Default mode: scan-only.
            if cycle.should_stop or not allow_registration:
                return cycle

            if self.registration_engine is None:
                cycle.stop_reason = (
                    "REGISTRATION_ENGINE_NOT_CONFIGURED"
                )
                return cycle

            eligible = [
                item
                for item in cycle.scan_results
                if (
                    item.status == "OPEN"
                    and item.current_uid_registered is False
                )
            ]

            print(
                f"[AGENT] Registration candidates: "
                f"{len(eligible)}"
            )

            for index, candidate in enumerate(
                eligible,
                start=1,
            ):
                # Never retry a previous registration attempt.
                previous = self.database.get_registration_result(
                    candidate.event_id
                )

                if previous is not None:
                    print(
                        f"[SKIP {candidate.event_id}] "
                        "Previous registration attempt exists"
                    )
                    continue

                # Fresh GET immediately before POST.
                latest = await self.scanner.scan(
                    candidate.event_id
                )

                self.database.upsert_scan_result(latest)
                self._replace_cycle_scan(cycle, latest)

                if latest.status in STOP_STATUSES:
                    cycle.stop_reason = latest.status
                    break

                if (
                    latest.status != "OPEN"
                    or latest.current_uid_registered is not False
                ):
                    print(
                        f"[SKIP {candidate.event_id}] "
                        f"Fresh check: {latest.status}"
                    )
                    continue

                registration = (
                    await self.registration_engine.register(
                        candidate.event_id
                    )
                )

                # Persist immediately, including uncertain outcomes.
                self.database.upsert_registration_result(
                    registration
                )
                cycle.registration_results.append(registration)

                if registration.http_status in STOP_HTTP_CODES:
                    cycle.stop_reason = (
                        f"HTTP_{registration.http_status}"
                    )
                    break

                if (
                    registration.registration_status
                    == "REQUEST_ERROR"
                ):
                    cycle.stop_reason = (
                        "REGISTRATION_REQUEST_UNCERTAIN"
                    )
                    break

                if (
                    registration.registration_status
                    == "REGISTERED_RESPONSE_OK"
                ):
                    verification = await self.scanner.scan(
                        candidate.event_id
                    )

                    self.database.upsert_scan_result(
                        verification
                    )
                    self._replace_cycle_scan(
                        cycle,
                        verification,
                    )

                    if verification.status == "REGISTERED":
                        registration.verified_by_detail = True
                        registration.registration_status = (
                            "REGISTERED"
                        )
                        registration.note = (
                            "POST response matched; GET detail "
                            "confirms active current UID"
                        )
                    else:
                        registration.verified_by_detail = False
                        registration.registration_status = (
                            "VERIFY_PENDING"
                        )
                        registration.note = (
                            "POST response matched but GET detail "
                            f"returned {verification.status}"
                        )

                    self.database.upsert_registration_result(
                        registration
                    )

                    if verification.status in STOP_STATUSES:
                        cycle.stop_reason = verification.status
                        break

                print(
                    f"[REGISTER {index}/{len(eligible)}] "
                    f"{registration.event_id}: "
                    f"{registration.registration_status} "
                    f"(HTTP {registration.http_status})"
                )

                registration_delay = (
                    self.settings.registration_delay_seconds
                )

                if registration_delay > 0:
                    await asyncio.sleep(registration_delay)

            return cycle

        finally:
            # Export even if authentication or rate limiting stops
            # the scan before the configured range is completed.
            self._export(cycle.scan_results)