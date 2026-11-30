import unittest

from main import build_parser


class DailyScanCliTests(unittest.TestCase):

    def test_periodic_daemon_option_is_removed(self):
        with self.assertRaises(SystemExit):
            build_parser().parse_args(["--daemon"])

    def test_headless_one_shot_scan_is_supported(self):
        args = build_parser().parse_args(["--headless"])

        self.assertTrue(args.headless)
        self.assertFalse(args.register)
        self.assertFalse(args.confirm)


if __name__ == "__main__":
    unittest.main()