# AGENTS.md

This repository is agent-operated. Agents should use the local project workflow first, improve weak project surfaces when they block real use, and leave the repo more reproducible than they found it.

The human operator normally interacts through natural-language requests, not by running scripts directly. Treat scripts, config, tests, and docs as tools for the agent to execute and interpret on the user's behalf. Do not hand back a script command as the primary answer when the local workflow can be run in the current context.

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
- Treat the supplied listed securities as the complete current analysis sleeve. Cash, external assets or liabilities, taxes, and transaction costs are outside the present small-portfolio mandate unless the human explicitly expands it. Require common-currency holdings plus user-approved targets, bands, or limits before discussing exact percentage-point changes.
- Prefer deterministic local project tooling before model memory or broad web search.
- Use external web verification only after local evidence is collected, and separate external verification from project evidence.
- Treat every deterministic news item as monitor-only with zero directional weight until authenticated provenance is implemented; source labels and URL hosts alone are not proof.
- Treat deterministic `scripts/advisor.py` output as research-only. Its `NO_TRADE` gate, null sizing, data-quality constraints, and social-news gates must not be converted mechanically into an action.
- Execute the relevant local workflow for natural-language advisory or discovery requests; do not ask the human to run CLI commands unless local execution is blocked by credentials, permissions, or missing context.
- Avoid unnecessary function decomposition. Extract functions only when it improves readability, reuse, or testability.

## Natural-Language Stock Requests

If the user asks for an investment view, stock opinion, buy/sell/hold view, portfolio action, risk review, or agent debate for a listed company, use this project first.

Standing subagent authorization: the human operator has explicitly approved project specialist subagents for this workflow. Treat natural-language advisory and discovery requests in this repository as authorization to spawn the project role agents by default, unless the user asks for a serial or single-agent review. Host/tool policy still has final authority if a Codex surface blocks subagent calls.

Examples:

- `인텔에 대한 투자 의견 제시해주세요`
- `엔비디아 매수해도 될까요?`
- `Give me an investment view on Intel`
- `Run the agents for INTC`

Required flow:

1. Resolve the ticker in the agent context. Do not fail only because a company name is not in a local dictionary.

   ```bash
   uv run python scripts/agent_prompt.py "인텔에 대한 투자 의견 제시해주세요" --print-resolution
   ```

2. Collect evidence once in the main context.

   ```bash
   uv run python scripts/advisor.py analyze TICKER.US \
     --fetch-eodhd \
     --fetch-fed \
     --fetch-news-sources stocktwits reddit telegram gdelt sec rss \
     --news-source-days 14 \
     --news-source-limit 20 \
     --format json
   ```

3. Use parallel role review by default when Codex subagents are available. Share the same JSON evidence with all specialists. Do not let each subagent refetch EODHD, Fed/FRED, news, or portfolio data.

4. If subagents are unavailable or blocked, simulate the same roles serially and state that limitation.

5. Synthesize through `portfolio_cio_quant` or the main context. Include research rating, `action=no_trade`, `trade_gate=NO_TRADE`, null position delta/max position, review/invalidation conditions, confidence, opposing evidence, data gaps, and `requires_human_approval=true`. Keep sizing null until a typed policy and deterministic feasibility validator is implemented and independently tested.

Generate a coordination prompt only when another agent context needs to be handed the workflow:

```bash
uv run python scripts/agent_prompt.py "인텔에 대한 투자 의견 제시해주세요"
```

## Natural-Language Discovery Requests

If the user asks to find promising stocks, discover candidates from news, identify market-moving names, build a review queue, or screen source-driven opportunities, run the local discovery workflow before answering.

Standing subagent authorization applies to discovery follow-up analysis too: after candidates pass discovery gates, use project specialist subagents for advisory review by default unless blocked by the active Codex surface.

Default strict review queue:

```bash
uv run python scripts/news_sources.py discover \
  --sources all \
  --request "$USER_REQUEST" \
  --output data/discovery.json
```

Pass the original natural-language request through `--request` when the user expresses a theme such as AI, semiconductors, infrastructure, energy, banks, or China. Treat `single_source`, `social_only`, `no_trusted_source`, `instrument_unverified`, `theme_mismatch`, and source failures as data-quality gates. They limit confidence and sizing, but they are not directional evidence by themselves. For candidates that pass discovery, run the advisory workflow above before giving any investment view.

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

## Repository Portfolio Skill

The repository-scoped `$stocksnet-portfolio-oversight` skill lives in `.agents/skills/stocksnet-portfolio-oversight/`. Use it for portfolio health checks, drift or rebalancing consultations, cadence questions, and scheduled read-only oversight. Select the smallest applicable mode: `daily-monitor`, `monthly-drift`, `quarterly-review`, or `event-review`. The skill must preserve this project's research-only, no-order, human-approval, and listed-securities scope boundaries.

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
uv run python scripts/news_sources.py fetch INTC.US --sources stocktwits reddit telegram gdelt sec rss --days 14
uv run python scripts/news_sources.py discover --sources all
uv run python scripts/eodhd.py equity-dossier INTC.US --days 365
uv run python scripts/fed.py fed-dossier --days 365
```
