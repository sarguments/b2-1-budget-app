"""가계부 거래 데이터의 구조와 입력 검증 기준"""

import re
from dataclasses import dataclass
from datetime import date
from typing import Mapping
from uuid import uuid4


def valid_date(value: str) -> str:
    """실제 달력에 있는 YYYY-MM-DD면 입력 문자열을 반환하고, 아니면 ValueError를 발생시킨다"""
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            date.fromisoformat(value)
            return value
        except ValueError:
            pass
    raise ValueError("날짜는 실제 달력에 있는 YYYY-MM-DD로 입력하세요. 예: 2024-02-29")


def valid_month(value: str) -> str:
    """그 달의 1일을 검증해 유효한 YYYY-MM 문자열만 반환한다"""
    try:
        valid_date(f"{value}-01")
    except ValueError:
        raise ValueError("월은 YYYY-MM으로 입력하세요. 예: 2024-02") from None
    return value


def positive(value: str, label: str = "금액") -> int:
    """ASCII 십진수로 적힌 양수를 정수로 바꾸고, 0이나 잘못된 입력은 거절한다"""
    if value.isascii() and value.isdecimal():
        number = int(value)
        if number > 0:
            return number
    raise ValueError(f"{label}은 0보다 큰 정수로 입력하세요.")


def category_name(name: str) -> str:
    """제어 문자가 없고 비어 있지 않은 이름의 양 끝 공백을 제거한다"""
    if not isinstance(name, str) or not name.strip() or not name.isprintable():
        raise ValueError("카테고리 이름은 공백이나 제어 문자 없이 입력하세요.")
    return name.strip()


# dataclass가 필드로 생성자를 만들고, frozen=True는 검증을 마친 거래의 필드 재할당을 막는다.
@dataclass(frozen=True)
class Transaction:
    """가계부에 적는 수입 또는 지출 한 건. 주석에 나오는 '거래'는 이 객체를 말한다"""
    id: str
    date: str
    type: str
    category: str
    amount: int
    memo: str = ""
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """거래 생성 시 날짜, 거래 종류, 금액과 필드 형식을 확인한다"""
        valid_date(self.date)
        if self.type not in ("income", "expense"):
            raise ValueError("타입은 income 또는 expense로 입력하세요.")
        if category_name(self.category) != self.category:
            raise ValueError("카테고리 이름의 양 끝 공백을 지워 주세요.")
        if type(self.amount) is not int or self.amount <= 0:
            raise ValueError("금액은 양의 정수여야 합니다.")
        if not isinstance(self.id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", self.id):
            raise ValueError("거래 ID를 확인하세요.")
        if not isinstance(self.memo, str) or not isinstance(self.tags, tuple):
            raise ValueError("메모와 태그 형식을 확인하세요.")
        for tag in self.tags:
            if not isinstance(tag, str) or not tag.strip() or "," in tag or not tag.isprintable():
                raise ValueError("태그를 쉼표로 구분해 입력하세요.")

    @classmethod
    def from_fields(cls, fields: Mapping[str, str], tx_id: str | None = None) -> "Transaction":
        """문자열 입력을 저장 가능한 정수와 태그 묶음으로 바꾼다"""
        # 여기서 거래가 만들어지면 __post_init__ 검사가 자동으로 실행된다
        return cls(
            id=tx_id if tx_id is not None else f"TX-{uuid4().hex}",
            date=fields["date"].strip(),
            type=fields["type"].strip(),
            category=category_name(fields["category"]),
            amount=positive(fields["amount"].strip()),
            memo=fields.get("memo", ""),
            tags=tuple(t.strip() for t in fields.get("tags", "").split(",") if t.strip()),
        )

    def fields(self) -> dict[str, str]:
        """ID를 제외한 여섯 열. 부분 수정과 CSV 내보내기가 공유한다"""
        return {
            "date": self.date, "type": self.type, "category": self.category,
            "amount": str(self.amount), "memo": self.memo, "tags": ",".join(self.tags),
        }
