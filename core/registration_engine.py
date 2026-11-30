from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass
class RegistrationResult:
    event_id: int
    registration_status: str
    http_status: int | None = None
    response_event_player_id: int | None = None
    response_uid: str | None = None
    verified_by_detail: bool | None = None
    note: str | None = None
    registered_at_utc: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class RegistrationEngine:
    """Submits one explicitly authorized event registration at a time."""

    def __init__(self, page: Any, endpoint: str, current_uid: str, timeout_ms: int = 15000) -> None:
        self.page = page
        self.endpoint = endpoint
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

    async def register(self, event_id: int) -> RegistrationResult:
        stamp = datetime.now(timezone.utc).isoformat()
        print(f"[REGISTRATION] Submitting event ID {event_id}")

        try:
            result = await self.page.evaluate(
                """async ({endpoint, eventId, timeoutMs}) => {
                    const controller = new AbortController();
                    const timer = setTimeout(() => controller.abort(), timeoutMs);
                    try {
                        const response = await fetch(endpoint, {
                            method: 'POST',
                            credentials: 'include',
                            headers: {
                                'Accept': 'application/json',
                                'Content-Type': 'application/json'
                            },
                            body: JSON.stringify({ eventId }),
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
                {
                    "endpoint": self.endpoint,
                    "eventId": int(event_id),
                    "timeoutMs": self.timeout_ms,
                },
            )
        except Exception as exc:
            note = f"{type(exc).__name__}: {str(exc)[:300]}"
            print(f"[REGISTRATION] Request failed: {type(exc).__name__}")
            return RegistrationResult(
                event_id=event_id,
                registration_status="REQUEST_ERROR",
                note=note,
                registered_at_utc=stamp,
            )

        if not isinstance(result, dict):
            return RegistrationResult(
                event_id=event_id,
                registration_status="INVALID_RESPONSE",
                note="Browser returned an invalid response envelope",
                registered_at_utc=stamp,
            )

        http_status = self._to_int(result.get("status"))
        body = result.get("body")
        print(f"[REGISTRATION] HTTP status: {http_status}")

        if not isinstance(body, dict):
            return RegistrationResult(
                event_id=event_id,
                registration_status=("HTTP_ERROR" if http_status and http_status != 200 else "INVALID_RESPONSE"),
                http_status=http_status,
                verified_by_detail=False,
                note="Response body is not a JSON object",
                registered_at_utc=stamp,
            )

        player = body.get("eventPlayer")
        if http_status == 200 and isinstance(player, dict):
            response_event_id = self._to_int(player.get("eventId"))
            response_uid = str(player.get("uid", ""))
            active = player.get("isActive") is True
            player_id = self._to_int(player.get("id"))

            if response_event_id == self._to_int(event_id) and response_uid == self.uid and active:
                return RegistrationResult(
                    event_id=event_id,
                    registration_status="REGISTERED_RESPONSE_OK",
                    http_status=http_status,
                    response_event_player_id=player_id,
                    response_uid=response_uid,
                    verified_by_detail=None,
                    note="POST returned an active eventPlayer matching event ID and UID",
                    registered_at_utc=stamp,
                )

            return RegistrationResult(
                event_id=event_id,
                registration_status="RESPONSE_MISMATCH",
                http_status=http_status,
                response_event_player_id=player_id,
                response_uid=response_uid,
                verified_by_detail=False,
                note="HTTP 200 but eventPlayer did not match expected event ID, UID, and active state",
                registered_at_utc=stamp,
            )

        message = body.get("message") or body.get("error") or "API returned an unsuccessful response"
        if not isinstance(message, str):
            message = "API returned a non-text error detail"
        return RegistrationResult(
            event_id=event_id,
            registration_status=("HTTP_ERROR" if http_status and http_status != 200 else "INVALID_RESPONSE"),
            http_status=http_status,
            verified_by_detail=False,
            note=f"{message[:500]}",
            registered_at_utc=stamp,
        )
