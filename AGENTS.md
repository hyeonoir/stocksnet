# AGENTS.md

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

For a full advisory review, use these specialist roles when subagents are available:

- `data_quality_quant`
- `macro_fed_quant`
- `price_technical_quant`
- `fundamental_valuation_quant`
- `news_event_quant`
- `portfolio_risk_quant`
- `red_team_quant`
- `portfolio_cio_quant`

Each specialist should review the structured `PortfolioDecision.packets`, raw evidence where needed, `news.analysis`, `supplemental_source_status`, and missing data. The final synthesis should state rating, action, sizing limits, risk controls, confidence, core evidence, opposing evidence, and data limitations.

If subagents are not available in the current Codex surface, simulate the same roles serially and label each role's findings before synthesizing.

## Useful Entry Points

- Generate a ready-to-use natural-language subagent prompt:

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
