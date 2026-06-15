# Structured Advisory Agent Architecture

This project now has a read-only advisory layer inspired by TradingAgents, but
adapted for `stocksnet` data sources and safer quant workflow boundaries.

The first implementation is deterministic:

- No LLM calls.
- No order placement.
- No direct use of secrets outside the existing data CLIs.
- Every final decision requires human approval.

## Agent-Run Workflow

The primary interface is natural-language interaction with the project agent. The commands below are reproducible internal execution paths for the agent, not a requirement that the human operator run scripts manually.

Analyze from saved JSON evidence:

```bash
uv run python scripts/advisor.py analyze AAPL.US \
  --dossier-json /path/to/eodhd-dossier.json \
  --portfolio-json /path/to/toss-portfolio.json
```

Fetch EODHD evidence live:

```bash
uv run python scripts/advisor.py analyze AAPL.US --fetch-eodhd
```

Fetch EODHD plus Toss portfolio live:

```bash
uv run python scripts/advisor.py analyze AAPL.US --fetch-eodhd --fetch-portfolio
```

Fetch EODHD plus Fed/FRED macro evidence:

```bash
uv run python scripts/advisor.py analyze AAPL.US --fetch-eodhd --fetch-fed --fed-year 2026
```

Markdown output:

```bash
uv run python scripts/advisor.py analyze AAPL.US --fetch-eodhd --format markdown
```

Merge supplemental news sources:

```bash
uv run python scripts/news_sources.py fetch NVDA.US --sources stocktwits reddit telegram gdelt sec rss --output data/nvda-news-bundle.json
uv run python scripts/advisor.py analyze NVDA.US --fetch-eodhd --news-json data/nvda-news-bundle.json
```

## Decision Flow

The implementation in [stocksnet/advisory.py](/Users/hyeon/projects/stocksnet/stocksnet/advisory.py) creates the same kind of structured role packets that Codex subagents should return later:

1. `data_quality`
2. `macro_fed`
3. `price_technical_liquidity`
4. `fundamental_valuation`
5. `news_event`
6. `portfolio_risk`
7. `red_team`

`news_event` consumes `news.analysis` when the EODHD dossier already contains it. Otherwise it derives the same structure from raw `news.articles`, `news.sentiment`, and `news.word_weights` through [stocksnet/news.py](/Users/hyeon/projects/stocksnet/stocksnet/news.py). The packet intentionally treats low coverage and missing sentiment trend as evidence-quality limits, not as directional signals.

Supplemental source bundles from [scripts/news_sources.py](/Users/hyeon/projects/stocksnet/scripts/news_sources.py) can be merged through `--news-json`, `--fetch-news-sources`, or `--manual-news-json`. These bundles preserve source labels, publisher, source type, trust tier, and per-adapter `source_status` before the final deterministic news analysis is recomputed. Source failures are retained in the final advisory object so agents can distinguish "not checked" from "no adverse evidence found."

The final object is a `PortfolioDecision` with:

- `rating`: `Buy`, `Overweight`, `Hold`, `Underweight`, or `Sell`
- `action`: `increase`, `maintain`, `reduce`, `exit`, or `avoid`
- `position_delta_pct`
- `max_position_pct`
- `risk_controls`
- `confidence`
- `requires_human_approval`
- role-level `packets`
- supplemental `source_status`

## Codex Subagents And Role Review

Project-scoped custom agents live under [.codex/agents](/Users/hyeon/projects/stocksnet/.codex/agents).

The operator has given standing authorization for this workflow to use project specialist subagents. Ordinary natural-language advisory and discovery requests in this repository should therefore fan out to the role agents by default after evidence collection, even when the user does not repeat "use subagents" in each request. A user request for serial review or a Codex surface/tool block still overrides this default.

When handing a natural-language request to another agent context, generate a ready-to-use prompt. The default prompt is parallel subagent debate:

```bash
uv run python scripts/agent_prompt.py "인텔 투자 의견 제시"
```

Natural-language investment-view requests should fully use this project and its role agents by default. The entry point treats ticker resolution as part of the workflow: it checks explicit tickers and local hints first, then uses public Yahoo Finance symbol search for company names not known locally. Inspect the resolver output when needed:

```bash
uv run python scripts/agent_prompt.py "Palantir 투자 의견 제시" --print-resolution
```

Run `scripts/advisor.py` once in the main context, then fan out the same evidence to the specialist roles for parallel interpretation and challenge. Do not let each subagent independently refetch the same APIs.

If the active Codex surface cannot call subagent tools, generate a serial fallback prompt:

```bash
uv run python scripts/agent_prompt.py "인텔 투자 의견 제시" --serial-roles
```

Use a prompt like:

```text
The user has standing-authorized project subagent review for this repository. Use Codex subagents for this advisory review by default after the main context collects data once. Spawn:
- data_quality_quant
- macro_fed_quant
- price_technical_quant
- fundamental_valuation_quant
- news_event_quant
- portfolio_risk_quant
- red_team_quant

Wait for all results, then use portfolio_cio_quant to synthesize a final advisory decision. Do not place orders.
```

For efficiency, collect EODHD, Fed/FRED, news, and portfolio evidence once in the main context before fan-out. Subagents should interpret, challenge, and synthesize the shared JSON evidence; they should not independently refetch the same APIs unless a source-specific failure needs diagnosis. The structured packet is an audit summary, not a muzzle: role agents should preserve useful qualitative judgment, cite the source fields they rely on, and state objections or uncertainty in prose. If subagent tools are unavailable or blocked, simulate the same roles serially and state that limitation.

For auditability, save run artifacts under `data/advisory-runs/`. A discovery request should leave at least `discovery.json`, candidate `*.advisory.json` files for reviewed tickers, and any available `agent_reviews/*.md` role notes. The directory is ignored by git and is intended for local evidence retention, not public sharing.

## Quant Safety Rules

- A hard data-quality failure, such as ticker mismatch or unusable price/fundamental evidence, blocks new exposure.
- Source failures, sparse news, and weak attribution cap confidence and claim scope. They do not prohibit an evidence-limited opinion, and they must not be interpreted as bullish or bearish facts.
- Technical signals are timing and risk overlays, not standalone alpha.
- Fed/FRED official data should be the policy-regime source of truth; EODHD macro and news are supporting layers.
- Fundamentals must not be used in backtests unless filing availability is known.
- News and sentiment can inform catalyst risk but should not dominate sizing; duplicate pressure, article coverage, and sentiment availability cap confidence.
- Portfolio risk can override single-name conviction.
- Red-team objections reduce confidence and may force `Hold` or `avoid`.
- Final output is advisory only; orders remain outside this layer.
