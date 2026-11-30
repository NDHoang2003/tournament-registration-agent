import unittest
from datetime import datetime, timedelta, timezone

from core.registration_engine import RegistrationEngine
from core.tournament_scanner import TournamentScanner


class FakePage:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error

    async def evaluate(self, _script, _args):
        if self.error:
            raise self.error
        return self.result


class TournamentScannerTests(unittest.IsolatedAsyncioTestCase):
    async def test_classifies_open_event(self):
        deadline = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        page = FakePage({"status": 200, "body": {"event": {"id": 123, "name": "Test event", "status": 4, "registrationEndAt": deadline}, "eventPlayerInfos": []}})
        result = await TournamentScanner(page, "/api/event/{event_id}", "uid-1").scan(123)
        self.assertEqual(result.status, "OPEN")
        self.assertIs(result.current_uid_registered, False)

    async def test_invalid_player_infos_never_classifies_open(self):
        deadline = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        page = FakePage({"status": 200, "body": {"event": {"id": 123, "status": 4, "registrationEndAt": deadline}, "eventPlayerInfos": {"unexpected": "object"}}})
        result = await TournamentScanner(page, "/api/event/{event_id}", "uid-1").scan(123)
        self.assertEqual(result.status, "NO_DATA")
        self.assertIsNone(result.current_uid_registered)

    async def test_missing_player_infos_never_classifies_open(self):
        deadline = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        page = FakePage({"status": 200, "body": {"event": {"id": 123, "status": 4, "registrationEndAt": deadline}}})
        result = await TournamentScanner(page, "/api/event/{event_id}", "uid-1").scan(123)
        self.assertEqual(result.status, "NO_DATA")
        self.assertIsNone(result.current_uid_registered)

    async def test_auth_and_rate_limit_statuses_are_distinguished(self):
        for code, expected in ((401, "AUTH_REQUIRED"), (403, "AUTH_REQUIRED"), (429, "RATE_LIMITED")):
            page = FakePage({"status": code, "body": None})
            result = await TournamentScanner(page, "/api/event/{event_id}", "uid-1").scan(123)
            self.assertEqual(result.status, expected)
            self.assertEqual(result.http_status, code)

    async def test_malformed_event_id_does_not_raise(self):
        page = FakePage({"status": 200, "body": {"event": {"id": "not-an-id"}}})
        result = await TournamentScanner(page, "/api/event/{event_id}", "uid-1").scan(123)
        self.assertEqual(result.status, "NO_DATA")

    async def test_active_uid_is_registered(self):
        page = FakePage({"status": 200, "body": {"event": {"id": 123, "status": 4}, "eventPlayerInfos": [{"eventPlayer": {"uid": "uid-1", "isActive": True}}]}})
        result = await TournamentScanner(page, "/api/event/{event_id}", "uid-1").scan(123)
        self.assertEqual(result.status, "REGISTERED")
        self.assertIs(result.current_uid_registered, True)


class RegistrationEngineTests(unittest.IsolatedAsyncioTestCase):
    async def test_matching_active_player_is_success_candidate(self):
        page = FakePage({"status": 200, "body": {"eventPlayer": {"id": 9, "eventId": 123, "uid": "uid-1", "isActive": True}}})
        result = await RegistrationEngine(page, "/api/register", "uid-1").register(123)
        self.assertEqual(result.registration_status, "REGISTERED_RESPONSE_OK")
        self.assertIsNone(result.verified_by_detail)

    async def test_malformed_event_id_becomes_response_mismatch(self):
        page = FakePage({"status": 200, "body": {"eventPlayer": {"id": 9, "eventId": "bad-id", "uid": "uid-1", "isActive": True}}})
        result = await RegistrationEngine(page, "/api/register", "uid-1").register(123)
        self.assertEqual(result.registration_status, "RESPONSE_MISMATCH")

    async def test_rate_limit_status_is_preserved(self):
        page = FakePage({"status": 429, "body": {"message": "rate limited"}})
        result = await RegistrationEngine(page, "/api/register", "uid-1").register(123)
        self.assertEqual(result.registration_status, "HTTP_ERROR")
        self.assertEqual(result.http_status, 429)

    async def test_invalid_browser_envelope_is_handled(self):
        page = FakePage(result=None)
        result = await RegistrationEngine(page, "/api/register", "uid-1").register(123)
        self.assertEqual(result.registration_status, "INVALID_RESPONSE")


if __name__ == "__main__":
    unittest.main()
