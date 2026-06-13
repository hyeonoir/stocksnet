# stocksnet

투자 리서치와 향후 에이전트 투자 어드바이저리 프로젝트를 위한 로컬 데이터 도구 모음입니다.

## 준비

프로젝트 루트의 `.env`에 다음 값이 있어야 합니다.

```dotenv
TOSS_API_KEY=...
TOSS_SECRET_TOKEN=...
```

계좌가 여러 개라면 `TOSS_ACCOUNT_SEQ=1`처럼 기본 계좌를 추가하거나 명령 실행 시 `--account`를 넘기세요.

## 사용 예시

계좌 목록:

```bash
uv run python scripts/toss_invest.py accounts
```

현재 포트폴리오:

```bash
uv run python scripts/toss_invest.py portfolio --with-market-data
```

에이전트나 자동화용 JSON 출력:

```bash
uv run python scripts/toss_invest.py --format json portfolio --with-market-data
uv run python scripts/toss_invest.py --format json quote 005930 AAPL
```

종목/시세 조회:

```bash
uv run python scripts/toss_invest.py stocks 005930 AAPL
uv run python scripts/toss_invest.py prices 005930,AAPL
uv run python scripts/toss_invest.py warnings 005930
uv run python scripts/toss_invest.py candles 005930 --interval 1d --count 30
```

에이전트 최적화 문서는 [docs/toss-invest-agent.md](/Users/hyeon/projects/stocksnet/docs/toss-invest-agent.md)를 참고하세요.

## EODHD 리서치 데이터

`.env`에 `EODHD_API_KEY`가 있으면 EODHD의 가격, 펀더멘털, 매크로, 뉴스/센티먼트 데이터를 조회할 수 있습니다.

```bash
uv run python scripts/eodhd.py quote AAPL.US MSFT.US
uv run python scripts/eodhd.py eod AAPL.US --from 2024-01-01
uv run python scripts/eodhd.py fundamentals AAPL.US --filter Highlights
uv run python scripts/eodhd.py macro USA --indicators gdp_growth_annual inflation_consumer_prices_annual unemployment_total_percent
uv run python scripts/eodhd.py news --symbol AAPL.US --limit 20
uv run python scripts/eodhd.py equity-dossier AAPL.US --days 365
```

에이전트 최적화 문서는 [docs/eodhd-agent.md](/Users/hyeon/projects/stocksnet/docs/eodhd-agent.md)를 참고하세요.

## 문제 해결

`HTTP 403 Forbidden`과 함께 `IP address not allowed`가 나오면 현재 실행 환경의 공인 IP가 토스증권 Open API 허용 목록에 등록되어 있지 않은 상태입니다. 토스증권 WTS의 Open API 설정에서 이 머신의 IP를 허용한 뒤 다시 실행하세요.
