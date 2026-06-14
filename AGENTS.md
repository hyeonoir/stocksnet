# AGENTS.md

This repository is agent-operated. Agents should use the local project workflow first, improve weak project surfaces when they block real use, and leave the repo more reproducible than they found it.

Keep this file short. Put detailed operating rules in:

- `docs/agent-operating-model.md`
- `docs/self-improvement-playbook.md`
- `docs/quality-gates.md`
- `docs/advisory-agent-architecture.md`

## Core Rules

- Do not place, modify, or cancel orders.
- Do not print `.env`, API keys, access tokens, account secrets, or full private account payloads.
- Treat missing APIs, missing keys, rate limits, delayed data, and sparse news as data-quality limits.
- Final investment outputs must require human approval.
- Prefer deterministic local project tooling before model memory or broad web search.
- Use external web verification only after local evidence is collected, and separate external verification from project evidence.
- Avoid unnecessary function decomposition. Extract functions only when it improves readability, reuse, or testability.

## Natural-Language Stock Requests

If the user asks for an investment view, stock opinion, buy/sell/hold view, portfolio action, risk review, or agent debate for a listed company, use this project first.

Examples:

- `인텔에 대한 투자 의견 제시해주세요`
- `엔비디아 매수해도 될까요?`
- `Give me an investment view on Intel`
- `Run the agents for INTC`

Required flow:

1. Resolve the ticker. Do not fail only because a company name is not in a local dictionary.

   ```bash
   uv run python scripts/agent_prompt.py "인텔에 대한 투자 의견 제시해주세요" --print-resolution
   ```

2. Collect evidence once in the main context.

   ```bash
   uv run python scripts/advisor.py analyze TICKER.US \
     --fetch-eodhd \
     --fetch-fed \
     --fetch-news-sources stocktwits reddit gdelt sec rss \
     --news-source-days 14 \
     --news-source-limit 20 \
     --format json
   ```

3. Use parallel role review by default when Codex subagents are available and host policy permits them. Share the same JSON evidence with all specialists. Do not let each subagent refetch EODHD, Fed/FRED, news, or portfolio data.

4. If subagents are unavailable or blocked, simulate the same roles serially and state that limitation.

5. Synthesize through `portfolio_cio_quant` or the main context. Include rating, action, max position, entry/invalidation plan, confidence, opposing evidence, data gaps, and `requires_human_approval=true`.

Generate the coordination prompt with:

```bash
uv run python scripts/agent_prompt.py "인텔에 대한 투자 의견 제시해주세요"
```

## Project Subagents

Project-scoped agents live in `.codex/agents/`.

Use these roles for advisory work:

- `data_quality_quant`
- `macro_fed_quant`
- `price_technical_quant`
- `fundamental_valuation_quant`
- `news_event_quant`
- `portfolio_risk_quant`
- `red_team_quant`
- `portfolio_cio_quant`

Validate agent setup with:

```bash
uv run python scripts/setup_codex_agents.py --smoke
```

## Maintenance And Self-Improvement

For code or project-improvement tasks, follow `docs/self-improvement-playbook.md`.

Default maintenance loop:

1. Inspect the current implementation and tests before editing.
2. Identify whether the issue is a bug, integration gap, data-quality gap, reproducibility gap, or agent-entrypoint gap.
3. Fix the project surface, not only the immediate symptom.
4. Add or update tests when the behavior is reusable or likely to regress.
5. Update docs when setup, workflow, or agent behavior changes.
6. Run the relevant quality gates from `docs/quality-gates.md`.

Self-improvement triggers include hard-coded user-boundary mappings, silent fallbacks, local-only setup assumptions, duplicated API calls across agents, missing data-quality disclosure, and any case where a natural-language request bypasses this project.

## Useful Commands

```bash
uv run ruff check .
uv run pytest -q
uv run python scripts/setup_codex_agents.py --smoke
uv run python scripts/agent_prompt.py "Palantir 투자 의견 제시" --print-resolution
uv run python scripts/news_sources.py fetch INTC.US --sources stocktwits reddit gdelt sec rss --days 14
uv run python scripts/eodhd.py equity-dossier INTC.US --days 365
uv run python scripts/fed.py fed-dossier --days 365
```
