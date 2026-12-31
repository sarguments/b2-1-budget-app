"""거래를 관리하고 등록된 카테고리인지 확인하며 월별 수입과 지출을 집계한다"""

from collections import Counter
from dataclasses import dataclass, field
from heapq import merge
from operator import attrgetter
from typing import Iterable, Iterator, Mapping

from .model import Transaction, category_name, valid_date, valid_month
from .repository import LedgerFiles, iter_transactions, write_transactions


def newest_first(first: Iterable[Transaction],
                 second: Iterable[Transaction]) -> Iterator[Transaction]:
    """이미 정렬된 두 입력을 병합한다. 날짜가 같으면 첫 번째 입력의 거래가 먼저 나온다"""
    return merge(first, second, key=attrgetter("date"), reverse=True)


@dataclass
class Summary:
    budget: int | None
    income: int = 0
    expense: int = 0
    by_category: Counter[str] = field(default_factory=Counter)

    def ranking(self, top: int) -> list[tuple[str, int]]:
        """지출이 큰 순으로 상위 항목을 뽑고 동률이면 이름순으로 정렬한다"""
        return sorted(self.by_category.items(), key=lambda item: (-item[1], item[0]))[:top]

    def usage(self) -> str:
        """소수 첫째 자리까지 표시한다. 경고 여부는 반올림 전 금액으로 판단한다"""
        if self.budget is None:
            return ""
        tenths = (self.expense * 1000 + self.budget // 2) // self.budget
        return f"{tenths // 10}.{tenths % 10}%"


class Ledger:
    def __init__(self, files: LedgerFiles) -> None:
        """거래 저장소를 연결하고 등록된 카테고리 목록을 읽는다"""
        self.files = files
        self.categories = files.read_categories()

    def require_category(self, name: str) -> None:
        """목록에 없는 카테고리 이름은 ValueError로 거절한다"""
        if name not in self.categories:
            raise ValueError(f"등록되지 않은 카테고리입니다: {name}. category add로 먼저 등록하세요.")

    def change_category(self, name: str, *, remove: bool) -> None:
        """카테고리를 추가하거나 삭제한다. 거래에서 쓰는 카테고리는 삭제할 수 없다"""
        name = category_name(name)
        if remove:
            self.require_category(name)
            if any(tx.category == name for tx in self.transactions()):
                raise ValueError("사용 중인 카테고리입니다. 해당 거래를 먼저 옮기거나 삭제하세요.")
            updated = self.categories - {name}
        else:
            if name in self.categories:
                raise ValueError("이미 등록된 카테고리입니다. category list로 확인하세요.")
            updated = self.categories | {name}
        self.files.save_categories(updated)
        self.categories = updated

    def transactions(self) -> Iterator[Transaction]:
        """저장된 거래의 카테고리를 확인하며 한 건씩 넘긴다"""
        for tx in iter_transactions(self.files.transactions):
            self.require_category(tx.category)
            yield tx

    def parse(self, fields: Mapping[str, str], tx_id: str | None = None) -> Transaction:
        """입력 필드로 거래를 만들고 카테고리가 등록되어 있는지 확인한다"""
        tx = Transaction.from_fields(fields, tx_id)
        self.require_category(tx.category)
        return tx

    def _except_id(self, tx_id: str) -> Iterator[Transaction]:
        """찾지 못했거나 ID가 중복되면 교체를 중단해 원본을 남긴다"""
        found = False
        for tx in self.transactions():
            if tx.id != tx_id:
                yield tx
            elif found:
                raise ValueError("저장 파일에 거래 ID가 중복됩니다. 원본을 확인하세요.")
            else:
                found = True
        if not found:
            raise ValueError("없는 거래 ID입니다. list로 ID를 확인하세요.")

    def add_sorted(self, new: Iterable[Transaction]) -> None:
        """이미 정렬된 새 거래를 기존 거래와 병합해 최신순으로 저장한다"""
        write_transactions(self.files.transactions, newest_first(new, self.transactions()))

    def add(self, fields: Mapping[str, str]) -> str:
        """유효한 거래를 저장하고 생성된 ID를 반환한다"""
        tx = self.parse(fields)
        self.add_sorted([tx])
        return tx.id

    def update(self, tx_id: str, changes: Mapping[str, str]) -> None:
        """지정된 필드만 바꾸고 ID는 유지한다. 바뀐 날짜에 맞춰 다시 정렬해 저장한다"""
        if not changes:
            raise ValueError("수정할 값을 하나 이상 입력하세요. 예: --amount 1200")
        old = next((tx for tx in self.transactions() if tx.id == tx_id), None)
        if old is None:
            raise ValueError("없는 거래 ID입니다. list로 ID를 확인하세요.")
        # 같은 항목이 있으면 뒤쪽 changes 값이 이긴다. 그래서 지정한 값만 바뀐다
        updated = self.parse({**old.fields(), **changes}, tx_id)
        rows = newest_first([updated], self._except_id(tx_id))
        write_transactions(self.files.transactions, rows)

    def delete(self, tx_id: str) -> None:
        """지정한 ID의 거래를 제외하고 저장한다. ID가 없거나 중복이면 원본을 남긴다"""
        write_transactions(self.files.transactions, self._except_id(tx_id))

    def search(self, *, start: str | None = None, end: str | None = None,
               category: str | None = None, kind: str | None = None,
               query: str | None = None, tag: str | None = None,
               month: str | None = None) -> Iterator[Transaction]:
        """주어진 조건을 모두 만족하는 거래를 최신순으로 한 건씩 넘긴다"""
        for day in (start, end):
            if day is not None:
                valid_date(day)
        if start and end and start > end:
            raise ValueError("시작일은 종료일보다 늦을 수 없습니다.")
        if month is not None:
            valid_month(month)
        if category is not None:
            self.require_category(category)
        for tx in self.transactions():
            if (start and tx.date < start) or (end and tx.date > end):
                continue
            if month and tx.date[:7] != month:
                continue
            if (category and category != tx.category) or (kind and kind != tx.type):
                continue
            if query and query.casefold() not in tx.memo.casefold():
                continue
            if tag is not None and tag not in tx.tags:
                continue
            yield tx

    def set_budget(self, month: str, amount: int) -> None:
        """유효한 월의 예산 금액을 추가하거나 기존 금액을 교체한다"""
        budgets = self.files.read_budgets()
        budgets[valid_month(month)] = amount
        self.files.save_budgets(budgets)

    def summary(self, month: str) -> Summary:
        """지정한 월의 수입·지출과 카테고리별 지출 합계를 반환한다"""
        result = Summary(self.files.read_budgets().get(month))
        for tx in self.search(month=month):
            if tx.type == "income":
                result.income += tx.amount
            else:
                result.expense += tx.amount
                result.by_category[tx.category] += tx.amount
        return result
