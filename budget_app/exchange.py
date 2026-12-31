"""CSV의 각 행을 거래 객체로 바꿔 가져오고, 거래를 CSV 행으로 내보낸다. 가져올 때는 거래를 묶음으로 나눠 처리한다"""

import csv
import os
from contextlib import contextmanager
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


# @contextmanager 덕분에 이 제너레이터를 with 문에서 쓸 수 있다
@contextmanager
def open_csv(source: Path):
    """내보낸 긴 필드도 읽을 수 있게 이 파일을 읽는 동안만 CSV 제한을 늘린다"""
    with source.open(encoding="utf-8-sig", newline="") as stream:
        previous = csv.field_size_limit()
        # CSV 쓰기에는 필드 길이 제한이 없어도 읽을 때는 긴 메모가 거부될 수 있다
        # UTF-8에서는 파일 전체 바이트 수가 가장 긴 필드의 문자 수보다 작을 수 없다
        # 이 제한은 다른 CSV 읽기에도 적용되므로 오류가 나도 finally에서 복원한다
        csv.field_size_limit(max(previous, os.fstat(stream.fileno()).st_size))
        try:
            # with 블록에 파일을 한 번 넘기고 멈춘다. 블록에서 예외가 나도 아래 finally가 실행된다
            yield stream
        finally:
            csv.field_size_limit(previous)


def csv_transactions(source: Path, ledger: Ledger) -> Iterator[Transaction]:
    """CSV 헤더를 검증하고 유효한 거래를 한 행씩 넘긴다. 오류에는 행 번호를 붙인다"""
    with open_csv(source) as stream:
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
    """CSV에서 읽은 거래를 512건씩 나눠 최신순으로 정렬한 뒤, 둘씩 합쳐 저장하고 가져온 건수를 반환한다"""
    with TemporaryDirectory(dir=ledger.files.directory) as folder:
        def part(index: int) -> Path:
            """가져오기 작업 중 정렬 묶음 하나를 저장할 임시 경로를 반환한다"""
            return Path(folder) / f"{index}.jsonl"

        rows = csv_transactions(source, ledger)
        count = parts = 0
        # islice는 현재 위치에서 최대 512건만 꺼낸다. := 로 저장한 묶음이 비면 반복을 끝낸다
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


def validate_export_target(target: Path, storage: tuple[Path, Path, Path]) -> None:
    """파일을 변경하지 않고 CSV 출력 경로가 예약 이름이나 저장 파일의 링크인지 검사한다"""
    if target.is_symlink() or (target.exists() and any(
        path.exists() and target.samefile(path) for path in storage
    )):
        raise ValueError("저장 파일이나 링크는 덮어쓸 수 없습니다. 다른 CSV 경로를 지정하세요.")

    # samefile은 현재 가계부와만 비교한다. 다른 가계부도 보호하려고 입력 경로와 실제 경로의 파일 이름을 검사한다
    reserved_names = {path.name.casefold() for path in storage}
    resolved = Path(os.path.realpath(target))
    if target.name.casefold() in reserved_names or resolved.name.casefold() in reserved_names:
        raise ValueError("가계부 저장 파일 이름은 사용할 수 없습니다. 다른 CSV 파일 이름을 지정하세요.")


def export_csv(target: Path, ledger: Ledger, *, month: str | None,
               start: str | None, end: str | None) -> int:
    """조회 기간의 거래를 CSV로 저장해 건수를 반환한다. 저장 파일 이름과 심볼릭 링크는 출력에 쓸 수 없다"""
    if month is not None:
        if start is not None or end is not None:
            raise ValueError("--month와 기간 옵션은 함께 사용할 수 없습니다.")
    elif start is None or end is None:
        raise ValueError("--month 또는 --from과 --to를 함께 지정하세요.")

    files = ledger.files
    validate_export_target(target, (files.transactions, files.categories, files.budgets))

    count = 0
    with atomic_text(target) as out:
        writer = csv.DictWriter(out, fieldnames=COLUMNS)
        writer.writeheader()
        for tx in ledger.search(month=month, start=start, end=end):
            writer.writerow(tx.fields())
            count += 1
    return count
