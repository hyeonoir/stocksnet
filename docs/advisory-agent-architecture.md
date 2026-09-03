# Structured Advisory Agent Architecture

This project has a research and non-executable portfolio-consultation architecture inspired by TradingAgents, but adapted for `stocksnet` data sources and safer quant workflow boundaries. Single-security research and portfolio arithmetic are deliberately separate.

The deterministic single-security layer is an auditable research packet builder, not an action engine:

- No LLM calls.
- No order placement.
- No direct use of secrets outside the existing data CLIs.
- Every final decision requires human approval.
- Its top-level gate is always `decision_status=research_only`, `action=no_trade`, with null position sizing.

The separate [scripts/rebalance.py](../scripts/rebalance.py) layer accepts a normalized portfolio and typed allocation policy only after specialist review. It can calculate a quantity-step-aligned `ADVISORY_SCENARIO`, but it has no broker client, cannot authorize execution, and always requires human approval. Research scores and `NO_TRADE` packets are never mechanically converted into quantities.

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

The normalizer fails closed when market identity/currency is invalid, a pre-cost `marketValue.amount` is missing, an observation time is missing or future, payload retrieval exceeds five minutes, the portfolio/retrieval snapshot is more than fifteen minutes before the decision, FX differs from the portfolio snapshot by more than two minutes, a reference price is more than two minutes after the snapshot, or a reference price is over four days old. Schema v1.3 preserves each supplied holding quantity and a complete `/prices` reference price with amount, currency, timestamp, and source; it does not infer a missing quote amount or currency from a different holding observation. Reference prices are not asserted to be the prices used to create the broker market values. A supplied `PASS` label is never trusted: downstream code recomputes ticker, quantity, timestamp, source-field, reference-price, currency/FX, total, source-total, and weight invariants. This is structural integrity validation, not authenticated provenance, so `cashIncluded=false` and `pointInTimeCertified=false` remain accurate. Cash, external assets or liabilities, taxes, and transaction costs are explicitly outside the operator's current small-portfolio mandate rather than missing prerequisites.

## Portfolio Rebalancing Consultation

An ordinary request such as `포트폴리오 리밸런싱해줘. 뭘 몇 주 사고팔면 돼?` or `What should I buy and sell in my portfolio, and how many shares?` routes to `$stocksnet-portfolio-oversight` in `rebalance-consult` mode. The operator does not need to know the skill name, mode, JSON schema, or commands.

The route is:

1. Retrieve an initial portfolio snapshot for research context, normalize the full listed-securities sleeve, and collect security research evidence once.
2. In Stage 1, share the sanitized evidence with data-quality, macro, technical, fundamental, and news/event specialists. At the same time, have `portfolio_risk_quant` review current exposure and `red_team_quant` challenge the research conclusions before targets exist. Preserve every `scripts/advisor.py` packet as `research_only / NO_TRADE` with null sizing.
3. Have `portfolio_cio_quant` create a complete, versioned typed-policy draft. Prefer stored or user-supplied constraints; otherwise use a disclosed per-run `agent_assumption` with long horizon, medium risk, diversification-first, KRW base currency, and self-financing inside the sleeve. An assumption is not saved or described as user-approved.
4. In Stage 2, give the exact same allocation-semantic revision to `portfolio_risk_quant` and `red_team_quant`. Each returns `ACCEPT`, `REVISE`, or `BLOCK`; both must accept the same revision. A changed target, band, cap, quantity step, exclusion, or required tolerance creates a new revision and restarts both reviews. A CIO-modified user policy becomes `agent_assumption` unless the user approves the changed values. `BLOCK` or a hard data-quality `FAIL` ends with `RECOMMENDATION_NOT_GENERATED` and no calculator call.
5. Verify real instrument identity upstream, especially for positive additions, and retain separate sourced and timestamped evidence. Caller booleans or labels are not proof, and identity evidence is not part of policy approval.
6. Immediately before quantity calculation, refresh and re-normalize holdings, reference prices, and FX. Specialist review can exceed the normalizer's fifteen-minute decision window, so the earlier research snapshot must not be reused blindly for planning. Only `decisionAsOf` is late-bound to the final planning snapshot; changing another policy field reopens Stage 2.
7. Run `scripts/rebalance.py plan` only with the accepted revision and present quantities only when deterministic validation passes.

The typed policy schema is v1.0. Targets are fractional weights and must sum to one. Every current holding must be represented, including an explicit zero target when removal is proposed. `selfFinancing` must be the JSON Boolean `true`; `maxResidualWeight` and `maxTargetDeviationWeight` are required decimal strings. Optional positive decimal-string `quantityStep` defaults to `"1"`; when supplied it must satisfy the engine's disclosed precision, scale, exponent, and `0.000001`–`1000000` bounds. Use a smaller step only when the instrument and account support it. An explicit zero target may liquidate an existing fractional remainder exactly. This example is illustrative; its numeric targets are not project defaults:

