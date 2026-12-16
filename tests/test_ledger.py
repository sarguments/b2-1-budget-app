"""실제 모듈 실행을 기준으로 한 B2-1 수용 시험. 네트워크와 실제 가계부는 사용하지 않는다."""

import csv
import importlib.util
import inspect
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
HEADER = ["date", "type", "category", "amount", "memo", "tags"]
FILES = {"transactions.jsonl", "categories.jsonl", "budgets.jsonl"}


class Sandbox(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / "data"
        self.tx = self.data / "transactions.jsonl"

    def cli(self, *args, stdin="", error=False):
        result = subprocess.run(
            [sys.executable, "-B", "-m", "budget_app", *map(str, args)],
            input=stdin, cwd=self.root, text=True, encoding="utf-8", timeout=30,
            env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONUTF8": "1"},
            capture_output=True,
        )
        detail = f"{args}\n{result.stdout}\n{result.stderr}"
        self.assertNotIn("Traceback", detail)
        if error:
            self.assertNotEqual(result.returncode, 0, detail)
            self.assertIn("오류", result.stderr, detail)
            self.assertIn("힌트", result.stderr, detail)
            return result.stderr
        self.assertEqual(result.returncode, 0, detail)
        return result.stdout

    def add(self, day="2024-02-29", kind="expense", cat="food",
            amount=300, memo="점심", tags="meal, 회사"):
        values = [day, kind, cat, str(amount), memo, tags]
        output = self.cli("add", stdin="\n".join(values) + "\n")
        self.assertIn("저장", output)
        match = re.search(r"id=(TX-[a-zA-Z0-9-]+)", output)
        self.assertIsNotNone(match, output)
        return match.group(1)

    def write_csv(self, rows, header=HEADER):
        source = self.root / "input.csv"
        with source.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(header)
            writer.writerows(rows)
        return source

    def snapshot(self):
        return {p.name: p.read_bytes() for p in self.data.iterdir()}


class Storage(Sandbox):
    def storage(self):
        self.assertIsNotNone(importlib.util.find_spec("budget_app"), "budget_app 미구현")
        from budget_app import repository
        return repository

    def test_transaction_reader_is_lazy_and_typed(self):
        storage = self.storage()
        valid = dict(id="TX-test", date="2024-02-29", type="expense",
                     category="food", amount=1000, memo="ok", tags=["meal"])
        path = self.root / "ledger.jsonl"
        path.write_text(json.dumps(valid) + "\n{broken\n", encoding="utf-8")
        rows = storage.iter_transactions(path)
        self.assertTrue(inspect.isgenerator(rows))
        self.assertIn("return", storage.iter_transactions.__annotations__)
        self.assertEqual(next(rows).amount, 1000)
        with self.assertRaisesRegex(ValueError, "2"):
            next(rows)

    def test_write_aborted_before_replace(self):
        storage = self.storage()
        target = self.root / "original"
        target.write_bytes(b"before")
        with self.assertRaisesRegex(OSError, "disk full"):
            with storage.atomic_text(target) as out:
                out.write("partial")
                raise OSError("disk full")
        self.assertEqual(target.read_bytes(), b"before")
        self.assertEqual(list(self.root.iterdir()), [target])

    def test_replace_failure_and_success(self):
        storage = self.storage()
        target = self.root / "original"
        target.write_bytes(b"before")
        with patch("os.replace", side_effect=OSError("replace failed")):
            with self.assertRaisesRegex(OSError, "replace failed"):
                with storage.atomic_text(target) as out:
                    out.write("new")
        self.assertEqual(target.read_bytes(), b"before")
        self.assertEqual(list(self.root.iterdir()), [target])
        with storage.atomic_text(target) as out:
            out.write("after")
            self.assertEqual(target.read_bytes(), b"before")
        self.assertEqual(target.read_bytes(), b"after")


class Basics(Sandbox):
    def test_all_help_is_side_effect_free(self):
        for command in ("", "add", "list", "search", "update", "delete", "summary",
                        "budget", "budget set", "category", "category list",
                        "category add", "category remove", "import", "export"):
            self.assertIn("--help", self.cli(*command.split(), "--help"))
        self.assertFalse(self.data.exists())

    def test_default_and_chosen_paths_are_separate(self):
        self.assertIn("데이터 없음", self.cli("list"))
        self.assertEqual(set(self.snapshot()), FILES)
        self.assertIn("food", self.cli("category", "list"))
        alt = self.root / "다른 가계부"
        self.cli("--data-dir", alt, "category", "add", "책")
        self.assertEqual({p.name for p in alt.iterdir()}, FILES)
        self.assertIn("책", self.cli("category", "list", "--data-dir", alt))
        self.assertNotIn("책", self.cli("category", "list"))
        (self.data / "categories.jsonl").write_bytes(b"")
        self.assertIn("food", self.cli("category", "list"))

    def test_interactive_and_named_categories(self):
        self.cli("category", "add", stdin="취미\n")
        self.assertIn("취미", self.cli("category", "list"))
        self.cli("category", "add", "--name", "취미", error=True)
        self.cli("category", "add", stdin=" \n", error=True)
        self.cli("category", "remove", "--name", "취미")
        self.cli("category", "remove", "취미", error=True)
        self.cli("category", "add", "책")
        tx_id = self.add(cat="책")
        self.assertIn("사용", self.cli("category", "remove", "책", error=True))
        self.cli("delete", "--id", tx_id)
        self.cli("category", "remove", stdin="책\n")
        self.assertNotIn("책", self.cli("category", "list"))

    def test_create_update_and_delete_by_id(self):
        first = self.add()
        second = self.add()
        self.assertNotEqual(first, second)
        self.cli("update", "--id", first, "--amount", "500")
        line = next(s for s in self.cli("list").splitlines() if first in s)
        for text in ("500", "2024-02-29", "expense", "food", "점심", "회사"):
            self.assertIn(text, line)
        self.cli("update", "--id", first, "--date", "2024-02-01", "--type", "income",
                 "--category", "salary", "--memo", "", "--tags", "")
        lines = self.cli("list").splitlines()
        self.assertIn(second, lines[0])
        self.assertIn(first, lines[1])
        for text in ("income", "salary", "500", "2024-02-01"):
            self.assertIn(text, lines[1])
        self.assertNotIn("점심", lines[1])
        self.assertNotIn("meal", lines[1])
        self.cli("delete", "--id", first)
        before = self.snapshot()
        self.assertNotIn(first, self.cli("list"))
        self.assertIn(second, self.cli("list"))
        self.assertIn("없는", self.cli("delete", "--id", first, error=True))
        self.assertIn("없는", self.cli("update", "--id", first, "--amount", "1", error=True))
        self.assertEqual(before, self.snapshot())

    def test_invalid_add_and_updates_do_not_write(self):
        tid = self.add()
        before = self.snapshot()
        fields = ["date", "type", "category", "amount"]
        for index, bad in ((0, "2024-2-03"), (0, "2023-02-29"), (0, "20241231"),
                           (1, "gift"), (2, "unknown"), (3, "0"), (3, "-1"), (3, "1.5")):
            values = ["2024-01-02", "expense", "food", "45", "", ""]
            values[index] = bad
            self.cli("add", stdin="\n".join(values) + "\n", error=True)
            self.cli("update", "--id", tid, "--" + fields[index], bad, error=True)
        self.cli("update", "--id", tid, error=True)
        self.cli("add", stdin="2024-01-02\n", error=True)
        self.assertEqual(before, self.snapshot())

    def test_bad_options_and_paths_report_errors(self):
        for command in ("not-a-command", "delete", "list --l 1", "list --limit 0",
                        "summary --month 2024-13", "summary --month 2024-2",
                        "summary --month 2024-01 --top -2", "budget set --month 2024-01 --amount 0",
                        "search --from 2024-02-01 --to 2024-01-01", "search --type bad",
                        "search --from 2024-02-31", "import --from missing.csv"):
            self.cli(*command.split(), error=True)
        occupied = self.root / "occupied"
        occupied.write_text("not a folder", encoding="utf-8")
        self.cli("--data-dir", occupied, "list", error=True)

    def test_corrupt_storage_never_replaced(self):
        tid = self.add()
        with self.tx.open("ab") as out:
            out.write(b'{"date":"invalid"}\n')
        before = self.snapshot()
        for args in (("delete", "--id", tid), ("update", "--id", tid, "--amount", "10"),
                     ("list",), ("summary", "--month", "2024-02")):
            self.cli(*args, error=True)
        self.assertEqual(self.snapshot(), before)

    def test_bad_metadata_is_not_silently_reset(self):
        self.add()
        for file_name, command in (("categories.jsonl", ("category", "list")),
                                   ("budgets.jsonl", ("summary", "--month", "2024-02"))):
            path = self.data / file_name
            original = path.read_bytes()
            path.write_bytes(b"not-json\n")
            before = self.snapshot()
            self.cli(*command, error=True)
            self.assertEqual(self.snapshot(), before)
            path.write_bytes(original)


class Reports(Sandbox):
    def test_latest_first_after_backdating_and_ties(self):
        a = self.add("2024-01-08")
        b = self.add("2024-01-01")
        c = self.add("2024-01-08")
        self.assertEqual([s.split()[0] for s in self.cli("list").splitlines()], [c, a, b])
        self.cli("update", "--id", b, "--date", "2024-01-08")
        for mode in ("list", "search"):
            self.assertEqual([s.split()[0] for s in self.cli(mode).splitlines()], [b, c, a])

    def test_limit_does_not_read_past_last_requested_row(self):
        tid = self.add()
        with self.tx.open("ab") as out:
            out.write(b"this is a deliberately corrupt trailer\n")
        self.assertIn(tid, self.cli("list", "--limit", "1"))
        self.cli("list", "--limit", "2", error=True)

    def test_search_filters_combine_and_dates_are_inclusive(self):
        a = self.add("2024-01-01", memo="Coffee break", tags="hot,meal")
        b = self.add("2024-01-02", memo="coffee", tags="meal, cold")
        c = self.add("2024-01-03", kind="income", cat="salary", memo="coffee", tags="meal")
        d = self.add("2024-01-04", memo="coffee", tags="meals")
        e = self.add("2024-01-05", memo="tea", tags="meal")
        output = self.cli("search", "--from", "2024-01-01", "--to", "2024-01-05",
                          "--category", "food", "--type", "expense", "--q", "COFF", "--tag", "meal")
        self.assertEqual([s.split()[0] for s in output.splitlines()], [b, a])
        self.assertEqual([s.split()[0] for s in self.cli("search", "--from", "2024-01-03",
                                                         "--to", "2024-01-04").splitlines()], [d, c])
        self.assertIn(e, self.cli("search", "--from", "2024-01-05"))
        self.assertIn(a, self.cli("search", "--to", "2024-01-01"))
        self.assertIn("데이터 없음", self.cli("search", "--tag", "unknown"))

    def test_monthly_totals_ranking_and_limit(self):
        self.add("2024-01-31", amount=99999)
        self.add("2024-02-01", kind="income", cat="salary", amount=1000)
        self.add(amount=200)
        self.add(amount=150)
        self.add(cat="rent", amount=350)
        self.add(cat="transport", amount=50)
        self.add("2024-03-01", amount=99999)
        out = self.cli("summary", "--month", "2024-02", "--top", "2")
        for text in ("총 수입: 1000원", "총 지출: 750원", "잔액: 250원",
                     "1) food 350원", "2) rent 350원"):
            self.assertIn(text, out)
        for text in ("99999", "transport", "salary", "사용률"):
            self.assertNotIn(text, out)
        self.assertIn("데이터 없음", self.cli("summary", "--month", "2024-05"))

    def test_budget_month_isolation_replacement_and_threshold(self):
        self.add(amount=300)
        for amount, rate, over in ((600, "50.0%", False), (300, "100.0%", False),
                                   (200, "150.0%", True)):
            self.cli("budget", "set", "--month", "2024-02", "--amount", amount)
            out = self.cli("summary", "--month", "2024-02")
            self.assertIn(rate, out)
            self.assertIn("잔액: -300원", out)
            self.assertEqual("초과" in out, over)
        self.assertNotIn("사용률", self.cli("summary", "--month", "2024-01"))
        self.cli("budget", "set", "--month", "2024-01", "--amount", "100")
        out = self.cli("summary", "--month", "2024-01")
        self.assertIn("데이터 없음", out)
        self.assertIn("0.0%", out)
        self.assertIn("150.0%", self.cli("summary", "--month", "2024-02"))


class CsvExchange(Sandbox):
    def test_export_filters_round_trip_and_quoting(self):
        self.add("2024-01-31")
        self.add("2024-02-01", memo='한글, "인용"', tags="meal,work")
        self.add("2024-02-29", memo="말일", tags="")
        self.add("2024-03-01")
        target = self.root / "export.csv"
        self.assertIn("2", self.cli("export", "--out", target, "--month", "2024-02"))
        with target.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.reader(handle))
        self.assertEqual(rows[0], HEADER)
        self.assertEqual(rows[1:], [
            ["2024-02-29", "expense", "food", "300", "말일", ""],
            ["2024-02-01", "expense", "food", "300", '한글, "인용"', "meal,work"],
        ])
        second = self.root / "second"
        self.assertIn("2", self.cli("--data-dir", second, "import", "--from", target))
        self.assertIn("말일", self.cli("--data-dir", second, "list"))
        other = self.root / "bounds.csv"
        self.cli("export", "--out", other, "--from", "2024-01-31", "--to", "2024-02-01")
        with other.open(encoding="utf-8", newline="") as handle:
            self.assertEqual([row["date"] for row in csv.DictReader(handle)], ["2024-02-01", "2024-01-31"])

    def test_minimal_columns_bom_and_empty_export(self):
        source = self.write_csv([["2024-01-31", "income", "salary", 33]], HEADER[:4])
        source.write_bytes(b"\xef\xbb\xbf" + source.read_bytes())
        self.assertIn("1", self.cli("import", "--from", source))
        self.assertIn("salary", self.cli("list"))
        output = self.root / "empty.csv"
        self.cli("export", "--out", output, "--month", "2025-01")
        self.assertEqual(output.read_text(encoding="utf-8").splitlines(), [",".join(HEADER)])

    def test_missing_or_invalid_export_conditions_and_reserved_paths(self):
        self.add()
        before = self.snapshot()
        target = self.root / "output.csv"
        for options in ("", "--from 2024-01-01", "--to 2024-01-01",
                        "--month 2024-01 --from 2024-01-01 --to 2024-01-31",
                        "--from 2024-02-01 --to 2024-01-01"):
            self.cli("export", "--out", target, *options.split(), error=True)
        self.assertFalse(target.exists())
        for file in FILES:
            self.cli("export", "--out", self.data / file, "--month", "2024-02", error=True)
        self.assertEqual(self.snapshot(), before)

    def test_export_preserves_storage_in_another_ledger(self):
        self.add()
        other = self.root / "다른 가계부"
        self.cli("--data-dir", other, "add", stdin="2024-02-01\nincome\nsalary\n900\n\n\n")
        self.cli("--data-dir", other, "budget", "set", "--month", "2024-02", "--amount", "500")
        before = {name: (other / name).read_bytes() for name in FILES}
        source = self.snapshot()
        for name in sorted(FILES):
            with self.subTest(name=name):
                self.cli("export", "--out", other / name, "--month", "2024-02", error=True)
        self.assertEqual({p.name: p.read_bytes() for p in other.iterdir()}, before)
        self.assertEqual(self.snapshot(), source)

    def test_export_rejects_reserved_names_before_creation(self):
        self.add()
        for name in sorted(FILES):
            target = self.root / name.upper()
            with self.subTest(name=target.name):
                self.cli("export", "--out", target, "--month", "2024-02", error=True)
                self.assertFalse(target.exists())

    def test_reserved_export_does_not_initialize_new_data_dir(self):
        for name in sorted(FILES):
            with self.subTest(name=name):
                directory = self.root / ("new-" + name)
                message = self.cli("--data-dir", directory, "export", "--out", directory / name,
                                   "--month", "2024-02", error=True)
                self.assertIn("저장 파일", message)
                self.assertFalse(directory.exists())

    def test_export_preserves_empty_categories_hardlink_before_initialization(self):
        self.data.mkdir()
        categories = self.data / "categories.jsonl"
        categories.touch()
        alias = self.root / "alias.csv"
        alias.hardlink_to(categories)
        before = categories.stat()
        message = self.cli("export", "--out", alias, "--month", "2024-02", error=True)
        self.assertIn("저장 파일", message)
        self.assertEqual(list(self.data.iterdir()), [categories])
        self.assertTrue(alias.samefile(categories))
        self.assertEqual(categories.stat().st_ino, before.st_ino)
        self.assertEqual(categories.stat().st_nlink, before.st_nlink)
        self.assertEqual(categories.read_bytes(), b"")
        self.assertEqual(alias.read_bytes(), b"")

    def test_export_preserves_empty_categories_symlink_before_initialization(self):
        for form in ("alias", "reserved_alias", "storage_symlink"):
            with self.subTest(form=form):
                folder = self.root / form
                directory = folder / "data"
                directory.mkdir(parents=True)
                alias = folder / ("budgets.jsonl" if form == "reserved_alias" else "alias.csv")
                alias.touch()
                categories = directory / "categories.jsonl"
                categories.symlink_to(alias)
                before_link = categories.lstat()
                before_output = alias.stat()
                target = categories if form == "storage_symlink" else alias
                message = self.cli("--data-dir", directory, "export", "--out", target,
                                   "--month", "2024-02", error=True)
                self.assertIn("저장 파일", message)
                self.assertEqual(list(directory.iterdir()), [categories])
                self.assertTrue(categories.is_symlink())
                self.assertEqual(categories.readlink(), alias)
                self.assertEqual(categories.lstat().st_ino, before_link.st_ino)
                self.assertEqual(alias.stat().st_ino, before_output.st_ino)
                self.assertEqual(categories.read_bytes(), b"")
                self.assertEqual(alias.read_bytes(), b"")

    def test_normal_export_initializes_new_data_dir(self):
        output = self.data / "first-export"
        self.assertFalse(self.data.exists())
        self.assertIn("0건", self.cli("export", "--out", output, "--month", "2024-02"))
        self.assertEqual({p.name for p in self.data.iterdir()}, FILES | {output.name})
        self.assertIn("food", self.cli("category", "list"))
        self.assertEqual(output.read_text(encoding="utf-8").splitlines(), [",".join(HEADER)])

    def test_direct_export_rejects_reserved_name_and_link(self):
        from budget_app.exchange import export_csv
        from budget_app.repository import LedgerFiles
        from budget_app.service import Ledger

        ledger = Ledger(LedgerFiles(self.data))
        before = self.snapshot()
        reserved = self.root / "TRANSACTIONS.JSONL"
        alias = self.root / "alias.csv"
        alias.hardlink_to(self.tx)
        for target in (reserved, alias):
            with self.subTest(target=target.name):
                with self.assertRaisesRegex(ValueError, "저장 파일"):
                    export_csv(target, ledger, month="2024-02", start=None, end=None)
        self.assertFalse(reserved.exists())
        self.assertTrue(alias.samefile(self.tx))
        self.assertEqual(self.snapshot(), before)

    def test_export_preserves_links_and_storage_in_linked_folder(self):
        self.add()
        before = self.snapshot()
        hard = self.root / "hard.csv"
        hard.hardlink_to(self.tx)
        other = self.root / "other"
        self.cli("--data-dir", other, "list")
        linked = self.root / "linked"
        linked.symlink_to(other, target_is_directory=True)
        symbolic = self.root / "alias.csv"
        symbolic.symlink_to(other / "categories.jsonl")
        original = symbolic.read_bytes()
        dangling = self.root / "missing.csv"
        dangling.symlink_to(other / "missing.csv")
        for target in (hard, symbolic, dangling, linked / "categories.jsonl"):
            with self.subTest(target=target.name):
                self.cli("export", "--out", target, "--month", "2024-02", error=True)
        self.assertTrue(hard.samefile(self.tx))
        self.assertTrue(symbolic.is_symlink())
        self.assertTrue(dangling.is_symlink())
        self.assertFalse(dangling.exists())
        self.assertEqual(symbolic.read_bytes(), original)
        self.assertEqual(self.snapshot(), before)

    def test_export_accepts_csv_and_extensionless_names(self):
        self.add()
        for name in ("transactions.csv", "transactions"):
            target = self.root / name
            with self.subTest(name=name):
                target.write_bytes(b"old")
                self.assertIn("1건", self.cli("export", "--out", target, "--month", "2024-02"))
                with target.open(encoding="utf-8", newline="") as stream:
                    self.assertEqual(list(csv.reader(stream)), [
                        HEADER, ["2024-02-29", "expense", "food", "300", "점심", "meal,회사"],
                    ])

    def test_failed_import_is_atomic_and_reports_bad_row(self):
        self.add()
        before = self.snapshot()
        good = ["2024-02-29", "expense", "food", 200, "", ""]
        for index, bad in ((0, "2024-02-31"), (1, "bad"), (2, "not-registered"), (3, "0")):
            row = good.copy()
            row[index] = bad
            src = self.write_csv([good, row])
            self.assertIn("3", self.cli("import", "--from", src, error=True))
        for header in (HEADER[:3], HEADER + ["amount"], HEADER + ["extra"]):
            self.cli("import", "--from", self.write_csv([good], header), error=True)
        for row in (good + ["extra"], good[:2]):
            self.cli("import", "--from", self.write_csv([row]), error=True)
        src.write_bytes(b"\xff\xff")
        self.cli("import", "--from", src, error=True)
        self.assertEqual(self.snapshot(), before)

    def test_large_unsorted_import_and_late_rejection(self):
        tid = self.add("2024-01-07", memo="기존")
        rows = [[f"2024-01-{(i * 13) % 28 + 1:02d}", "expense", "food", 1, f"m{i}", ""]
                for i in range(2305)]
        before = self.snapshot()
        src = self.write_csv(rows + [["2024-01-30", "expense", "unknown", 1, "", ""]])
        self.cli("import", "--from", src, error=True)
        self.assertEqual(before, self.snapshot())
        self.assertIn("2305", self.cli("import", "--from", self.write_csv(rows)))
        self.assertEqual(len(self.cli("list").splitlines()), 20)
        self.assertEqual(len(self.cli("search", "--category", "food").splitlines()), 2306)
        result = [json.loads(line) for line in self.tx.read_text(encoding="utf-8").splitlines()]
        expected = sorted(rows + [["2024-01-07", "", "", 0, "기존", ""]],
                          key=lambda row: row[0], reverse=True)
        self.assertEqual([r["memo"] for r in result], [r[4] for r in expected])
        self.assertEqual(len({r["id"] for r in result}), len(result))
        self.assertIn(tid, {r["id"] for r in result})
        self.assertEqual(set(self.snapshot()), FILES)


if __name__ == "__main__":
    unittest.main()
