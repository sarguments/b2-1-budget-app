# 나만의 용돈 기입장

터미널에서 수입과 지출을 기록하고 한 달에 얼마를 썼는지 확인하는 개인용 가계부다.

## 식비 7,500원 기록하고 조회하기

이 README가 있는 폴더에서 터미널을 연다.
기존 가계부와 분리한 임시 폴더(`DEMO_DIR`)에 점심값을 기록한다. 거래를 삭제할 때까지 같은 터미널에서 실행한다.

**실행 환경:** Python 3.10 이상.

```sh
DEMO_DIR="$(mktemp -d)"
python -m budget_app --data-dir "$DEMO_DIR" add
```

`add`가 날짜부터 태그까지 차례로 물으면 `:` 오른쪽의 값만 입력한다. 메모와 태그는 엔터로 건너뛸 수 있다.

```text
날짜(YYYY-MM-DD): 2024-02-29
타입(income/expense): expense
카테고리: food
금액(양수 정수): 7500
메모(선택): 김치찌개
태그(쉼표 구분, 선택): 점심,회사
[저장 완료] id=TX-…
```

`list`로 방금 저장한 거래를 확인한다.

```sh
python -m budget_app --data-dir "$DEMO_DIR" list
```

목록에 다음 한 줄이 나온다. `TX-…`는 거래 ID를 줄여 쓴 예시다. 수정·삭제에는 화면에 나온 **전체 ID**를 쓴다.

```text
TX-… | 2024-02-29 | expense | food | 7500 | 김치찌개 | 점심,회사
```

금액은 **원 단위의 양의 정수**로 입력한다. 지출도 `-7500`이 아니라 `7500`으로 적는다. 거래 타입은 지출이면 `expense`, 수입이면 `income`이다.

## 월 예산과 지출 비교하기

2024년 2월 예산을 6,000원으로 설정하고 `summary`로 그달의 지출을 확인한다.

```sh
python -m budget_app --data-dir "$DEMO_DIR" budget set --month 2024-02 --amount 6000
python -m budget_app --data-dir "$DEMO_DIR" summary --month 2024-02 --top 3
```

수입 없이 7,500원을 썼으므로 잔액(총수입 − 총지출)은 -7,500원이다. 예산 사용률은 `7,500 ÷ 6,000 × 100 = 125.0%`이고, 초과액은 `7,500 − 6,000 = 1,500원`이다. 화면에는 `[경고] 예산 초과: 1500원`이 표시된다.

## CSV로 내보내고 거래 삭제하기

2월 거래를 CSV(쉼표로 열을 구분하는 표 파일)로 내보내고 내용을 확인한다.

```sh
python -m budget_app --data-dir "$DEMO_DIR" export --out "$DEMO_DIR/feb.csv" --month 2024-02
cat "$DEMO_DIR/feb.csv"
```

CSV의 첫 줄 아래에 식비 한 건이 나온다. 거래를 삭제하려면 아래 `DEMO_ID`에 앞서 `list`로 확인한 전체 ID를 넣는다.

```sh
DEMO_ID='여기에-목록에서-확인한-전체-ID'
python -m budget_app --data-dir "$DEMO_DIR" delete --id "$DEMO_ID"
python -m budget_app --data-dir "$DEMO_DIR" list
cat "$DEMO_DIR/feb.csv"
```

삭제 후 목록에는 `데이터 없음`이 표시되고, 앞서 내보낸 CSV에는 거래 한 건이 그대로 남는다.

위 예제를 처음부터 끝까지 실행한 화면이다. 터미널이 CSV를 표로 보여 줘서 `tags` 칸의 따옴표는 화면에 보이지 않는다.

![README 예제 실행 화면](docs/assets/readme-example-run.png)

## 조회와 변경

`python -m budget_app --help`로 전체 명령을 확인한다. 개별 명령과 하위 명령에도 `--help`를 붙일 수 있다. 아래 예시는 기본 폴더 `./data`를 사용한다. 앞서 만든 임시 폴더를 계속 쓰려면 `budget_app` 바로 뒤에 `--data-dir "$DEMO_DIR"`를 넣는다.

```sh
python -m budget_app list --limit 5
python -m budget_app search --from 2024-02-01 --to 2024-02-29 --type expense --category food --q 찌개 --tag 회사
```

- `list`는 기본 20건, `search`는 일치하는 거래 전부를 최신 날짜부터 보여준다. 같은 날은 마지막으로 추가하거나 수정한 거래가 먼저 나온다.
- 검색 조건은 필요한 옵션만 골라 쓴다. 여러 조건을 주면 **모두** 맞아야 한다. 날짜는 양 끝을 포함한다. 메모는 대소문자 구분 없이 일부만 일치해도 되고, 태그는 한 항목이 정확히 일치해야 한다.
- 메모에 줄바꿈이나 탭 같은 제어 문자가 있으면 화면에만 `\n`, `\t`처럼 표시한다. 검색·저장·CSV 내보내기에는 원래 메모를 쓴다.
- 같은 월에 예산을 다시 설정하면 이전 값을 바꾼다. 총지출이 예산과 같으면 경고하지 않는다. 지출 순위의 기본값은 3개이며 같은 금액은 카테고리 이름순이다.

