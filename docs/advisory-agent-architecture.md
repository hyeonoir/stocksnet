# Structured Advisory Agent Architecture

This project now has a read-only advisory layer inspired by TradingAgents, but
adapted for `stocksnet` data sources and safer quant workflow boundaries.

The deterministic layer is an auditable research packet builder, not an action engine:

- No LLM calls.
- No order placement.
- No direct use of secrets outside the existing data CLIs.
- Every final decision requires human approval.
- Its top-level gate is always `decision_status=research_only`, `action=no_trade`, with null position sizing until a separately validated CIO and portfolio-policy layer clears every actionability gate.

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

The implementation in [stocksnet/advisory.py](../stocksnet/advisory.py) creates the same kind of structured role packets that Codex subagents should return later:

1. `data_quality`
2. `macro_fed`
3. `price_technical_liquidity`
4. `fundamental_valuation`
5. `news_event`
6. `portfolio_risk`
7. `red_team`

`news_event` always recomputes the same structure from raw `news.articles`, `news.sentiment`, and `news.word_weights` through [stocksnet/news.py](../stocksnet/news.py); caller-supplied analysis is ignored. Methodology `2.2.0` keeps every deterministic news item monitor-only pending an authenticated provenance envelope. Event categories remain useful for review queues, but headline tone, sentiment, and registry labels contribute zero deterministic direction.

Supplemental source bundles from [scripts/news_sources.py](../scripts/news_sources.py) can be merged through `--news-json`, `--fetch-news-sources`, or `--manual-news-json`. These bundles preserve source labels, publisher, source type, trust tier, and per-adapter `source_status` before the final deterministic news analysis is recomputed. Source failures are retained in the final advisory object so agents can distinguish "not checked" from "no adverse evidence found."

The final object is a research-only `PortfolioDecision` with:

- `rating`: `Research Strong Positive`, `Research Positive`, `Research Neutral`, `Research Negative`, `Research Strong Negative`, or `Research Unusable`
- `decision_status=research_only`
- `action=no_trade`
- `position_delta_pct=null`
- `max_position_pct=null`
- `research_signal_score`, which is diagnostic and must not be copied into an action
- `actionability_reasons`
- `risk_controls`
- `confidence`
- `requires_human_approval`
- role-level `packets`
- supplemental `source_status`

Data-quality gaps, red-team objections, and portfolio concentration are confidence/constraint inputs with zero directional weight. Technical observations are selected by timestamp rather than API array order. A hard identity mismatch makes the research unusable; ordinary missing data narrows claims without becoming a sell signal.

For raw mixed-currency Toss snapshots, normalize invested holdings explicitly before portfolio review:

```bash
uv run python scripts/portfolio.py normalize \
  --portfolio-json /path/to/toss-portfolio.json \
  --usdkrw 1375.85 \
  --fx-as-of 2026-09-02T00:32:37+09:00 \
  --fx-source "explicit-provider-name" \
  --portfolio-as-of 2026-09-02T00:31:55+09:00 \
  --retrieved-at 2026-09-02T00:31:55+09:00 \
  --decision-as-of 2026-09-02T00:35:00+09:00
```

The normalizer fails closed when market identity/currency is invalid, a pre-cost `marketValue.amount` is missing, an observation time is missing or future, payload retrieval exceeds five minutes, the portfolio/retrieval snapshot is more than fifteen minutes before the decision, FX differs from the portfolio snapshot by more than two minutes, a reference price is more than two minutes after the snapshot, or a reference price is over four days old. Reference prices are not asserted to be the prices used to create the broker market values. Its output can be passed back through `--portfolio-json`; the advisory layer does not trust a caller-supplied `PASS` label and recomputes ticker, timestamp, source-field, currency/FX, total, source-total, and weight invariants before displaying an observed weight. This is structural integrity validation, not authenticated provenance. The advisory layer reports only research-only listed-securities sleeve arithmetic while keeping `sizing_blocked=true`, `cashIncluded=false`, and `pointInTimeCertified=false`. Cash, external assets or liabilities, taxes, and transaction costs are explicitly outside the operator's current small-portfolio mandate rather than missing prerequisites. Exact sizing remains blocked until authenticated valuation provenance, user-approved targets/bands/limits, materially relevant ETF look-through, and a typed feasibility validator exist.

## Codex Subagents And Role Review

Project-scoped custom agents live under [.codex/agents](../.codex/agents/).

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
- All deterministic news, including SEC/RSS-labelled items, is monitoring-only with zero directional weight until ingestion supplies an authenticated provenance envelope. Specialists may discuss directly reverified official events qualitatively, but may not convert them into deterministic position impact.
- Issuer relevance, usable timestamps, and duplicate reduction still determine whether an item enters the monitoring queue. Broad vendor symbol tags alone are insufficient.
- Technical signals are timing and risk overlays, not standalone alpha.
- Fed/FRED official data should be the policy-regime source of truth; EODHD macro and news are supporting layers.
- Fundamentals must not be used in backtests unless filing availability is known.
- News and sentiment can inform catalyst risk but should not dominate sizing; duplicate pressure, article coverage, and sentiment availability cap confidence.
- Portfolio risk can override single-name conviction.
- Red-team objections reduce confidence and may force `Hold` or `avoid`.
- The current project never emits a trade action. A future conditional-action layer requires a typed listed-securities allocation policy and deterministic feasibility validator plus independent testing; until then, the human makes any decision outside this system.
- Final output is advisory only; orders remain outside this layer.

The full audit and operating cadence are documented in [financial-agent-audit.md](financial-agent-audit.md).
