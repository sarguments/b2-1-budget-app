"""명령 구문, 대화형 질문, 화면 출력만 담당한다"""

import argparse
import csv
import sys
from functools import wraps
from itertools import islice
from pathlib import Path
from typing import Any, Callable, Iterable, NoReturn

from .exchange import COLUMNS, export_csv, import_csv
from .model import Transaction, positive
from .repository import LedgerFiles
from .service import Ledger, Summary


PROMPTS = {
    "date": "날짜(YYYY-MM-DD)", "type": "타입(income/expense)",
    "category": "카테고리", "amount": "금액(양수 정수)",
    "memo": "메모(선택)", "tags": "태그(쉼표 구분, 선택)",
}


def show_line(message: str, *, error: bool = False) -> None:
    """외부 입력은 화면에서만 이스케이프한다. 저장하거나 검색할 원문은 바꾸지 않는다"""
    if not message.isprintable():
        message = "".join(ch if ch.isprintable() else repr(ch)[1:-1] for ch in message)
    print(message, file=sys.stderr if error else sys.stdout)


def handle_errors(command: Callable[[], None]) -> Callable[[], int]:
    """모든 명령에 같은 오류 형식과 종료 코드를 적용한다"""
    @wraps(command)
    def run() -> int:
        """명령 성공은 0으로, 처리 가능한 예외는 오류와 힌트를 출력한 뒤 1로 돌려준다"""
        try:
            command()
            return 0
        except (KeyboardInterrupt, EOFError):
            reason, hint = "입력이 중단되었습니다.", "필수 값을 입력하고 선택 항목은 엔터로 넘기세요."
        except UnicodeError as exc:
            reason, hint = f"문자 인코딩 오류입니다. {exc}", "파일과 터미널을 UTF-8로 설정하세요."
        except OSError as exc:
            reason, hint = str(exc), "파일 경로, 접근 권한, 남은 용량을 확인하세요."
        except csv.Error as exc:
            reason, hint = f"CSV 읽기 오류: {exc}", "따옴표와 쉼표, 열 길이를 확인하세요."
        except ValueError as exc:
            reason, hint = str(exc), "입력값과 파일 형식을 확인하고 명령 뒤에 --help를 붙여 보세요."
        show_line(f"[오류] {reason}", error=True)
        show_line(f"[힌트] {hint}", error=True)
        return 1
    return run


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


def show_transactions(rows: Iterable[Transaction]) -> None:
    """거래를 한 건씩 표시하고 거래가 없으면 그 상태를 알린다"""
    seen = False
    for tx in rows:
        seen = True
        show_line(f"{tx.id} | {tx.date} | {tx.type} | {tx.category} | {tx.amount} | {tx.memo} | {','.join(tx.tags)}")
    if not seen:
        show_line("데이터 없음")


def show_summary(result: Summary, top: int) -> None:
    """월 합계와 예산 사용률, 지출 순위를 표시하고 초과 금액을 경고한다"""
    if not result.income and not result.expense:
        show_line("데이터 없음")
    show_line(f"총 수입: {result.income}원")
    show_line(f"총 지출: {result.expense}원")
    show_line(f"잔액: {result.income - result.expense}원")
    if result.budget is not None:
        show_line(f"예산: {result.budget}원 (사용률 {result.usage()})")
        if result.expense > result.budget:
            show_line(f"[경고] 예산 초과: {result.expense - result.budget}원")
    show_line(f"지출 TOP {top}")
    for index, (name, amount) in enumerate(result.ranking(top), 1):
        show_line(f"{index}) {name} {amount}원")


def category_command(ledger: Ledger, args: argparse.Namespace) -> None:
    """카테고리를 조회하거나 이름을 받아 실제 저장 목록을 바꾼다"""
    if args.action == "list":
        for name in sorted(ledger.categories):
            show_line(f"- {name}")
        return
    if args.name is not None and args.named is not None:
        raise ValueError("카테고리 이름은 한 번만 지정하세요.")
    name = args.name if args.name is not None else args.named
    if name is None:
        name = input("카테고리명: ")
    remove = args.action == "remove"
    ledger.change_category(name, remove=remove)
    show_line(f"[{'삭제' if remove else '저장'} 완료] category={name.strip()}")


@handle_errors
def main() -> None:
    """입력 인자를 해석하고 해당 가계부 명령을 실행한다"""
    args = build_parser().parse_args()
    ledger = Ledger(LedgerFiles(getattr(args, "data_dir", Path("data"))))
    if args.command == "category":
        category_command(ledger, args)
    elif args.command == "add":
        fields = {key: input(f"{label}: ") for key, label in PROMPTS.items()}
        show_line(f"[저장 완료] id={ledger.add(fields)}")
    elif args.command == "list":
        show_transactions(islice(ledger.transactions(), positive(args.limit, "개수")))
    elif args.command == "search":
        show_transactions(ledger.search(start=args.start, end=args.end, kind=args.type,
                                        category=args.category, query=args.q, tag=args.tag))
    elif args.command == "update":
        updates = {k: v for k, v in vars(args).items() if k in COLUMNS and v is not None}
        ledger.update(args.id, updates)
        show_line(f"[수정 완료] id={args.id}")
    elif args.command == "delete":
        ledger.delete(args.id)
        show_line(f"[삭제 완료] id={args.id}")
    elif args.command == "summary":
        show_summary(ledger.summary(args.month), positive(args.top, "순위 개수"))
    elif args.command == "budget":
        amount = positive(args.amount)
        ledger.set_budget(args.month, amount)
        show_line(f"[저장 완료] {args.month} 예산 {amount}원")
    elif args.command == "import":
        count = import_csv(args.source, ledger)
        show_line(f"[완료] imported={count}")
    elif args.command == "export":
        count = export_csv(args.out, ledger, month=args.month, start=args.start, end=args.end)
        show_line(f"[완료] {args.out} ({count}건)")
