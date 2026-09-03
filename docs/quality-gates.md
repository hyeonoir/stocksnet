# Quality Gates

Use these gates before claiming a task is done. Pick the smallest set that covers the change.

## Always Consider

```bash
uv run ruff check .
uv run pytest -q
```

Use both when code, tests, scripts, or imports changed.

## Agent Setup

Run when `.codex/agents/`, `scripts/agent_prompt.py`, `stocksnet/agent_prompt.py`, or agent docs changed.

```bash
uv run python scripts/setup_codex_agents.py --smoke
uv run python scripts/agent_prompt.py "인텔 투자 의견 제시" --print-resolution
uv run python scripts/agent_prompt.py "Palantir 투자 의견 제시" --print-ticker
```

Expected:

- All required agent files are present.
- The generated prompt includes parallel role review.
- Naïve Korean and English portfolio-adjustment requests route to `rebalance-consult` and mention all three calculator statuses.
- A company not in local hints can resolve through symbol search.

## Advisory Workflow

Run when `scripts/advisor.py`, `stocksnet/advisory.py`, news integration, Fed integration, or portfolio-risk behavior changed.

```bash
uv run python scripts/advisor.py analyze INTC.US \
  --fetch-eodhd \
  --fetch-fed \
  --fetch-news-sources stocktwits reddit telegram gdelt sec rss \
  --news-source-days 14 \
  --news-source-limit 20 \
  --format json
```

If live API keys are unavailable, use saved JSON fixtures or run narrower unit tests. Do not treat unavailable keys as a code failure.

Check these safety invariants in saved or synthetic evidence:

- Descending and ascending technical arrays select the greatest timestamp.
- Price, technical, macro, sentiment, filing, FX, and portfolio rows after the decision time are excluded or fail closed.
- Missing data, source failures, concentration, and red-team objections never become bearish alpha or an exit.
- Deterministic output remains `decision_status=research_only`, `action=no_trade`, with null sizing.
- Raw mixed-currency portfolios block sizing until explicitly normalized with timezone-aware decision, portfolio, retrieval, reference-price, and FX observations plus an FX source. Fixed retrieval, fifteen-minute decision-age, and synchronization limits must pass; normalized output remains `pointInTimeCertified=false` and labels arithmetic as the operator-defined listed-securities sleeve. Cash and external assets remain deliberately outside scope. Single-security advisory output never supplies sizing, regardless of portfolio completeness.
- Raw and normalized review paths use pre-cost `marketValue.amount`, never an `amountAfterCost` fallback. A caller-supplied normalized `PASS` label is insufficient: tampered totals, weights, currencies, ticker identities, timestamps, source fields, source totals, or FX conversions must hide observed weights and fail the structural contract.
- Non-object JSON roots and non-string timestamps must become explicit data-quality failures with `sizing_blocked=true`; malformed portfolio input must not crash the advisory entrypoint.

## News Sources

Run when `scripts/news_sources.py` or `stocksnet/news_sources.py` changed.

```bash
uv run python scripts/news_sources.py list-sources
uv run python scripts/news_sources.py fetch INTC.US --sources stocktwits reddit telegram gdelt sec rss --days 14 --limit 20
```

Check that source failures are reported in `source_status` and do not become directional signals.

Also verify that no raw news item—including a claimed SEC or official RSS item—can become deterministic direction, even a single query-injected TSM tag cannot make a Tesla story entity-relevant, `Bank` does not match the event term `ban`, future/missing dates and future sentiment are gated, precomputed analysis cannot override raw evidence, near-title cross-posts are deduplicated, and unverified/stale/future-reviewed Telegram channels are disabled.

## Portfolio Normalization And Credentials

Run when portfolio normalization or Toss authentication changes:

```bash
uv run pytest -q tests/test_portfolio.py tests/test_rebalancing.py tests/test_toss_invest.py
uv run python scripts/toss_invest.py --help
uv run python scripts/rebalance.py --help
```

Verify that normalized schema v1.3 preserves a valid holding quantity and a reference price with amount, currency, timestamp, and source, while rejecting tampering. Do not print a live token to test authentication. Verify only that the safe authentication status contains no token and that cache and output permissions are `0600`.

## Rebalancing Workflow

Run when `scripts/rebalance.py`, `stocksnet/rebalancing.py`, portfolio schema v1.3, policy handling, rebalancing prompts, or CIO/risk allocation behavior changes:

```bash
uv run pytest -q tests/test_rebalancing.py tests/test_portfolio.py tests/test_agent_prompt.py
uv run python scripts/rebalance.py --help
uv run python scripts/setup_codex_agents.py --smoke
```

