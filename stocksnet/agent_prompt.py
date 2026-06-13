"""Prompt helpers for natural-language advisory requests."""

from __future__ import annotations

import re


TICKER_ALIASES = {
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


def infer_ticker(text: str) -> str | None:
    normalized = text.strip()
    lowered = normalized.lower()
    for alias, ticker in TICKER_ALIASES.items():
        if alias in lowered or alias in normalized:
            return ticker
    match = re.search(r"\b([A-Z]{1,5})(?:\.([A-Z]{2,4}))?\b", normalized)
    if not match:
        return None
    symbol = match.group(1)
    suffix = match.group(2)
    return f"{symbol}.{suffix}" if suffix else f"{symbol}.US"


def requests_parallel_agents(text: str) -> bool:
    lowered = text.lower()
    return any(trigger in lowered for trigger in PARALLEL_AGENT_TRIGGERS)


def build_codex_prompt(
    request: str,
    ticker: str | None = None,
    parallel_subagents: bool | None = None,
) -> str:
    resolved = ticker or infer_ticker(request)
    if not resolved:
        raise ValueError("Could not infer ticker. Pass --ticker explicitly.")
    use_parallel = requests_parallel_agents(request) if parallel_subagents is None else parallel_subagents
    role_step = (
        """3. 사용자가 병렬 subagent 실행을 명시적으로 요청했으므로 Codex subagent 도구를 사용할 수 있다. 단, 데이터 수집은 메인 컨텍스트에서 한 번만 수행하고 같은 JSON evidence를 각 역할에 공유한다. 각 subagent가 EODHD, Fed/FRED, 뉴스, 포트폴리오 API를 중복 호출하지 않게 한다. 다음 역할을 독립 컨텍스트로 실행한다:
   - data_quality_quant
   - macro_fed_quant
   - price_technical_quant
   - fundamental_valuation_quant
   - news_event_quant
   - portfolio_risk_quant
   - red_team_quant

4. 각 subagent는 `PortfolioDecision.packets`, 원천 데이터 품질, 누락 데이터, `news.analysis`, `supplemental_source_status`, Fed/FRED evidence를 근거로 stance/confidence/risks/recommended_weight_impact를 낸다."""
        if use_parallel
        else """3. 사용자가 병렬 subagent 실행을 명시적으로 요청하지 않았으므로 subagent 도구를 호출하지 않는다. 대신 단일 컨텍스트에서 같은 JSON evidence를 재사용해 다음 역할을 직렬로 시뮬레이션한다:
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

목표: `/Users/hyeon/projects/stocksnet` 프로젝트를 fully utilize해서 {resolved}에 대한 read-only 투자 의견을 제시한다. 주문 실행은 금지한다.

1. 먼저 저장소 지침과 문서를 확인한다:
   - AGENTS.md
   - docs/advisory-agent-architecture.md
   - docs/news-sources.md
   - docs/fed-agent.md
   - docs/eodhd-agent.md

2. 가능한 데이터 수집을 실행한다. 비밀값은 출력하지 않는다. API 키가 없는 소스는 실패가 아니라 coverage limit으로 기록한다:

```bash
uv run python scripts/advisor.py analyze {resolved} \\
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
uv run python scripts/news_sources.py manual-article {resolved} \\
  --title "수동 입력 제목" \\
  --content "사용자가 직접 작성한 요약" \\
  --publisher "WSJ / Economist / company IR / other" \\
  --sentiment 0.0 \\
  --output-jsonl data/manual-notes.jsonl
```

최종 답변은 한국어로 작성하고, 자동 매매가 아니라 리서치/자문 의견임을 명확히 한다.
"""
