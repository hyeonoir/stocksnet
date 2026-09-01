# stocksnet

투자 리서치와 에이전트 투자 어드바이저리를 위한 로컬 데이터 도구 모음입니다. 주 사용 방식은 사람이 스크립트를 직접 실행하는 것이 아니라, 자연어로 에이전트에게 질의하면 에이전트가 이 저장소의 스크립트와 subagent를 실행해 증거를 수집하고 최종 자문을 종합하는 흐름입니다.

## 준비

다른 머신에서 처음 실행할 때는 코드와 subagent 정의가 레포에 포함되어 있으므로 별도 복사 작업은 필요 없습니다. 의존성 설치와 `.env` 작성 후 agent 설정만 검증하세요.

```bash
uv sync --dev
cp .env.example .env
uv run python scripts/setup_codex_agents.py --smoke
```

`scripts/setup_codex_agents.py`는 `.codex/agents/`의 프로젝트 subagent 정의, `.agents/skills/`의 레포 스킬, 자연어 프롬프트 진입점을 검증합니다. API 키 작성, 데이터 공급자 권한, 토스 Open API IP 허용 목록 같은 운영 설정은 자동으로 변경하지 않습니다.

포트폴리오 감시·드리프트·분기 검토에는 레포에 포함된 `$stocksnet-portfolio-oversight` 스킬을 사용합니다. 이 스킬은 감시 빈도와 리밸런싱 판단 빈도를 분리하며 주문을 실행하지 않습니다.

## 레포 포트폴리오 스킬

스킬의 기준 파일은 `.agents/skills/stocksnet-portfolio-oversight/SKILL.md`입니다. Codex에서 `$stocksnet-portfolio-oversight`를 명시하거나 `/skills`에서 선택할 수 있고, 자연어 요청이 설명과 일치하면 암묵적으로도 선택될 수 있습니다. 새 clone에서도 레포 안의 스킬이 함께 제공됩니다. 목록에 즉시 보이지 않으면 Codex를 다시 시작하세요.

```text
$stocksnet-portfolio-oversight daily-monitor로 상장증권 슬리브의 예외만 점검해 주세요.
$stocksnet-portfolio-oversight monthly-drift로 현재 비중과 승인된 목표 밴드를 비교해 주세요.
$stocksnet-portfolio-oversight quarterly-review로 전체 전문 에이전트 검토를 실행해 주세요.
$stocksnet-portfolio-oversight event-review로 NVDA 실적 발표 영향을 점검해 주세요.
```

현재 분석 범위는 사용자가 제공한 상장증권 슬리브입니다. 현금, 외부 자산·부채, 세금, 거래비용은 현 소규모 포트폴리오 범위에서 제외합니다. 다만 혼합통화 FX와 시각, 최신 보유내역, 그리고 정확한 비중 변경을 위한 사용자 승인 목표·밴드·한도는 여전히 필요합니다.

프로젝트 루트의 `.env`에는 필요한 데이터 소스 키를 채웁니다.

```dotenv
TOSS_API_KEY=...
TOSS_SECRET_TOKEN=...
EODHD_API_KEY=...
FRED_API_KEY=...
STOCKSNET_USER_AGENT=stocksnet/0.1 personal-investment-research your-email@example.com
TELEGRAM_API_ID=
TELEGRAM_API_HASH=
TELEGRAM_SESSION=.cache/telegram.session
TELEGRAM_PHONE=
```

계좌가 여러 개라면 `TOSS_ACCOUNT_SEQ=1`처럼 기본 계좌를 추가하거나 명령 실행 시 `--account`를 넘기세요.

## 에이전트 내부 도구

아래 명령들은 사람이 매번 직접 실행하기 위한 절차가 아니라, 에이전트가 자연어 요청을 처리할 때 사용하는 재현 가능한 도구 표면입니다. 운영자는 보통 "인텔 투자 의견 제시"처럼 요청하고, 에이전트가 필요한 명령을 선택해 실행합니다.

## Toss 데이터 도구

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

에이전트 최적화 문서는 [docs/toss-invest-agent.md](docs/toss-invest-agent.md)를 참고하세요.

## EODHD 리서치 데이터 도구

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

