"""CSV 경계. 가져오는 파일도 한 번에 메모리에 올리지 않는다."""

import csv
from itertools import islice
from operator import attrgetter
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterator

from .model import Transaction
from .repository import atomic_text, iter_transactions, write_transactions
from .service import Ledger, newest_first


COLUMNS = ("date", "type", "category", "amount", "memo", "tags")
BATCH_SIZE = 512


def csv_transactions(source: Path, ledger: Ledger) -> Iterator[Transaction]:
    with source.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        names = reader.fieldnames or []
        if (not set(COLUMNS[:4]) <= set(names) <= set(COLUMNS)
                or len(names) != len(set(names))):
            raise ValueError("CSV 헤더를 확인하세요: date,type,category,amount[,memo,tags]")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"CSV {reader.line_num}행: 헤더와 열 수를 맞춰 주세요.")
            try:
                yield ledger.parse(row)
            except ValueError as exc:
                raise ValueError(f"CSV {reader.line_num}행: {exc}") from exc


def import_csv(source: Path, ledger: Ledger) -> int:
    """묶음별로 정렬한 뒤 1·2·4… 간격으로 이웃 묶음을 합친다."""
    with TemporaryDirectory(dir=ledger.files.directory) as folder:
        def part(index: int) -> Path:
            return Path(folder) / f"{index}.jsonl"

        rows = csv_transactions(source, ledger)
        count = parts = 0
        while batch := list(islice(rows, BATCH_SIZE)):
            batch.sort(key=attrgetter("date"), reverse=True)
            write_transactions(part(parts), batch)
            count += len(batch)
            parts += 1

        width = 1
        while width < parts:
            for i in range(0, parts - width, 2 * width):
                left, right = part(i), part(i + width)
                merged = newest_first(iter_transactions(left), iter_transactions(right))
                write_transactions(left, merged)
                right.unlink()
            width *= 2
        if count:
            ledger.add_sorted(iter_transactions(part(0)))
        return count


def export_csv(target: Path, ledger: Ledger, *, month: str | None,
               start: str | None, end: str | None) -> int:
    if month is not None:
        if start is not None or end is not None:
            raise ValueError("--month와 기간 옵션은 함께 사용할 수 없습니다.")
    elif start is None or end is None:
        raise ValueError("--month 또는 --from과 --to를 함께 지정하세요.")

    files = ledger.files
    if target.is_symlink() or (target.exists() and any(
        target.samefile(p) for p in (files.transactions, files.budgets, files.categories)
    )):
        raise ValueError("저장 파일이나 링크는 덮어쓸 수 없습니다. 다른 CSV 경로를 지정하세요.")

    count = 0
    with atomic_text(target) as out:
        writer = csv.DictWriter(out, fieldnames=COLUMNS)
        writer.writeheader()
        for tx in ledger.search(month=month, start=start, end=end):
            writer.writerow(tx.fields())
            count += 1
    return count
