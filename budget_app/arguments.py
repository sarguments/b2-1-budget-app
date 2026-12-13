"""가계부 명령과 옵션의 이름, 입력 형식, 도움말을 정의한다"""

import argparse
from pathlib import Path
from typing import Any, NoReturn


PROMPTS = {
    "date": "날짜(YYYY-MM-DD)", "type": "타입(income/expense)",
    "category": "카테고리", "amount": "금액(양수 정수)",
    "memo": "메모(선택)", "tags": "태그(쉼표 구분, 선택)",
}


class Parser(argparse.ArgumentParser):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """옵션 약칭을 금지하고 저장 폴더 옵션을 추가한다"""
        super().__init__(*args, allow_abbrev=False, **kwargs)
        self.add_argument("--data-dir", type=Path, default=argparse.SUPPRESS,
                          help="저장 폴더 (기본: ./data)")

    def error(self, message: str) -> NoReturn:
        """인자 오류를 공통 오류 처리기가 받을 수 있는 ValueError로 전달한다"""
        raise ValueError(f"명령 인자를 확인하세요. {message}")


def date_options(parser: argparse.ArgumentParser) -> None:
    """양 끝 날짜를 포함하는 조회 기간 옵션을 추가한다"""
    parser.add_argument("--from", dest="start", help="시작일 YYYY-MM-DD (포함)")
    parser.add_argument("--to", dest="end", help="종료일 YYYY-MM-DD (포함)")


def build_parser() -> Parser:
    """가계부 하위 명령과 각 명령의 인자를 정의한 파서를 반환한다"""
    root = Parser(prog="python -m budget_app", description="나만의 용돈 기입장")
    commands = root.add_subparsers(dest="command", required=True)
    commands.add_parser("add", help="거래 추가", description="날짜, 타입, 카테고리, 금액, 메모, 태그를 차례대로 입력합니다.")
    listing = commands.add_parser("list", help="최신 거래 보기")
    listing.add_argument("--limit", default="20", help="출력 개수 (기본 20)")
    search = commands.add_parser("search", help="모든 조건에 맞는 거래 찾기")
    date_options(search)
    search.add_argument("--type", choices=("income", "expense"))
    search.add_argument("--category", help="등록된 카테고리")
    search.add_argument("--q", help="메모에 포함된 단어")
    search.add_argument("--tag", help="태그 하나")

    update = commands.add_parser("update", help="지정한 필드만 수정")
    update.add_argument("--id", required=True, help="거래 ID")
    for field, prompt in PROMPTS.items():
        update.add_argument("--" + field, help=prompt)
    delete = commands.add_parser("delete", help="거래 삭제")
    delete.add_argument("--id", required=True, help="거래 ID")

    category = commands.add_parser("category", help="카테고리 관리")
    actions = category.add_subparsers(dest="action", required=True)
    actions.add_parser("list", help="카테고리 목록")
    for action, label in (("add", "추가"), ("remove", "삭제")):
        sub = actions.add_parser(action, help=label)
        sub.add_argument("name", nargs="?", help="카테고리명 (생략 시 대화형)")
        sub.add_argument("--name", dest="named", help="카테고리명")

    summary = commands.add_parser("summary", help="월별 합계와 예산 사용률")
    summary.add_argument("--month", required=True, help="YYYY-MM")
    summary.add_argument("--top", default="3", help="지출 순위 개수 (기본 3)")
    budget = commands.add_parser("budget", help="월 예산 관리")
    setup = budget.add_subparsers(dest="action", required=True).add_parser("set", help="예산 설정")
    setup.add_argument("--month", required=True, help="YYYY-MM")
    setup.add_argument("--amount", required=True, help="예산 금액 (양수 정수)")

    load = commands.add_parser("import", help="CSV에서 거래 가져오기")
    load.add_argument("--from", dest="source", type=Path, required=True, help="입력 CSV")
    save = commands.add_parser("export", help="월 또는 기간별 CSV 저장",
                               description="--month 또는 --from과 --to를 함께 지정하세요.")
    save.add_argument("--out", type=Path, required=True, help="출력 CSV")
    save.add_argument("--month", help="YYYY-MM")
    date_options(save)
    return root
