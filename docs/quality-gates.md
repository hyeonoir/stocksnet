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
- Raw mixed-currency portfolios block sizing until explicitly normalized with timezone-aware decision, portfolio, retrieval, reference-price, and FX observations plus an FX source. Fixed retrieval, fifteen-minute decision-age, and synchronization limits must pass; normalized output remains `pointInTimeCertified=false` and labels arithmetic as the operator-defined listed-securities sleeve. Cash and external assets remain deliberately outside scope, while absent user-approved targets/bands still block exact sizing.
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
uv run pytest -q tests/test_portfolio.py tests/test_toss_invest.py
uv run python scripts/toss_invest.py --help
```

Do not print a live token to test authentication. Verify only that the safe authentication status contains no token and that cache permissions are `0600`.

## Oversight Skill

Run when the repository portfolio-oversight skill changes:

```bash
uv run python scripts/setup_codex_agents.py --smoke
```

When Codex's system `skill-creator` package is available, also run its `quick_validate.py` against `.agents/skills/stocksnet-portfolio-oversight`; the installation path is environment-specific.

Forward-test the skill with a missing-policy or social-only scenario. It should return `NO_ACTION / MONITOR_ONLY`, `POLICY_INPUT_REQUIRED`, or `NO_TRADE`, never an autonomous order or inferred target allocation.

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
