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


PARALLEL_AGENT_TRIGGERS = (
    "subagent",
    "subagents",
    "parallel agent",
    "parallel agents",
    "codex subagent",
    "codex subagents",
    "병렬 에이전트",
    "병렬 agent",
    "병렬 실행",
    "역할군을 나눠",
    "역할을 나눠",
    "독립 컨텍스트",
    "에이전트 토론",
    "agent debate",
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
    explicit = infer_ticker_hint(text)
    query = ticker_query_from_request(text)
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


def requests_parallel_agents(text: str) -> bool:
    lowered = text.lower()
    return any(trigger in lowered for trigger in PARALLEL_AGENT_TRIGGERS)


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
        """3. 기본 모드는 병렬 role review다. Codex subagent 도구가 사용 가능하고 현재 실행 정책에서 허용되면 다음 역할을 독립 컨텍스트로 병렬 실행한다. 단, 데이터 수집은 메인 컨텍스트에서 한 번만 수행하고 같은 JSON evidence를 각 역할에 공유한다. 각 subagent가 EODHD, Fed/FRED, 뉴스, 포트폴리오 API를 중복 호출하지 않게 한다:
   - data_quality_quant
   - macro_fed_quant
   - price_technical_quant
   - fundamental_valuation_quant
   - news_event_quant
   - portfolio_risk_quant
   - red_team_quant

4. 각 subagent는 `PortfolioDecision.packets`, 원천 데이터 품질, 누락 데이터, `news.analysis`, `supplemental_source_status`, Fed/FRED evidence를 근거로 stance/confidence/risks/recommended_weight_impact를 낸다. subagent 도구가 현재 환경에서 차단되면 같은 역할을 직렬로 시뮬레이션하고 그 제한을 최종 답변에 명시한다."""
        if use_parallel
        else """3. 직렬 역할 검토 모드다. subagent 도구를 호출하지 않는다. 대신 단일 컨텍스트에서 같은 JSON evidence를 재사용해 다음 역할을 직렬로 시뮬레이션한다:
   - data_quality_quant
   - macro_fed_quant
   - price_technical_quant
   - fundamental_valuation_quant
   - news_event_quant
   - portfolio_risk_quant
   - red_team_quant

4. 각 역할은 `PortfolioDecision.packets`, 원천 데이터 품질, 누락 데이터, `news.analysis`, `supplemental_source_status`, Fed/FRED evidence를 근거로 stance/confidence/risks/recommended_weight_impact를 낸다. 외부 API와 웹 검색은 중복 호출하지 않는다."""
    )
    return f"""사용자 요청: {request}

목표: `/Users/hyeon/projects/stocksnet` 프로젝트를 fully utilize해서 {target}에 대한 read-only 투자 의견을 제시한다. 주문 실행은 금지한다.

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
uv run python scripts/advisor.py analyze {target} \\
  --fetch-eodhd \\
  --fetch-fed \\
  --fetch-news-sources stocktwits reddit gdelt sec rss \\
  --news-source-days 14 \\
  --news-source-limit 20 \\
  --format json
```

{role_step}

5. 마지막에 portfolio_cio_quant 또는 메인 에이전트가 종합한다:
   - rating: Buy/Overweight/Hold/Underweight/Sell 중 하나
   - action: increase/maintain/reduce/exit/avoid 중 하나
   - max position, staged entry, stop/invalidation
   - 핵심 근거와 반대 근거
   - 데이터 공백과 신뢰도 제한
   - `requires_human_approval=true`

6. 수동으로 입수한 기사나 리포트가 있으면 먼저 JSONL로 넣고 `--manual-news-json`으로 병합한다:

```bash
uv run python scripts/news_sources.py manual-article {target} \\
  --title "수동 입력 제목" \\
  --content "사용자가 직접 작성한 요약" \\
  --publisher "WSJ / Economist / company IR / other" \\
  --sentiment 0.0 \\
  --output-jsonl data/manual-notes.jsonl
```

최종 답변은 한국어로 작성하고, 자동 매매가 아니라 리서치/자문 의견임을 명확히 한다.
"""