수정은 **옵션 방식**이다. 아래의 ID 값은 실제 ID로 바꾼다. `--date`, `--type`, `--category`, `--amount`, `--memo`, `--tags` 중 지정한 값만 바뀐다. 메모나 태그를 지울 때는 빈 문자열을 전달한다. 삭제는 되돌릴 수 없다.

```sh
ID='여기에-전체-ID'
python -m budget_app update --id "$ID" --amount 8000 --tags "점심,한식" --memo ""
python -m budget_app delete --id "$ID"
```

## 카테고리 관리

`category list`로 등록된 카테고리를 확인한다. 첫 예제의 `food`는 기본 목록에 있다. 목록에 없는 카테고리는 `category add <이름>`으로 추가한다.

```sh
python -m budget_app category list
python -m budget_app category add 교통비
python -m budget_app category remove 교통비
```

`category add`와 `category remove`는 이름을 생략하면 직접 물어본다. `--name 교통비`처럼 지정해도 된다. 사용 중인 카테고리는 거래를 다른 곳으로 옮기거나 삭제한 뒤 지울 수 있다.

## CSV 가져오기와 내보내기

```sh
python -m budget_app export --out feb.csv --month 2024-02
python -m budget_app export --out days.csv --from 2024-02-28 --to 2024-02-29
python -m budget_app --data-dir ./practice import --from feb.csv
```

내보낼 때 월 하나 또는 시작일·종료일 쌍을 선택한다. 조건에 맞는 행이 없어도 헤더는 쓴다. **기존 출력 파일은 교체되므로 새 경로를 권장한다.**

다른 가계부를 덮어쓰지 않도록 `--out`에는 어느 폴더에서든 `transactions.jsonl`, `categories.jsonl`, `budgets.jsonl`을 쓸 수 없다. 파일이 아직 없어도 같은 제한이 적용되며 대소문자는 구분하지 않는다. 일반 파일은 `feb.csv`처럼 확장자를 붙이거나 `feb`처럼 생략해도 CSV로 저장된다.

출력 파일 자체가 심볼릭 링크(다른 경로를 가리키는 링크)이거나 현재 가계부의 저장 파일과 같은 파일이면 내보내지 않는다. 같은 파일에 다른 이름을 붙인 하드 링크와, 저장 경로가 심볼릭 링크일 때 그 링크가 가리키는 파일도 해당한다. 이 제한을 어긴 경로는 저장소 초기화 전에 거부하므로 새 저장 폴더를 만들거나 빈 카테고리 파일을 채우지 않는다.

UTF-8 CSV에 헤더가 필요하다. 가져올 때 첫 줄 맨 앞의 BOM(일부 프로그램이 UTF-8 파일 앞에 붙이는 표시 문자)도 허용한다.

```csv
date,type,category,amount,memo,tags
2024-02-01,income,salary,500000,월급,
2024-02-29,expense,food,7500,"김치찌개, 공깃밥","점심,회사"
```

| 열 | 필수 | 규칙 |
| --- | --- | --- |
| date | 예 | 실제 날짜, YYYY-MM-DD |
| type | 예 | income(수입) 또는 expense(지출) |
| category | 예 | 가져올 가계부에 등록된 이름 |
| amount | 예 | 쉼표·소수점 없이 양의 정수 |
| memo | 아니요 | 문자열. 쉼표가 있으면 큰따옴표로 감싸기 |
| tags | 아니요 | 쉼표로 구분한 태그. 여러 개면 큰따옴표로 감싸기 |

선택 열은 헤더에서 생략할 수 있다. 헤더에 넣었다면 값이 없어도 그 칸은 비워 둔다. 알 수 없는 열이나 중복 열은 받지 않는다. 한 행이라도 유효하지 않으면 전체 가져오기를 취소한다. 같은 날짜끼리는 CSV의 행 순서를 유지하며 기존 거래보다 먼저 표시한다.

**긴 메모를 다시 가져올 때** Python의 기본 CSV 읽기 설정에서는 한 칸이 131,072자를 넘으면 오류가 난다. 예를 들어 131,073자짜리 메모는 내보내기에 성공해도 기본 설정으로는 다시 읽을 수 없다. 이 프로그램은 파일을 읽는 동안에만 필요에 따라 제한을 파일 크기까지 늘린다. 가져오기에 실패해도 원래 설정으로 되돌린다.

CSV에는 거래 ID, 예산, 카테고리 목록이 들어가지 않는다. **같은 파일을 두 번 가져오면 새 ID로 두 번 등록된다.** 다른 사람이 준 CSV를 스프레드시트로 열 때는 메모 등을 텍스트로 취급한다.

## 저장 파일과 실패 처리

기본 위치는 명령을 실행한 폴더 아래 `./data`이다. 처음 실행할 때 UTF-8 JSONL 파일 세 개를 만든다. 한 줄은 JSON 객체 하나다.

