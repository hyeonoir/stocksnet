# AGENTS.md

## Highest Priority: Natural-Language Stock Requests

If the user asks for an investment view, stock opinion, buy/sell/hold view, portfolio action, risk review, or agent debate for a listed company in natural language, use this repository's local workflow first.

This includes requests such as:

- "인텔에 대한 투자 의견 제시해주세요"
- "엔비디아 매수해도 될까요?"
- "Give me an investment view on Intel"
- "Run the agents for INTC"

Do not answer these requests directly from model memory, and do not start with general web search. First infer the ticker and run the project tooling below. If a local command fails, report that failure as a project data-quality limit before using any fallback source. Web browsing may be used only after the local workflow if it is needed to verify a missing or time-sensitive claim, and the final answer must clearly separate local-project evidence from external verification.

For company-name requests, infer the ticker with the local helper before analysis:

```bash
uv run python scripts/agent_prompt.py "인텔에 대한 투자 의견 제시해주세요" --print-ticker
```

Then run the default advisory workflow for that ticker. For example, the Korean Intel request above should resolve to `INTC.US` and use:

```bash
uv run python scripts/advisor.py analyze INTC.US \
  --fetch-eodhd \
  --fetch-fed \
  --fetch-news-sources stocktwits reddit gdelt sec rss \
  --news-source-days 14 \
  --news-source-limit 20 \
  --format json
```

Subagent tools may be used only when the user explicitly asks for parallel agents, Codex subagents, separate agent roles, or an agent debate. If the user only asks for an investment view, do not invoke subagent tools. Instead, run the local workflow once and simulate the specialist roles serially from the same `PortfolioDecision.packets`.

When the user explicitly requests parallel agent execution, maximize efficiency by collecting data once in the main context first, then share the same structured JSON evidence with each specialist. Do not let each subagent independently refetch EODHD, Fed/FRED, news, or portfolio data unless a source-specific failure needs targeted diagnosis.

Generate the coordination prompt with:

```bash
uv run python scripts/agent_prompt.py "인텔에 대한 투자 의견 제시해주세요"
```

If subagents are unavailable or not explicitly requested, simulate the same roles serially using the `PortfolioDecision.packets` from `scripts/advisor.py`.

## Coding Style

Avoid unnecessary function decomposition.

Only extract functions when it clearly improves readability, reuse, or testability. Do not create functions for one-time logic or force abstraction of common parts, as this introduces unnecessary indirection and increases cognitive overhead.

## Investment Advisory Workflow

When a user asks in natural language for an investment view on a stock, fully use this project before answering.

Core rules:

- Read-only only. Never place, modify, or cancel orders.
- Do not print `.env`, API keys, access tokens, account secrets, or full private account payloads.
- Treat unavailable APIs, missing keys, rate limits, delayed data, and sparse news as data-quality limits, not as bullish or bearish facts.
- Final outputs must require human approval.

Default data workflow:

```bash
uv run python scripts/advisor.py analyze TICKER.US \
  --fetch-eodhd \
  --fetch-fed \
  --fetch-news-sources stocktwits reddit gdelt sec rss \
  --news-source-days 14 \
  --news-source-limit 20 \
  --format json
```

Use supplemental manual notes when the user supplies private/subscriber research:

```bash
uv run python scripts/news_sources.py manual-article TICKER.US \
  --title "Manual note title" \
  --content "User-written summary" \
  --publisher "WSJ / Economist / company IR / other" \
  --sentiment 0.0 \
  --output-jsonl data/manual-notes.jsonl
```

Then merge with:

```bash
uv run python scripts/advisor.py analyze TICKER.US \
  --fetch-eodhd \
  --fetch-fed \
  --fetch-news-sources stocktwits reddit gdelt sec rss \
  --manual-news-json data/manual-notes.jsonl \
  --format json
```

## Codex Subagents

Project-scoped agents live in `.codex/agents/`.

For a full advisory review, use these specialist roles. Invoke actual subagent tools only when the user explicitly requests parallel agent execution, Codex subagents, separate agent roles, or an agent debate. Otherwise run the roles serially in the main context from the already-generated advisor output:

- `data_quality_quant`
- `macro_fed_quant`
- `price_technical_quant`
- `fundamental_valuation_quant`
- `news_event_quant`
- `portfolio_risk_quant`
- `red_team_quant`
- `portfolio_cio_quant`

Each specialist should review the structured `PortfolioDecision.packets`, raw evidence where needed, `news.analysis`, `supplemental_source_status`, and missing data. The final synthesis should state rating, action, sizing limits, risk controls, confidence, core evidence, opposing evidence, and data limitations.

Efficiency rules:

- Run external data collection once with `scripts/advisor.py`.
- Reuse the same JSON evidence for all roles.
- Parallelize only role interpretation and challenge, not duplicate API fetching.
- Keep `portfolio_cio_quant` or the main context responsible for final synthesis.
- If subagents are not explicitly requested or not available in the current Codex surface, simulate the same roles serially and label each role's findings before synthesizing.

## Useful Entry Points

- Generate a ready-to-use natural-language advisory prompt:

```bash
uv run python scripts/agent_prompt.py "인텔 투자 의견 제시"
```

- Fetch supplemental news only:

```bash
uv run python scripts/news_sources.py fetch INTC.US --sources stocktwits reddit gdelt sec rss --days 14
```

- Build EODHD dossier:

```bash
uv run python scripts/eodhd.py equity-dossier INTC.US --days 365
```

- Build Fed/FRED dossier:

```bash
uv run python scripts/fed.py fed-dossier --days 365
```
