"""독립 검토에서 확인한 표시와 디코딩 경계의 회귀 시험."""

import csv
import json

from tests.test_ledger import Sandbox


class TerminalOutput(Sandbox):
    def assert_visible(self, output):
        control_codes = [hex(ord(ch)) for ch in output if ch != "\n" and not ch.isprintable()]
        self.assertEqual(control_codes, [])
        self.assertIn(r"\x1b", output)

    def test_csv_memo_is_escaped_on_screen_only(self):
        memo = "한글\x1b[31m\r\n\t표시\u202e끝"
        source = self.write_csv([["2024-02-01", "expense", "food", "10", memo, ""]])
        self.cli("import", "--from", source)
        self.assertEqual(json.loads(self.tx.read_text(encoding="utf-8"))["memo"], memo)
        out = self.cli("list")
        self.assert_visible(out)
        self.assertIn(r"한글\x1b[31m\r\n\t표시\u202e끝", out)
        target = self.root / "copy.csv"
        self.cli("export", "--out", target, "--month", "2024-02")
        with target.open(encoding="utf-8", newline="") as stream:
            self.assertEqual(next(csv.DictReader(stream))["memo"], memo)

    def test_option_memo_is_escaped_in_search(self):
        tid = self.add()
        memo = "표시\x1b[0m\u009b\u2028"
        self.cli("update", "--id", tid, "--memo", memo)
        out = self.cli("search", "--q", "표시")
        self.assert_visible(out)
        self.assertIn(r"표시\x1b[0m\x9b\u2028", out)
        self.assertEqual(json.loads(self.tx.read_text(encoding="utf-8"))["memo"], memo)

    def test_error_and_success_messages_escape_external_text(self):
        target = self.root / "name\x1b[31m.csv"
        success = self.cli("export", "--out", target, "--month", "2024-02")
        error = self.cli("search", "--category", "unknown\x1b[31m", error=True)
        self.assertTrue(target.exists())
        self.assert_visible(success)
        self.assert_visible(error)


class ByteStreaming(Sandbox):
    def test_long_memo_survives_csv_round_trip(self):
        memo = "긴" * 131073
        tid = self.add(memo=memo)
        target = self.root / "long.csv"
        self.cli("export", "--out", target, "--month", "2024-02")
        self.cli("delete", "--id", tid)
        self.cli("import", "--from", target)
        self.assertEqual(json.loads(self.tx.read_text(encoding="utf-8"))["memo"], memo)

    def test_csv_limit_restored_after_parse_error(self):
        from budget_app.exchange import open_csv

        before = csv.field_size_limit()
        source = self.root / "broken.csv"
        source.write_text('"' + "a" * (before + 1), encoding="utf-8")
        with self.assertRaises(csv.Error):
            with open_csv(source) as stream:
                self.assertGreater(csv.field_size_limit(), before)
                next(csv.reader(stream, strict=True))
        self.assertEqual(csv.field_size_limit(), before)

    def test_limit_precedes_utf8_decoding_of_next_line(self):
        tid = self.add()
        with self.tx.open("ab") as stream:
            stream.write(b"\xff\x80\n")
        before = self.snapshot()
        self.assertIn(tid, self.cli("list", "--limit", "1"))
        for args in (("list", "--limit", "2"), ("delete", "--id", tid)):
            err = self.cli(*args, error=True)
            self.assertIn("2행", err)
            self.assertIn("UTF-8", err)
        self.assertEqual(before, self.snapshot())