에이전트 최적화 문서는 [docs/eodhd-agent.md](docs/eodhd-agent.md)를 참고하세요.

## 확장 뉴스 소스와 수동 입력 도구

Yahoo/yfinance, StockTwits, Reddit, Telegram, GDELT, SEC EDGAR, 공식 RSS, 수동 JSON/JSONL 입력을 `stocksnet`의 표준 뉴스 분석 스키마로 통합하는 보조 CLI가 있습니다.

```bash
uv run python scripts/news_sources.py list-sources
uv run python scripts/news_sources.py fetch NVDA.US --sources stocktwits reddit telegram gdelt sec rss --days 14 --output data/nvda-news-bundle.json
uv run python scripts/news_sources.py discover --sources all --request "AI / 반도체 / 인프라 종목 추천" --output data/discovery.json
uv run python scripts/news_sources.py manual-template NVDA.US
uv run python scripts/advisor.py analyze NVDA.US --fetch-eodhd --news-json data/nvda-news-bundle.json
```

Discovery는 자연어 요청을 `--request`로 받으면 테마를 추론하고, 부적합 후보를 `rejected_candidates`에 남겨 감사 가능하게 만듭니다.

Telegram 채널은 [config/telegram_channels.json](config/telegram_channels.json)에 추가하세요. Telethon 세션은 최초 1회 인증이 필요합니다.

현재 등록된 Telegram 채널은 소유권과 독립성이 검증되지 않아 모두 비활성화되어 있습니다. Telegram, Reddit, StockTwits, 메시징 및 출처불명 항목은 모니터링 센서입니다. authenticated provenance 계층이 구현되기 전에는 독립적인 공식 출처로 사건을 재확인하더라도 모든 deterministic news의 방향성 가중치는 0이며, 전문 에이전트가 재확인된 공식 사건을 정성적으로 논의하는 것만 허용됩니다.

```bash
uv run python scripts/news_sources.py telegram-auth --phone "+8210..."
```

Telegram 채널 히스토리 수집은 사용자 세션이 필요합니다. 이 프로젝트는 Telegram 봇 인증을 지원하지 않습니다. 이미 봇 세션을 만들었다면 `uv run python scripts/news_sources.py telegram-auth --reset-session --phone "+8210..."`로 사용자 세션을 다시 만드세요.

운영 설명은 [docs/news-sources.md](docs/news-sources.md)를 참고하세요.

## Fed/FRED 매크로 데이터 도구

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

운영 설명은 [docs/fed-agent.md](docs/fed-agent.md)를 참고하세요.

## 자연어 투자 어드바이저리

`TradingAgents`의 장점 중 구조화 출력, 데이터 품질 게이트, 역할별 evidence packet, 포트폴리오 리스크 게이트를 우선 반영한 read-only 어드바이저리 workflow가 있습니다. 자연어 요청이 들어오면 에이전트가 이 workflow를 실행해야 하며, 아래 CLI는 직접 실행 안내가 아니라 에이전트 내부 실행 경로입니다.

```bash
uv run python scripts/advisor.py analyze AAPL.US --fetch-eodhd
uv run python scripts/advisor.py analyze AAPL.US --fetch-eodhd --fetch-fed --fetch-portfolio --format markdown
```

저장된 JSON 증거를 사용하려면:

```bash
uv run python scripts/advisor.py analyze AAPL.US --dossier-json dossier.json --portfolio-json portfolio.json
```

deterministic 출력은 역할별 리서치 packet을 만들지만 직접 액션을 만들지 않습니다. 정상 출력도 `decision_status=research_only`, `action=no_trade`, `position_delta_pct=null`, `max_position_pct=null`이며, 데이터 품질·레드팀·집중도 제약은 방향 점수와 분리됩니다.

raw Toss 혼합통화 보유액을 KRW 상장증권 슬리브 기준으로 정규화하려면 명시적인 FX와 시각을 제공합니다:

```bash
uv run python scripts/portfolio.py normalize \
  --portfolio-json portfolio.json \
  --usdkrw 1375.85 \
  --fx-as-of 2026-09-02T00:32:37+09:00 \
  --fx-source "explicit-provider-name" \
  --portfolio-as-of 2026-09-02T00:31:55+09:00 \
  --retrieved-at 2026-09-02T00:31:55+09:00 \
  --decision-as-of 2026-09-02T00:35:00+09:00 \
  --output data/portfolio-normalized.json
```