| 파일 | 저장하는 내용 |
| --- | --- |
| `transactions.jsonl` | 거래 ID, 날짜, 타입, 카테고리, 정수 금액, 메모, 태그 배열. 날짜 내림차순 |
| `categories.jsonl` | 한 줄에 이름 하나. 예: `{"name":"food"}` |
| `budgets.jsonl` | 한 줄에 한 달 예산. 예: `{"month":"2024-02","amount":6000}` |

카테고리 파일이 비어 있으면 다음 실행 때 `food`, `transport`, `rent`, `salary`, `etc`를 만든다. 오류가 나면 원인과 힌트를 표준 오류로 보내고 0이 아닌 코드로 종료한다. 정상 종료 코드는 0이다.

쓸 때에는 같은 폴더의 임시 파일에 끝까지 기록한 뒤 `os.replace`로 한 번에 바꿔 끼운다. 그래서 반만 쓰인 파일이 남지 않는다. 중간에 오류가 나면 원본을 남긴다. 파일을 직접 편집하면 날짜 순서나 형식이 어긋날 수 있다. **동시 수정용 잠금과 자동 백업은 없다.** 같은 폴더에는 한 번에 한 명령만 실행하고, 백업할 때는 앱을 멈춘 뒤 세 파일을 함께 복사한다.

## 코드를 읽는 순서

1. 진입 파일인 [`budget_app/__main__.py`](budget_app/__main__.py)가 `cli.py`의 `main`을 호출한다. [`arguments.py`](budget_app/arguments.py)는 명령과 옵션을 정의하고, `cli.py`는 입력을 받아 실행하고 결과를 보여 준다. `@handle_errors`는 데코레이터(함수 위에 붙여 기능을 덧씌우는 문법)로, 명령마다 같은 예외 처리를 반복하지 않도록 오류 메시지와 종료 코드를 한곳에서 정한다.
2. `model.py`의 `Transaction`은 한 건의 거래다. `@dataclass`가 필드 목록으로 생성자를 만들고, 생성자는 `__post_init__`을 호출해 입력을 검사한다. `frozen=True`를 지정해 생성 후 금액 같은 필드를 직접 바꿀 수 없게 했다. 예를 들어 금액은 `int`, 태그는 `tuple[str, ...]`이다. 타입 힌트는 예상하는 값의 종류를 보여 주고, 실제 입력 검사는 별도 함수가 한다.
3. `service.py`의 `Ledger`는 등록된 카테고리인지 확인하고 검색·변경·합계를 처리한다. 월별 요약은 거래 목록 대신 합계와 카테고리별 합계만 남긴다.
4. `repository.py`의 `iter_transactions(path) -> Iterator[Transaction]`은 `yield`에서 한 건씩 넘기고 다음 요청까지 멈춘다. 쓰는 쪽에서 날짜순으로 병합해 두므로 `list --limit 5`는 여섯 번째 줄의 UTF-8 디코딩이나 거래 검증까지 진행하지 않는다. 대신 단건을 바꿀 때도 파일을 다시 써야 한다.
5. `exchange.py`는 `islice(rows, 512)`로 CSV에서 최대 512행씩 꺼내 정렬하고 임시 파일 두 개씩을 병합한다. 큰 CSV도 한 번에 메모리에 올리지 않으려고 나눠 정렬한 뒤 합치는 방식이다. 예를 들어 1,100행은 512·512·76행으로 나눠 정렬하고, 처음 두 묶음을 합친 뒤 나머지 76행과 합친다. 마지막에 기존 거래와 한 번 더 병합한다.

### 같은 `yield`가 두 곳에서 다르게 쓰이는 이유

`list --limit 5`를 실행하면 `islice`가 거래를 최대 다섯 건 요청한다. `iter_transactions`는 요청할 때마다 `yield tx`로 거래 한 건을 건네고 멈춘다. 다음 요청이 오면 멈춘 자리에서 이어 읽는다.

`@contextmanager`는 한 번만 `yield`하는 함수를 `with` 문에서 쓸 수 있게 만드는 데코레이터다. `with open_csv(source) as stream`에서 제어가 오가는 순서를 보면 차이가 드러난다.

1. **진입** — `open_csv`가 파일을 열고 CSV의 기존 길이 제한을 기억한다.
2. **사용** — `yield stream`에서 함수가 멈춘다. `as stream`으로 받은 파일을 `csv.DictReader`가 읽는다.
3. **종료** — 마지막 행까지 읽거나 잘못된 행에서 예외가 나면 `finally`가 길이 제한을 복원하고 파일이 닫힌다.

쓰는 쪽의 `atomic_text`도 같은 구조다. 예를 들어 거래를 수정하다가 임시 파일 쓰기에 실패하면 `os.replace`까지 도달하지 않고 `finally`에서 임시 파일만 지운다. 다음 조회에는 수정 전 거래가 그대로 보인다.

## 테스트

**직접 확인할 항목:** 위 예제로 첫 거래를 입력하고 목록, 월별 요약, CSV 내보내기와 삭제 결과를 확인한다.

테스트는 실제 가계부가 아닌 임시 폴더에서 실행한다.

```sh
python -m unittest discover -v
```