```json
{
  "schemaVersion": "1.0",
  "source": "agent_assumption",
  "decisionAsOf": "2026-09-04T16:05:00+09:00",
  "baseCurrency": "KRW",
  "selfFinancing": true,
  "constraints": {
    "singlePositionMaxWeight": "0.60",
    "maxResidualWeight": "0.03",
    "maxTargetDeviationWeight": "0.03",
    "maxReferencePriceAgeSeconds": 345600
  },
  "targets": [
    {"ticker": "005930.KO", "targetWeight": "0.50", "minWeight": "0.45", "maxWeight": "0.55", "quantityStep": "1"},
    {"ticker": "AAPL.US", "targetWeight": "0.50", "minWeight": "0.45", "maxWeight": "0.55", "quantityStep": "1"}
  ]
}
```

A positive proposed addition also needs a separate identity-evidence document. It is deliberately not embedded in the policy:

```json
{
  "schemaVersion": "1.0",
  "instrumentIdentities": [
    {
      "canonicalTicker": "AAPL.US",
      "nativeSymbol": "AAPL",
      "marketCountry": "US",
      "exchange": "NASDAQ",
      "securityType": "common_stock",
      "sourceKind": "market_data_provider",
      "provider": "provider-name",
      "evidenceReference": "provider-record-reference",
      "observedAt": "2026-09-04T16:04:00+09:00",
      "retrievedAt": "2026-09-04T16:04:30+09:00"
    }
  ]
}
```

The engine accepts only the documented identity fields and rejects caller self-attestation such as `verified`, `authenticated`, `isVerified`, or `verificationStatus`. Structural acceptance records the observation; it does not authenticate the provider or prove real-world identity.

Run the deterministic calculator only from local, ignored artifacts. If a raw Toss payload is redirected first, set an owner-only umask before creating the run directory or files:

```bash
umask 077
run_dir="data/advisory-runs/example-rebalance"
mkdir -p "$run_dir"
uv run python scripts/toss_invest.py --format json portfolio --with-market-data > "$run_dir/portfolio.raw.json"
uv run python scripts/rebalance.py plan \
  --portfolio-json "$run_dir/portfolio.normalized.json" \
  --policy-json "$run_dir/policy.json" \
  --instrument-identities-json "$run_dir/instrument-identities.json" \
  --output "$run_dir/scenario.json"
```

Use `--reference-prices-json "$run_dir/reference-prices.json"` when the final normalized portfolio does not contain a synchronized price for every current and proposed security. Supplemental records accept `ticker`, positive `amount`, market `currency`, timezone-aware `asOf`, and nonempty `source`.

`--instrument-identities-json` is required for positive additions not already present in the structurally validated broker portfolio and is unnecessary for existing holdings. Identity rows outside the policy targets or with mismatched fields fail closed.

The result statuses have narrow meanings:

- `ADVISORY_SCENARIO`: validation passed and at least one positive or negative quantity-step-aligned delta is nonzero.
- `NO_ACTION`: validation passed and every row is a genuine `HOLD` with zero delta.
- `RECOMMENDATION_NOT_GENERATED`: validation failed; quantities are null and must never be rendered as zero.

A successful result derives its planning NAV, current weights, and projected values from quantity times the current base-currency reference price. The normalized broker values and weights remain separate observed fields; a mismatch within one percent is disclosed as a warning and a larger mismatch blocks the scenario. Price age is measured at policy `decisionAsOf`; FX is separately limited to 900 seconds at that decision and synchronized within 120 seconds of the portfolio snapshot. Post-rounding residual and per-target deviations must remain inside their required policy tolerances.

Every status carries a standalone `planning_snapshot` with portfolio, retrieval, decision, FX, and reference-price observations plus `point_in_time_certified=false`. Successful rows are marked validated for that scenario; blocked observations are never mislabeled as validated. The result separates approved/assumed fields and per-field provenance in `policy_constraints` from fixed implementation bounds in `engine_safety_limits`, and records that identity assurance is structural consistency rather than provider authentication. It always carries `execution_authorized=false`, `orders_submitted=false`, `requires_human_approval=true`, and `non_executable=true`. It is not an order ticket and must not be supplemented with broker payloads, limit prices, time-in-force, or submission instructions. File output uses an owner-only temporary file and atomic replacement.

Ancillary evidence should degrade selectively. A supplemental-news 429 or sparse social coverage reduces confidence rather than forcing a global stop. When material ETF look-through is unavailable, freeze or avoid increasing that ETF and known overlapping exposure, disclose the limitation, and continue with verifiable allocations. Stop only when a required portfolio constraint cannot be validated.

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
- Single-security research never emits a trade action or sizing. The separate rebalancing layer may emit positive or negative quantity-step-aligned adjustments only after typed policy and feasibility validation; these remain a non-executable advisory scenario.
- Failed or absent quantity fields remain null. Zero is reserved for a validated `HOLD` row.
- Final output is advisory only; orders, order staging/export, and autonomous execution remain outside every layer.

The full audit and operating cadence are documented in [financial-agent-audit.md](financial-agent-audit.md).
