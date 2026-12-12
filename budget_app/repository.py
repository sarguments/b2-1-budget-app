"""개인 가계부의 JSONL 저장소. 읽기는 한 줄씩, 쓰기는 완성한 파일로 교체한다."""

import json
import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Iterable, Iterator, TextIO

from .model import Transaction, category_name, valid_month


DEFAULT_CATEGORIES = {"food", "transport", "rent", "salary", "etc"}


@contextmanager
def atomic_text(target: Path) -> Iterator[TextIO]:
    """같은 파일 시스템에서 쓰기를 모두 마친 뒤에만 원본을 교체한다."""
    tmp = NamedTemporaryFile(mode="w", dir=target.parent, encoding="utf-8",
                             newline="", delete=False)
    try:
        with tmp as out:
            yield out
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp.name, target)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def read_jsonl(path: Path) -> Iterator[tuple[int, dict[str, Any]]]:
    # 텍스트 모드는 다음 줄까지 미리 디코딩하므로, 요청한 행의 바이트만 변환한다.
    with path.open("rb") as source:
        for number, raw in enumerate(source, 1):
            try:
                line = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise UnicodeError(f"{path.name} {number}행을 UTF-8로 읽을 수 없습니다.") from exc
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("JSON 객체가 아닙니다.")
            except (ValueError, RecursionError) as exc:
                raise ValueError(f"{path.name} {number}행: JSON 형식을 확인하세요.") from exc
            yield number, row


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    with atomic_text(path) as out:
        for row in rows:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")


def iter_transactions(path: Path) -> Iterator[Transaction]:
    previous = None
    for number, row in read_jsonl(path):
        try:
            if "tags" in row:
                if not isinstance(row["tags"], list):
                    raise ValueError("태그는 배열이어야 합니다.")
                row["tags"] = tuple(row["tags"])
            tx = Transaction(**row)
            if previous is not None and tx.date > previous:
                raise ValueError("거래 날짜가 최신순이 아닙니다.")
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{path.name} {number}행: 거래 필드를 확인하세요. {exc}") from exc
        previous = tx.date
        yield tx


def write_transactions(path: Path, rows: Iterable[Transaction]) -> None:
    write_jsonl(path, (vars(tx) for tx in rows))


class LedgerFiles:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.transactions = directory / "transactions.jsonl"
        self.categories = directory / "categories.jsonl"
        self.budgets = directory / "budgets.jsonl"
        directory.mkdir(parents=True, exist_ok=True)
        for path in (self.transactions, self.categories, self.budgets):
            if not path.exists():
                path.touch(exist_ok=False)
        if self.categories.stat().st_size == 0:
            self.save_categories(DEFAULT_CATEGORIES)

    def read_categories(self) -> set[str]:
        names: set[str] = set()
        for number, row in read_jsonl(self.categories):
            if (row.keys() != {"name"} or category_name(row["name"]) != row["name"]
                    or row["name"] in names):
                raise ValueError(f"categories.jsonl {number}행: 이름 또는 중복을 확인하세요.")
            names.add(row["name"])
        return names

    def save_categories(self, names: set[str]) -> None:
        write_jsonl(self.categories, ({"name": name} for name in sorted(names)))

    def read_budgets(self) -> dict[str, int]:
        budgets: dict[str, int] = {}
        for number, row in read_jsonl(self.budgets):
            month, amount = row.get("month"), row.get("amount")
            if (row.keys() != {"month", "amount"} or not isinstance(month, str)
                    or month in budgets or type(amount) is not int or amount <= 0):
                raise ValueError(f"budgets.jsonl {number}행: 월과 예산을 확인하세요.")
            budgets[valid_month(month)] = amount
        return budgets

    def save_budgets(self, budgets: dict[str, int]) -> None:
        rows = ({"month": m, "amount": a} for m, a in sorted(budgets.items()))
        write_jsonl(self.budgets, rows)
