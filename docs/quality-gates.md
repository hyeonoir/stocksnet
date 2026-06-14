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

## News Sources

Run when `scripts/news_sources.py` or `stocksnet/news_sources.py` changed.

```bash
uv run python scripts/news_sources.py list-sources
uv run python scripts/news_sources.py fetch INTC.US --sources stocktwits reddit telegram gdelt sec rss --days 14 --limit 20
```

Check that source failures are reported in `source_status` and do not become directional signals.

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
