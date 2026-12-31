"""개인 가계부의 JSONL 저장소. 읽기는 한 줄씩, 쓰기는 완성한 파일로 교체한다"""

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
    """같은 파일 시스템에서 쓰기를 모두 마친 뒤에만 원본을 교체한다"""
    tmp = NamedTemporaryFile(mode="w", dir=target.parent, encoding="utf-8",
                             newline="", delete=False)
    try:
        with tmp as out:
            # with 안에서 쓰다가 실패하면 이 지점에서 예외를 받아 원본 교체를 건너뛴다
            yield out
            out.flush()
            os.fsync(out.fileno())
        # 같은 파일 시스템에서 완성된 파일로 한 번에 바꾼다. 그래서 쓰다 만 파일이 읽힐 일이 없다
        os.replace(tmp.name, target)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def read_jsonl(path: Path) -> Iterator[tuple[int, dict[str, Any]]]:
    # 텍스트 모드는 다음 줄까지 미리 디코딩하므로, 요청한 행의 바이트만 변환한다
    """UTF-8 JSON 객체를 한 줄씩 읽어 행 번호와 함께 넘긴다"""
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
    """모든 행을 임시 파일에 쓴 뒤에만 대상 JSONL을 교체한다"""
    with atomic_text(path) as out:
        for row in rows:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")


def iter_transactions(path: Path) -> Iterator[Transaction]:
    """거래를 한 줄씩 검증해 최신순으로 넘기며 형식이나 순서가 어긋나면 거절한다"""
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
        # 한 건을 넘기고 멈춘다. 다음 요청이 오면 여기서 이어 간다
        yield tx


def write_transactions(path: Path, rows: Iterable[Transaction]) -> None:
    """거래를 JSONL로 변환해 기존 파일을 한 번에 교체한다"""
    write_jsonl(path, (vars(tx) for tx in rows))


def ledger_paths(directory: Path) -> tuple[Path, Path, Path]:
    """저장소를 초기화하지 않고 거래·카테고리·예산 파일의 경로를 반환한다"""
    return (
        directory / "transactions.jsonl",
        directory / "categories.jsonl",
        directory / "budgets.jsonl",
    )


class LedgerFiles:
    def __init__(self, directory: Path) -> None:
        """저장 파일 세 개를 준비하고, 카테고리 파일이 비어 있으면 기본값을 기록한다"""
        self.directory = directory
        paths = ledger_paths(directory)
        self.transactions, self.categories, self.budgets = paths
        directory.mkdir(parents=True, exist_ok=True)
        for path in paths:
            if not path.exists():
                path.touch(exist_ok=False)
        if self.categories.stat().st_size == 0:
            self.save_categories(DEFAULT_CATEGORIES)

    def read_categories(self) -> set[str]:
        """이름 형식과 중복을 검사한 뒤 등록된 카테고리 집합을 반환한다"""
        names: set[str] = set()
        for number, row in read_jsonl(self.categories):
            if (row.keys() != {"name"} or category_name(row["name"]) != row["name"]
                    or row["name"] in names):
                raise ValueError(f"categories.jsonl {number}행: 이름 또는 중복을 확인하세요.")
            names.add(row["name"])
        return names

    def save_categories(self, names: set[str]) -> None:
        """카테고리 전체 목록을 이름순으로 저장한다"""
        write_jsonl(self.categories, ({"name": name} for name in sorted(names)))

    def read_budgets(self) -> dict[str, int]:
        """월과 금액이 유효하고 월이 중복되지 않는 예산을 읽는다"""
        budgets: dict[str, int] = {}
        for number, row in read_jsonl(self.budgets):
            month, amount = row.get("month"), row.get("amount")
            if (row.keys() != {"month", "amount"} or not isinstance(month, str)
                    or month in budgets or type(amount) is not int or amount <= 0):
                raise ValueError(f"budgets.jsonl {number}행: 월과 예산을 확인하세요.")
            budgets[valid_month(month)] = amount
        return budgets

    def save_budgets(self, budgets: dict[str, int]) -> None:
        """모든 달의 예산을 월 순서대로 저장한다"""
        rows = ({"month": m, "amount": a} for m, a in sorted(budgets.items()))
        write_jsonl(self.budgets, rows)
