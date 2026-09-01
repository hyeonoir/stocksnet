"""Prompt helpers for natural-language advisory requests."""

from __future__ import annotations

from dataclasses import dataclass
import re


TICKER_HINTS = {
    "intel": "INTC.US",
    "인텔": "INTC.US",
    "nvidia": "NVDA.US",
    "엔비디아": "NVDA.US",
    "apple": "AAPL.US",
    "애플": "AAPL.US",
    "microsoft": "MSFT.US",
    "마이크로소프트": "MSFT.US",
    "tesla": "TSLA.US",
    "테슬라": "TSLA.US",
    "amd": "AMD.US",
    "broadcom": "AVGO.US",
    "브로드컴": "AVGO.US",
}


US_YAHOO_EXCHANGES = {"ASE", "BATS", "NCM", "NGM", "NMS", "NYQ", "PCX"}
YAHOO_SUFFIX_TO_EODHD = {
    "AS": "AS",
    "BR": "BR",
    "DE": "F",
    "F": "F",
    "HK": "HK",
    "KQ": "KQ",
    "KS": "KO",
    "L": "LSE",
    "PA": "PA",
    "SS": "SHG",
    "SW": "SW",
    "SZ": "SHE",
    "T": "TSE",
    "TO": "TO",
    "V": "V",
}
REQUEST_WORD_PATTERN = re.compile(
    r"투자|의견|제시|해주세요|해줘|분석|종목|매수|매도|보유|전망|리뷰|"
    r"investment|view|opinion|stock|ticker|buy|sell|hold|analyze|analysis|on|for",
    re.IGNORECASE,
)
DISCOVERY_WORD_PATTERN = re.compile(
    r"추천|찾|발굴|후보|스크리닝|종목들|promising|recommend|discover|find|screen|candidates|queue",
    re.IGNORECASE,
)
THEME_WORD_PATTERN = re.compile(
    r"\bAI\b|artificial intelligence|semiconductor|chip|infrastructure|"
    r"인공지능|반도체|칩|인프라|데이터센터",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TickerCandidate:
    ticker: str
    symbol: str
    name: str
    exchange: str
    quote_type: str
    score: float
    source: str


@dataclass(frozen=True)
class TickerResolution:
    ticker: str | None
    query: str
    confidence: str
    method: str
    candidates: tuple[TickerCandidate, ...] = ()
    error: str | None = None


def infer_ticker_hint(text: str) -> str | None:
    normalized = text.strip()
    lowered = normalized.lower()
    for alias, ticker in TICKER_HINTS.items():
        if alias in lowered or alias in normalized:
            return ticker
    match = re.search(r"\b([A-Z]{1,5})(?:\.([A-Z]{2,4}))?\b", normalized)
    if not match:
        return None
    symbol = match.group(1)
    suffix = match.group(2)
    return f"{symbol}.{suffix}" if suffix else f"{symbol}.US"


def is_discovery_request(text: str) -> bool:
    return bool(DISCOVERY_WORD_PATTERN.search(text) and THEME_WORD_PATTERN.search(text))


def infer_ticker(text: str, *, online: bool = True) -> str | None:
    return resolve_ticker(text, online=online).ticker


def ticker_query_from_request(text: str) -> str:
    cleaned = REQUEST_WORD_PATTERN.sub(" ", text)
    cleaned = re.sub(r"[\"'`“”‘’.,:;!?()\[\]{}]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or text.strip()


def normalize_yahoo_symbol(symbol: str, exchange: str = "") -> str:
    if "." not in symbol:
        return f"{symbol}.US" if exchange in US_YAHOO_EXCHANGES else symbol
    base, suffix = symbol.rsplit(".", 1)
    return f"{base}.{YAHOO_SUFFIX_TO_EODHD.get(suffix, suffix)}"


def yahoo_search_quotes(query: str, max_results: int = 8) -> list[dict]:
    import yfinance as yf

    search = yf.Search(query, max_results=max_results)
    return list(search.quotes or [])


def resolve_ticker(text: str, *, online: bool = True) -> TickerResolution:
    query = ticker_query_from_request(text)
    if is_discovery_request(text):
        return TickerResolution(ticker=None, query=query, confidence="none", method="discovery_request")
    explicit = infer_ticker_hint(text)
    if explicit:
        return TickerResolution(
            ticker=explicit,
            query=query,
            confidence="high",
            method="explicit_or_hint",
            candidates=(TickerCandidate(explicit, explicit.split(".", 1)[0], "", "", "EQUITY", 1.0, "local"),),
        )
    if not online:
        return TickerResolution(ticker=None, query=query, confidence="none", method="unresolved_offline")
    try:
        quotes = yahoo_search_quotes(query)
    except Exception as exc:
        return TickerResolution(
            ticker=None,
            query=query,
            confidence="none",
            method="yahoo_search_failed",
            error=f"{type(exc).__name__}: {exc}",
        )
    candidates = []
    for item in quotes:
        quote_type = str(item.get("quoteType") or item.get("typeDisp") or "")
        if quote_type.upper() not in {"EQUITY", "ETF"}:
            continue
        symbol = str(item.get("symbol") or "").strip()
        if not symbol:
            continue
        exchange = str(item.get("exchange") or "")
        candidates.append(
            TickerCandidate(
                ticker=normalize_yahoo_symbol(symbol, exchange),
                symbol=symbol,
                name=str(item.get("longname") or item.get("shortname") or ""),
                exchange=exchange,
                quote_type=quote_type,
                score=float(item.get("score") or 0.0),
                source="yahoo",
            )
        )
    if not candidates:
        return TickerResolution(ticker=None, query=query, confidence="none", method="yahoo_search_empty")
    us_candidates = [candidate for candidate in candidates if candidate.ticker.endswith(".US")]
    selected = us_candidates[0] if us_candidates else candidates[0]
    confidence = "high" if len(candidates) == 1 or selected in us_candidates else "medium"
    return TickerResolution(
        ticker=selected.ticker,
        query=query,
        confidence=confidence,
        method="yahoo_search",
        candidates=tuple(candidates[:5]),
    )


def build_codex_prompt(
    request: str,
    ticker: str | None = None,
    parallel_subagents: bool | None = None,
    resolution: TickerResolution | None = None,
) -> str:
    resolved_resolution = resolution or resolve_ticker(request, online=False)
    resolved = ticker or resolved_resolution.ticker
    target = resolved or "<RESOLVE_TICKER>"
    shell_request = request.replace('"', '\\"')
    resolution_step = (
        "티커 해소 결과: "
        f"`{resolved}` (method={resolved_resolution.method}, "
        f"confidence={resolved_resolution.confidence}, query=`{resolved_resolution.query}`)"
        if resolved
        else f"""티커가 아직 확정되지 않았다. 먼저 사용자 문장에서 회사명을 추출하고 공개 심볼 검색으로 EODHD 형식 티커를 확정한다. 검색 쿼리 후보는 `{resolved_resolution.query}`다.

```bash
uv run python scripts/agent_prompt.py "{shell_request}" --print-resolution
```

해소 결과가 여러 개이면 상장시장, 보통주/ADR/ETF 여부, 사용자 의도와 일치하는 회사를 확인한 뒤 `<RESOLVE_TICKER>`를 교체한다. 그래도 불명확하면 사용자에게 티커나 거래소를 한 번만 확인한다."""
    )
    use_parallel = True if parallel_subagents is None else parallel_subagents
    role_step = (
        """3. 기본 모드는 병렬 role review다. 이 프로젝트의 사용자는 자연어 투자/발굴 요청에 대해 project subagent 사용을 standing authorization으로 승인했다. 따라서 사용자가 매번 "서브에이전트 사용"이라고 말하지 않아도, Codex subagent 도구가 사용 가능하면 다음 역할을 독립 컨텍스트로 병렬 실행한다. 단, 데이터 수집은 메인 컨텍스트에서 한 번만 수행하고 같은 JSON evidence를 각 역할에 공유한다. 각 subagent가 EODHD, Fed/FRED, 뉴스, 포트폴리오 API를 중복 호출하지 않게 한다:
   - data_quality_quant
   - macro_fed_quant
   - price_technical_quant
   - fundamental_valuation_quant
   - news_event_quant
   - portfolio_risk_quant
   - red_team_quant

4. 각 subagent는 `PortfolioDecision.packets`, 원천 데이터 품질, 누락 데이터, `news.analysis`, `source_status`, `supplemental_source_status`, Fed/FRED evidence를 근거로 stance/confidence/risks를 낸다. 모든 deterministic 뉴스는 인증된 provenance envelope가 생길 때까지 monitor-only이고 `recommended_weight_impact=0`이다. 다른 `recommended_weight_impact`도 검증되지 않은 research signal일 뿐이며, 데이터 품질·레드팀·포트폴리오 제약을 방향성 점수로 합산하지 않는다. 구조화 필드는 감사 가능한 요약일 뿐이며, 각 subagent는 출처와 불확실성을 보존하는 범위에서 자유롭게 의견, 반론, 추가 점검 필요 사항을 서술한다. active Codex surface나 도구 정책이 subagent 호출을 차단하면 같은 역할을 직렬로 시뮬레이션하고 그 제한을 최종 답변에 명시한다."""
        if use_parallel
        else """3. 직렬 역할 검토 모드다. subagent 도구를 호출하지 않는다. 대신 단일 컨텍스트에서 같은 JSON evidence를 재사용해 다음 역할을 직렬로 시뮬레이션한다:
   - data_quality_quant
   - macro_fed_quant
   - price_technical_quant
   - fundamental_valuation_quant
   - news_event_quant
   - portfolio_risk_quant
   - red_team_quant

4. 각 역할은 `PortfolioDecision.packets`, 원천 데이터 품질, 누락 데이터, `news.analysis`, `source_status`, `supplemental_source_status`, Fed/FRED evidence를 근거로 stance/confidence/risks를 낸다. 모든 deterministic 뉴스는 인증된 provenance envelope가 생길 때까지 monitor-only이고 `recommended_weight_impact=0`이다. 다른 `recommended_weight_impact`도 검증되지 않은 research signal일 뿐이며, 데이터 품질·레드팀·포트폴리오 제약을 방향성 점수로 합산하지 않는다. 구조화 필드는 감사 가능한 요약일 뿐이며, 각 역할은 출처와 불확실성을 보존하는 범위에서 자유롭게 의견, 반론, 추가 점검 필요 사항을 서술한다. 외부 API와 웹 검색은 중복 호출하지 않는다."""
    )
    if resolved_resolution.method == "discovery_request" and not ticker:
        return f"""사용자 요청: {request}

목표: `/Users/hyeon/projects/stocksnet` 프로젝트를 fully utilize해서 source-driven 종목 discovery와 후속 read-only 투자 의견을 제시한다. 이 요청은 단일 티커 분석이 아니다. `AI` 같은 테마 단어를 `AI.US` 티커로 오인하지 않는다. 주문 실행은 금지한다.

1. 저장소 지침과 문서를 확인한다:
   - AGENTS.md
   - docs/agent-operating-model.md
   - docs/news-sources.md
   - docs/advisory-agent-architecture.md

2. 자연어 요청을 그대로 넘겨 후보를 발굴한다. 비밀값은 출력하지 않는다. 소스 실패는 coverage limit으로 기록한다:

```bash
run_dir="data/advisory-runs/$(date -u +%Y%m%dT%H%M%SZ)-discovery"
mkdir -p "$run_dir"
uv run python scripts/news_sources.py discover \\
  --sources all \\
  --request "{shell_request}" \\
  --output "$run_dir/discovery.json"
```

3. `$run_dir/discovery.json`에서 `metadata.scoring.themes`, `source_summary`, `source_status`, `candidates[].theme_fit`, `rejected_candidates`를 먼저 감사한다. `theme_mismatch`, `single_source`, `social_only`, `no_trusted_source`, `instrument_unverified`는 방향성 신호가 아니라 신뢰도와 후보 채택 제한이다.

4. 테마와 출처 게이트를 통과한 상위 후보만 같은 evidence 수집 경로로 분석한다. 후보별로 EODHD, Fed/FRED, 보조 뉴스 소스를 한 번만 수집하고 같은 JSON을 역할 에이전트에 공유한다:

```bash
uv run python scripts/advisor.py analyze TICKER.US \\
  --fetch-eodhd \\
  --fetch-fed \\
  --fetch-news-sources stocktwits reddit telegram gdelt sec rss \\
  --news-source-days 14 \\
  --news-source-limit 20 \\
  --format json > "$run_dir/TICKER.advisory.json"
```

5. 이 프로젝트의 사용자는 자연어 투자/발굴 요청에 대해 project subagent 사용을 standing authorization으로 승인했다. Codex subagent 도구가 사용 가능하면 사용자가 매번 "서브에이전트 사용"이라고 말하지 않아도 data_quality_quant, macro_fed_quant, price_technical_quant, fundamental_valuation_quant, news_event_quant, portfolio_risk_quant, red_team_quant를 후보별 공유 evidence로 병렬 실행한다. 각 역할은 구조화 필드를 감사 요약으로 사용하되 출처, 반론, 불확실성을 보존해 자유롭게 의견을 쓴다. 가능한 경우 각 역할의 원문 리뷰를 `$run_dir/agent_reviews/ROLE-TICKER.md`에 남긴다. active Codex surface나 도구 정책이 차단하면 같은 역할을 직렬로 시뮬레이션하고 그 제한을 최종 답변에 명시한다.

6. 마지막에 portfolio_cio_quant 또는 메인 에이전트가 후보별 research rating/confidence를 종합한다. 현재 typed investment-policy/feasibility validator가 없으므로 모든 후보의 action은 `no_trade`, trade gate는 `NO_TRADE`, position delta와 max position은 null이어야 한다. 후보를 왜 검토 또는 제외했는지, 출처, 실패한 소스의 영향, 반대 근거, 데이터 공백, `requires_human_approval=true`를 기록한다."""
    return f"""사용자 요청: {request}

목표: `/Users/hyeon/projects/stocksnet` 프로젝트를 fully utilize해서 {target}에 대한 read-only 투자 의견을 제시한다. 주문 실행은 금지한다. 인간 사용자는 보통 스크립트를 직접 실행하지 않고 자연어로 요청하므로, 실행 가능한 로컬 workflow는 에이전트가 직접 실행하고 결과를 해석한다. 명령 목록만 사용자에게 넘기는 방식으로 끝내지 않는다.

0. 티커를 먼저 확정한다:
   {resolution_step}

1. 저장소 지침과 문서를 확인한다:
   - AGENTS.md
   - docs/advisory-agent-architecture.md
   - docs/news-sources.md
   - docs/fed-agent.md
   - docs/eodhd-agent.md

2. 가능한 데이터 수집을 실행한다. 비밀값은 출력하지 않는다. API 키가 없는 소스는 실패가 아니라 coverage limit으로 기록한다:

```bash
run_dir="data/advisory-runs/$(date -u +%Y%m%dT%H%M%SZ)-{target}"
mkdir -p "$run_dir"
uv run python scripts/advisor.py analyze {target} \\
  --fetch-eodhd \\
  --fetch-fed \\
  --fetch-news-sources stocktwits reddit telegram gdelt sec rss \\
  --news-source-days 14 \\
  --news-source-limit 20 \\
  --format json > "$run_dir/advisory.json"
```

현재 보유 비중, 매수 가능 여부, 포트폴리오 영향, 리밸런싱을 묻는 요청이면 위 명령에 `--fetch-portfolio`를 추가해 한 번만 수집한다. 일반 기업 리서치 요청에는 사전 동의 없이 개인 포트폴리오를 불필요하게 조회하지 않으며, 포트폴리오가 없으면 정확한 sizing을 차단한다.

{role_step}

5. 마지막에 portfolio_cio_quant 또는 메인 에이전트가 종합한다:
   - deterministic 결과의 `decision_status=research_only`, `action=no_trade`, null sizing을 우회하지 않는다
   - 검증된 상장증권 슬리브·사용자 승인 목표/밴드·feasibility 입력이 없으면 `NO_TRADE`와 null position delta/max position
   - 현재 typed investment-policy/feasibility validator가 없으므로 입력이 충분해 보여도 실행형 action, max position, entry 수량을 제시하지 않는다
   - 핵심 근거와 반대 근거
   - 데이터 공백과 신뢰도 제한
   - 출처 표기와 실패한 소스가 판단에 미치는 영향
   - `requires_human_approval=true`
   - run artifact 경로: `$run_dir`

6. 사용자가 수동 기사나 리포트 요약을 제공했으면 에이전트가 먼저 JSONL로 넣고 `--manual-news-json`으로 병합한다:

```bash
uv run python scripts/news_sources.py manual-article {target} \\
  --title "수동 입력 제목" \\
  --content "사용자가 직접 작성한 요약" \\
  --publisher "WSJ / Economist / company IR / other" \\
  --sentiment 0.0 \\
  --output-jsonl data/manual-notes.jsonl
```

최종 답변은 한국어로 작성하고, 실행한 workflow 결과와 데이터 공백을 요약한다. 자동 매매가 아니라 리서치/자문 의견임을 명확히 한다.
"""