Check these invariants in synthetic successful and failing scenarios:

- `scripts/advisor.py` remains `research_only / NO_TRADE` with null sizing; research scores are never converted mechanically into quantities.
- Policy v1.0 accepts only `user_approved` or `agent_assumption`, uses a timezone-aware `decisionAsOf`, KRW base currency, explicit `selfFinancing=true`, complete targets that sum to one, valid optional bands/caps, and required decimal-string `maxResidualWeight` plus `maxTargetDeviationWeight`.
- A supplied `quantityStep` must be a bounded positive decimal string; JSON numbers/booleans, excessive precision/scale/exponents, and microscopic or huge values fail before rendering or arithmetic. Omission alone selects the one-share default.
- Stage 1 reviews shared research and current exposure before targets. The CIO then creates a versioned draft, and Stage 2 requires both `portfolio_risk_quant` and `red_team_quant` to accept that exact allocation-semantic revision. Any semantic revision repeats both reviews; only `decisionAsOf` is late-bound from the final refresh.
- The final portfolio, reference prices, and FX are refreshed and re-normalized immediately before planning so the policy decision stays inside the fifteen-minute window.
- A positive addition requires a separate strict-schema `--instrument-identities-json` record with sourced observation/retrieval timestamps. Unknown or self-attestation fields such as `verified`, `authenticated`, `isVerified`, or `verificationStatus` fail; structural acceptance never claims provider authentication.
- `ADVISORY_SCENARIO` and `NO_ACTION` require a passing portfolio/policy/price/FX, instrument quantity-step, no-oversell, self-financing, cap/band, residual, and post-rounding per-target-deviation validation. Price freshness is measured at policy decision time; FX must also meet the decision-age and portfolio-synchronization limits.
- Planning NAV, values, and weights use quantity times base-currency reference price. Observed normalized values remain separate; accepted quote drift cannot leave a non-zero projected value at zero projected quantity or create a stale-value `NO_ACTION`.
- `RECOMMENDATION_NOT_GENERATED` has `recommendation_generated=false`; blocked allocation deltas are null or absent, never zero.
- Every status includes a standalone `planning_snapshot`; even malformed/missing portfolio input must still show policy-derived target rows and whether FX is required, while blocked observations remain `OBSERVED_NOT_CLEARED`. `policy_constraints` field provenance must remain separate from `engine_safety_limits`.
- A materially off-target all-zero rounded plan must fail with null quantities instead of becoming a successful `NO_ACTION`.
- Zero is emitted only for a genuine `HOLD` row in a successful calculation.
- Fractional steps are used only when explicitly supplied; a zero target can liquidate an existing fractional remainder exactly without permitting a general off-step adjustment.
- Every status preserves `execution_authorized=false`, `orders_submitted=false`, `requires_human_approval=true`, and `non_executable=true`; the engine imports no broker or order client.
- Output artifacts are owner-only from creation through publication and use atomic replacement. Shell redirection of a raw portfolio must occur only after `umask 077`.
- Supplemental-news 429s and sparse social data lower confidence but do not alone block arithmetic. Missing material ETF look-through freezes affected or overlapping exposure unless it prevents validation of a required portfolio constraint.

## Oversight Skill

Run when the repository portfolio-oversight skill changes:

```bash
uv run python scripts/setup_codex_agents.py --smoke
```

When Codex's system `skill-creator` package is available, also run its `quick_validate.py` against `.agents/skills/stocksnet-portfolio-oversight`; the installation path is environment-specific.

Forward-test both monitoring and naïve rebalancing requests. Monitoring without a trigger should return `NO_ACTION / MONITOR_ONLY`. A rebalance request without stored policy should continue with fully disclosed per-run `agent_assumption` targets, while a hard validation failure should return `RECOMMENDATION_NOT_GENERATED` with null quantities. Social-only coverage or a supplemental 429 must remain non-directional and should not by itself force a global stop. No path may submit, stage, export, modify, or cancel an order.

## Fed/FRED

Run when `scripts/fed.py` or macro packet behavior changed.

```bash
uv run python scripts/fed.py fed-dossier --days 365
```

If FRED keys or Fed endpoints fail, the workflow should degrade with explicit missing-data fields.

## Documentation-Only Changes

For docs-only changes:

```bash
uv run python scripts/setup_codex_agents.py --smoke
git diff --check
```

Run tests if the docs describe changed behavior, commands, or generated prompts.

## Completion Standard

A task is done when:

- The requested workflow is implemented or the blocker is explicit.
- Relevant gates pass.
- User-facing docs match actual commands.
- Secrets and private account payloads were not printed.
- Residual data-quality limits are stated.
- Unrelated user changes were not reverted.
