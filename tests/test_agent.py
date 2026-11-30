import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

from core.agent import TournamentAgent
from core.registration_engine import RegistrationResult
from core.tournament_scanner import ScanResult
from database.db_manager import Database


@dataclass
class FakeSettings:
    start_id: int = 1
    end_id: int = 2
    request_delay_seconds: float = 0
    registration_delay_seconds: float = 0
    report_dir: str = "."


class FakeScanner:
    def __init__(self, results):
        self.results = list(results)
        self.calls = []

    async def scan(self, event_id):
        self.calls.append(event_id)
        if not self.results:
            raise AssertionError("No fake scan result left")
        return self.results.pop(0)


class FakeRegistrationEngine:
    def __init__(self, result):
        self.result = result
        self.calls = []

    async def register(self, event_id):
        self.calls.append(event_id)
        return self.result


class TournamentAgentTests(unittest.IsolatedAsyncioTestCase):
    def make_scan(self, event_id, status="OPEN", registered=False):
        return ScanResult(
            event_id=event_id,
            status=status,
            http_status=200,
            current_uid_registered=registered,
            note="test",
        )

    async def test_scan_cycle_is_read_only_by_default_and_persists(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db = Database(Path(temp_dir) / "test.sqlite3")
            db.initialize()
            scanner = FakeScanner([self.make_scan(1), self.make_scan(2, "CLOSED")])
            exports = []
            agent = TournamentAgent(
                FakeSettings(report_dir=temp_dir), db, scanner,
                exporter=lambda rows, path, registrations: exports.append((len(rows), path)),
            )
            result = await agent.run_scan_cycle(allow_registration=False)
            self.assertEqual(len(result.scan_results), 2)
            self.assertEqual(scanner.calls, [1, 2])
            self.assertEqual(exports[0][0], 2)
            self.assertIsNone(db.get_registration_result(1))

    async def test_auth_failure_stops_cycle_after_partial_export(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db = Database(Path(temp_dir) / "test.sqlite3")
            db.initialize()
            scanner = FakeScanner([self.make_scan(1), self.make_scan(2, "AUTH_REQUIRED")])
            exports = []
            agent = TournamentAgent(
                FakeSettings(report_dir=temp_dir), db, scanner,
                exporter=lambda rows, path, registrations: exports.append(len(rows)),
            )
            result = await agent.run_scan_cycle()
            self.assertEqual(result.stop_reason, "AUTH_REQUIRED")
            self.assertEqual(scanner.calls, [1, 2])
            self.assertEqual(exports, [2])

    async def test_registration_requires_fresh_open_check_and_get_verification(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db = Database(Path(temp_dir) / "test.sqlite3")
            db.initialize()
            scanner = FakeScanner([
                self.make_scan(1), self.make_scan(2, "CLOSED"),
                self.make_scan(1), self.make_scan(1, "REGISTERED", True),
            ])
            registration = FakeRegistrationEngine(RegistrationResult(
                event_id=1,
                registration_status="REGISTERED_RESPONSE_OK",
                http_status=200,
                response_uid="uid",
            ))
            agent = TournamentAgent(
                FakeSettings(start_id=1, end_id=2, report_dir=temp_dir),
                db, scanner, registration,
                exporter=lambda *_: None,
            )
            result = await agent.run_scan_cycle(allow_registration=True)
            self.assertEqual(registration.calls, [1])
            self.assertEqual(scanner.calls, [1, 2, 1, 1])
            saved = db.get_registration_result(1)
            self.assertEqual(saved["registration_status"], "REGISTERED")
            self.assertEqual(saved["verified_by_detail"], 1)
            self.assertFalse(result.should_stop)

    async def test_previous_attempt_is_not_retried(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db = Database(Path(temp_dir) / "test.sqlite3")
            db.initialize()
            db.upsert_registration_result(RegistrationResult(1, "REQUEST_ERROR"))
            scanner = FakeScanner([self.make_scan(1)])
            registration = FakeRegistrationEngine(RegistrationResult(1, "REGISTERED_RESPONSE_OK", http_status=200))
            agent = TournamentAgent(FakeSettings(start_id=1, end_id=1, report_dir=temp_dir), db, scanner, registration, exporter=lambda *_: None)
            await agent.run_scan_cycle(allow_registration=True)
            self.assertEqual(registration.calls, [])


if __name__ == "__main__":
    unittest.main()
