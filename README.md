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

`.env`에 `EODHD_API_KEY`가 있으면 EODHD의 가격, 펀더멘털, 매크로, 뉴스/센티먼트/word-weight 데이터를 조회하고 뉴스 분석 패킷을 만들 수 있습니다.

```bash
uv run python scripts/eodhd.py quote AAPL.US MSFT.US
uv run python scripts/eodhd.py eod AAPL.US --from 2024-01-01
uv run python scripts/eodhd.py fundamentals AAPL.US --filter Highlights
uv run python scripts/eodhd.py macro USA --indicators gdp_growth_annual inflation_consumer_prices_annual unemployment_total_percent
uv run python scripts/eodhd.py news --symbol AAPL.US --limit 20
uv run python scripts/eodhd.py news-analysis AAPL.US --days 90 --news-limit 50
uv run python scripts/eodhd.py equity-dossier AAPL.US --days 365
```

에이전트 최적화 문서는 [docs/eodhd-agent.md](/Users/hyeon/projects/stocksnet/docs/eodhd-agent.md)를 참고하세요.

## 확장 뉴스 소스와 수동 입력

`TradingAgents`의 Alpha Vantage, Yahoo/yfinance, StockTwits, Reddit 접근 아이디어를 `stocksnet`의 표준 뉴스 분석 스키마로 통합하는 보조 CLI가 있습니다. EODHD 외에도 GDELT, SEC EDGAR, 공식 RSS, 수동 JSON/JSONL 입력을 같은 `news.analysis`로 합칠 수 있습니다.

```bash
uv run python scripts/news_sources.py list-sources
uv run python scripts/news_sources.py fetch NVDA.US --sources stocktwits reddit gdelt sec rss --days 14 --output data/nvda-news-bundle.json
uv run python scripts/news_sources.py manual-template NVDA.US
uv run python scripts/advisor.py analyze NVDA.US --fetch-eodhd --news-json data/nvda-news-bundle.json
```

운영 설명은 [docs/news-sources.md](/Users/hyeon/projects/stocksnet/docs/news-sources.md)를 참고하세요.

## Fed/FRED 매크로 데이터

`.env`에 `FRED_API_KEY`가 있으면 FRED 시계열과 Federal Reserve 공식 FOMC 문서를 수집할 수 있습니다.

```bash
uv run python scripts/fed.py fred-series FEDFUNDS DGS2 DGS10 T10Y2Y --from 2024-01-01
uv run python scripts/fed.py fomc-docs --year 2026
uv run python scripts/fed.py fed-dossier --as-of 2026-06-13 --from 2025-06-13 --year 2026
```

어드바이저리 CLI에서 함께 사용:

```bash
uv run python scripts/advisor.py analyze AAPL.US --fetch-eodhd --fetch-fed --fed-year 2026
```

운영 설명은 [docs/fed-agent.md](/Users/hyeon/projects/stocksnet/docs/fed-agent.md)를 참고하세요.

## 구조화 투자 어드바이저리

`TradingAgents`의 장점 중 구조화 출력, 데이터 품질 게이트, 역할별 evidence packet, 포트폴리오 리스크 게이트를 우선 반영한 read-only 어드바이저리 CLI가 있습니다.

```bash
uv run python scripts/advisor.py analyze AAPL.US --fetch-eodhd
uv run python scripts/advisor.py analyze AAPL.US --fetch-eodhd --fetch-fed --fetch-portfolio --format markdown
```

저장된 JSON 증거를 사용하려면:

```bash
uv run python scripts/advisor.py analyze AAPL.US --dossier-json dossier.json --portfolio-json portfolio.json
```

자연어 요청을 프로젝트 어드바이저리 워크플로우로 연결하려면:

```bash
uv run python scripts/agent_prompt.py "인텔 투자 의견 제시"
```

사용자가 병렬 에이전트 실행이나 에이전트 토론을 명시적으로 요청한 경우에만 subagent 도구 사용 프롬프트를 생성하세요:

```bash
uv run python scripts/agent_prompt.py "인텔 투자 의견을 병렬 에이전트 토론으로 제시" --parallel-subagents
```

Codex subagent 역할 정의는 `.codex/agents/`에 있으며, 운영 설명은 [docs/advisory-agent-architecture.md](/Users/hyeon/projects/stocksnet/docs/advisory-agent-architecture.md)를 참고하세요. 일반 투자 의견 요청은 `scripts/advisor.py` 결과를 바탕으로 같은 역할을 직렬 시뮬레이션합니다. 이 레이어는 주문을 실행하지 않으며 모든 최종 판단은 `requires_human_approval=true`입니다.

## 문제 해결

`HTTP 403 Forbidden`과 함께 `IP address not allowed`가 나오면 현재 실행 환경의 공인 IP가 토스증권 Open API 허용 목록에 등록되어 있지 않은 상태입니다. 토스증권 WTS의 Open API 설정에서 이 머신의 IP를 허용한 뒤 다시 실행하세요.