모든 보유종목은 `marketCountry`와 통화 조합으로 식별되어야 합니다. 거래비용을 현재 범위에서 제외하기 위해 정규화기는 `marketValue.amount`만 사용하고 `amountAfterCost`만 있는 입력은 실패 처리합니다. 포트폴리오·로컬 회수·참조 가격·FX·의사결정 시각은 고정된 동기성 한계를 통과해야 합니다. 참조 가격은 보유액 산출에 사용됐다고 가정하지 않으며, 결과는 `pointInTimeCertified=false`인 상장증권 슬리브 산술값입니다. 현금·외부 계좌는 사용자 지정 범위 밖이므로 자동 추정하지 않습니다. 정확한 목표비중 변경이나 수량은 사용자 승인 목표·밴드와 검증된 feasibility 계층이 생기기 전까지 산출하지 않습니다. 출력 파일은 `0600`으로 저장됩니다.

자연어 요청을 프로젝트 어드바이저리와 병렬 에이전트 토론 워크플로우로 연결하려면:

```bash
uv run python scripts/agent_prompt.py "인텔 투자 의견 제시"
```

이 프로젝트의 자연어 투자/발굴 요청은 전문 subagent 사용에 대한 standing authorization으로 취급합니다. 따라서 사용자가 매번 "서브에이전트 사용"이라고 말하지 않아도 기본 프롬프트는 병렬 역할 리뷰를 지시합니다.

회사명만 입력해도 프롬프트 생성기가 명시 티커, 로컬 힌트, 공개 Yahoo Finance 심볼 검색 순서로 티커를 해소합니다. 해소 과정을 확인하려면:

```bash
uv run python scripts/agent_prompt.py "Palantir 투자 의견 제시" --print-resolution
```

기본 프롬프트는 `scripts/advisor.py`로 데이터를 한 번 수집한 뒤 `.codex/agents/` 역할군이 같은 evidence를 병렬로 해석하도록 구성됩니다. `scripts/agent_prompt.py`는 subagent 호출 정책을 담은 coordination prompt를 생성하며, 실제 subagent 스폰은 활성 Codex surface가 제공하는 도구에서 수행됩니다. subagent 도구를 쓸 수 없는 환경에서만 직렬 역할 검토로 fallback하세요:

```bash
uv run python scripts/agent_prompt.py "인텔 투자 의견 제시" --serial-roles
```

Codex subagent 역할 정의는 `.codex/agents/`에 있으며, 운영 설명은 [docs/advisory-agent-architecture.md](docs/advisory-agent-architecture.md)를 참고하세요. 이 레이어는 주문을 실행하지 않으며 모든 최종 판단은 `requires_human_approval=true`입니다.

## 에이전트 운영 문서

이 프로젝트는 에이전트가 실행하고 개선하는 것을 전제로 합니다. 지속 지침은 [AGENTS.md](AGENTS.md)에 두고, 세부 정책은 아래 문서로 분리합니다.

- [docs/agent-operating-model.md](docs/agent-operating-model.md): agent entrypoint, role split, advisory flow
- [docs/self-improvement-playbook.md](docs/self-improvement-playbook.md): recurring failure modes and improvement rules
- [docs/quality-gates.md](docs/quality-gates.md): checks agents should run before finishing work
- [docs/advisory-agent-architecture.md](docs/advisory-agent-architecture.md): investment advisory evidence and subagent architecture
- [docs/financial-agent-audit.md](docs/financial-agent-audit.md): 최신 방법론 대비 감사, 대체데이터 정책, 운영 주기와 잔여 로드맵

## 문제 해결

`HTTP 403 Forbidden`과 함께 `IP address not allowed`가 나오면 현재 실행 환경의 공인 IP가 토스증권 Open API 허용 목록에 등록되어 있지 않은 상태입니다. 토스증권 WTS의 Open API 설정에서 이 머신의 IP를 허용한 뒤 다시 실행하세요.
