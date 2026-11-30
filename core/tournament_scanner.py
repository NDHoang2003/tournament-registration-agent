from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass
class ScanResult:
    event_id: int
    status: str
    http_status: int | None = None
    event_name: str | None = None
    registration_end_at: str | None = None
    event_start_at: str | None = None
    event_status_code: int | str | None = None
    current_uid_registered: bool | None = None
    note: str | None = None
    scanned_at_utc: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class TournamentScanner:
    """Read-only GET scanner for tournament event details."""

    ALLOWED_EVENT_STATUS = 4

    def __init__(
        self,
        page: Any,
        endpoint_template: str,
        current_uid: str,
        timeout_ms: int = 15000,
    ) -> None:
        self.page = page
        self.template = endpoint_template
        self.uid = str(current_uid)
        self.timeout_ms = timeout_ms

    @staticmethod
    def _to_int(value: Any) -> int | None:
        if isinstance(value, bool):
            return None
        try:
            return int(value)
        except (TypeError, ValueError, OverflowError):
            return None

    async def scan(self, event_id: int) -> ScanResult:
        stamp = datetime.now(timezone.utc).isoformat()

        try:
            path = self.template.format(event_id=event_id)
            result = await self.page.evaluate(
                """async ({path, timeoutMs}) => {
                    const controller = new AbortController();
                    const timer = setTimeout(() => controller.abort(), timeoutMs);
                    try {
                        const response = await fetch(path, {
                            method: 'GET',
                            credentials: 'include',
                            headers: { 'Accept': 'application/json' },
                            signal: controller.signal
                        });
                        const text = await response.text();
                        let body = null;
                        try {
                            body = text ? JSON.parse(text) : null;
                        } catch (_) {
                            body = null;
                        }
                        return { status: response.status, body };
                    } finally {
                        clearTimeout(timer);
                    }
                }""",
                {"path": path, "timeoutMs": self.timeout_ms},
            )
        except Exception as exc:
            return ScanResult(
                event_id=event_id,
                status="ERROR",
                note=f"{type(exc).__name__}: {str(exc)[:300]}",
                scanned_at_utc=stamp,
            )

        if not isinstance(result, dict):
            return ScanResult(
                event_id=event_id,
                status="NO_DATA",
                note="Invalid browser fetch result",
                scanned_at_utc=stamp,
            )

        http_status = self._to_int(result.get("status"))
        body = result.get("body")

        if not isinstance(body, dict):
            return ScanResult(
                event_id=event_id,
                status="NO_DATA",
                http_status=http_status,
                note="Response body is not a JSON object",
                scanned_at_utc=stamp,
            )

        if http_status == 404 or body.get("message") == "EventNotFound":
            return ScanResult(
                event_id=event_id,
                status="NOT_FOUND",
                http_status=http_status,
                note="EventNotFound",
                scanned_at_utc=stamp,
            )

        if http_status != 200:
            return ScanResult(
                event_id=event_id,
                status="ERROR",
                http_status=http_status,
                note="Unexpected HTTP status",
                scanned_at_utc=stamp,
            )

        event = body.get("event")
        if not isinstance(event, dict):
            return ScanResult(
                event_id=event_id,
                status="NO_DATA",
                http_status=http_status,
                note="Missing or invalid event object",
                scanned_at_utc=stamp,
            )

        response_event_id = self._to_int(event.get("id"))
        requested_event_id = self._to_int(event_id)
        if response_event_id is None or requested_event_id is None:
            return ScanResult(
                event_id=event_id,
                status="NO_DATA",
                http_status=http_status,
                event_name=event.get("name") if isinstance(event.get("name"), str) else None,
                note="Event ID is missing or invalid",
                scanned_at_utc=stamp,
            )

        if response_event_id != requested_event_id:
            return ScanResult(
                event_id=event_id,
                status="ERROR",
                http_status=http_status,
                event_name=event.get("name") if isinstance(event.get("name"), str) else None,
                note="Response event ID mismatch",
                scanned_at_utc=stamp,
            )

        player_infos = body.get("eventPlayerInfos", [])
        if player_infos is None:
            player_infos = []
        if not isinstance(player_infos, list):
            return ScanResult(
                event_id=event_id,
                status="NO_DATA",
                http_status=http_status,
                event_name=event.get("name") if isinstance(event.get("name"), str) else None,
                note="eventPlayerInfos is not a list; registration state is unknown",
                scanned_at_utc=stamp,
            )

        active = False
        inactive = False
        for item in player_infos:
            if not isinstance(item, dict):
                continue
            player = item.get("eventPlayer")
            if not isinstance(player, dict):
                continue
            if str(player.get("uid", "")) == self.uid:
                if player.get("isActive") is True:
                    active = True
                else:
                    inactive = True

        raw_status = event.get("status")
        event_status = self._to_int(raw_status)
        deadline = event.get("registrationEndAt")
        event_name = event.get("name") if isinstance(event.get("name"), str) else None
        event_start = event.get("eventStartAt") if isinstance(event.get("eventStartAt"), str) else None
        deadline_text = deadline if isinstance(deadline, str) else None

        if active:
            status = "REGISTERED"
            note = "Current UID has active eventPlayer record"
        elif inactive:
            status = "INACTIVE_RECORD"
            note = "UID record is inactive; manual review recommended"
        elif event_status != self.ALLOWED_EVENT_STATUS:
            status = "NOT_ALLOWED_STATUS"
            note = (
                f"Event status {raw_status!r} is not the observed allowed status "
                f"({self.ALLOWED_EVENT_STATUS})"
            )
        elif not deadline_text:
            status = "UNKNOWN_DEADLINE"
            note = "registrationEndAt missing or invalid"
        else:
            try:
                deadline_dt = datetime.fromisoformat(deadline_text.replace("Z", "+00:00"))
                if deadline_dt.tzinfo is None:
                    deadline_dt = deadline_dt.replace(tzinfo=timezone.utc)
                if datetime.now(timezone.utc) <= deadline_dt:
                    status = "OPEN"
                    note = "Allowed event status and registration deadline has not passed"
                else:
                    status = "CLOSED"
                    note = "Registration deadline has passed"
            except (ValueError, TypeError, OverflowError):
                status = "UNKNOWN_DEADLINE"
                note = "Invalid registrationEndAt"

        return ScanResult(
            event_id=event_id,
            status=status,
            http_status=http_status,
            event_name=event_name,
            registration_end_at=deadline_text,
            event_start_at=event_start,
            event_status_code=raw_status if isinstance(raw_status, (int, str)) else None,
            current_uid_registered=active,
            note=note,
            scanned_at_utc=stamp,
        )
