"""가계부 명령을 실행하고 대화형 입력, 결과 출력과 오류 처리를 담당한다"""

import argparse
import csv
import sys
from functools import wraps
from itertools import islice
from pathlib import Path
from typing import Callable, Iterable

from .arguments import PROMPTS, build_parser
from .exchange import COLUMNS, export_csv, import_csv, validate_export_target
from .model import Transaction, positive
from .repository import LedgerFiles, ledger_paths
from .service import Ledger, Summary


def show_line(message: str, *, error: bool = False) -> None:
    """외부 입력은 화면에서만 이스케이프한다. 저장하거나 검색할 원문은 바꾸지 않는다"""
    if not message.isprintable():
        message = "".join(ch if ch.isprintable() else repr(ch)[1:-1] for ch in message)
    print(message, file=sys.stderr if error else sys.stdout)


def handle_errors(command: Callable[[], None]) -> Callable[[], int]:
    """모든 명령에 같은 오류 형식과 종료 코드를 적용한다"""
    @wraps(command)
    def run() -> int:
        """명령이 성공하면 0을 돌려준다. 처리할 수 있는 예외가 나면 오류와 힌트를 출력하고 1을 돌려준다"""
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
    """카테고리 목록을 보여 주거나, 이름을 받아 추가·삭제한다"""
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


# main을 감싸서 안에서 난 오류를 한곳에서 출력하고 종료 코드를 정한다
@handle_errors
def main() -> None:
    """입력 인자를 해석하고 해당 가계부 명령을 실행한다"""
    args = build_parser().parse_args()
    data_dir = getattr(args, "data_dir", Path("data"))
    if args.command == "export":
        # 초기화가 파일을 만들거나 빈 카테고리 파일의 링크를 교체하기 전에 출력 경로를 검사한다
        validate_export_target(args.out, ledger_paths(data_dir))
    ledger = Ledger(LedgerFiles(data_dir))
    if args.command == "category":
        # 목록을 보여 주거나 추가·삭제한다. 거래에서 쓰는 카테고리는 삭제를 막는다
        category_command(ledger, args)
    elif args.command == "add":
        # 입력 → Ledger.add → 값·카테고리 검사 → 최신순 병합 → 임시 파일로 원본 교체
        fields = {key: input(f"{label}: ") for key, label in PROMPTS.items()}
        show_line(f"[저장 완료] id={ledger.add(fields)}")
    elif args.command == "list":
        # 이미 최신순으로 저장된 파일을 앞에서부터 한 건씩 읽는다
        # islice는 요청한 건수에서 멈추므로 다음 거래까지 읽거나 검증하지 않는다
        show_transactions(islice(ledger.transactions(), positive(args.limit, "개수")))
    elif args.command == "search":
        # 끝까지 한 건씩 읽으며 모든 조건에 맞는 거래만 보여 준다
        show_transactions(ledger.search(start=args.start, end=args.end, kind=args.type,
                                        category=args.category, query=args.q, tag=args.tag))
    elif args.command == "update":
        # 기존 거래 찾기 → 바꿀 값만 덮어써 다시 검사 → 원래 거래를 빼고 병합 → 교체
        updates = {k: v for k, v in vars(args).items() if k in COLUMNS and v is not None}
        ledger.update(args.id, updates)
        show_line(f"[수정 완료] id={args.id}")
    elif args.command == "delete":
        # 해당 ID만 빼고 나머지를 다시 저장한다. 없는 ID면 원본을 그대로 둔다
        ledger.delete(args.id)
        show_line(f"[삭제 완료] id={args.id}")
    elif args.command == "summary":
        # 그달 거래를 한 건씩 더해 합계만 남기고 예산과 비교한다
        show_summary(ledger.summary(args.month), positive(args.top, "순위 개수"))
    elif args.command == "budget":
        # 그달 예산을 추가하거나 바꿔 budgets.jsonl에 저장한다
        amount = positive(args.amount)
        ledger.set_budget(args.month, amount)
        show_line(f"[저장 완료] {args.month} 예산 {amount}원")
    elif args.command == "import":
        # CSV를 한 행씩 검사 → 512건씩 정렬 → 병합 → 교체. 한 행이라도 틀리면 장부는 그대로다
        count = import_csv(args.source, ledger)
        show_line(f"[완료] imported={count}")
    elif args.command == "export":
        # 기간에 맞는 거래를 찾아 임시 파일에 CSV로 쓴 뒤 출력 파일로 교체한다
        count = export_csv(args.out, ledger, month=args.month, start=args.start, end=args.end)
        show_line(f"[완료] {args.out} ({count}건)")
