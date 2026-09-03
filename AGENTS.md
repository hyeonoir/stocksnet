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
- Treat the supplied listed securities as the complete current analysis sleeve. Cash, external assets or liabilities, taxes, and transaction costs are outside the present small-portfolio mandate unless the human explicitly expands it. A rebalance consultation may use user-approved constraints or a clearly disclosed per-run `agent_assumption` policy; exact quantities require the separate deterministic feasibility validator to pass.
- Prefer deterministic local project tooling before model memory or broad web search.
- Use external web verification only after local evidence is collected, and separate external verification from project evidence.
- Treat every deterministic news item as monitor-only with zero directional weight until authenticated provenance is implemented; source labels and URL hosts alone are not proof.
- Treat deterministic `scripts/advisor.py` output as research-only. Its `NO_TRADE` gate, null sizing, data-quality constraints, and social-news gates must not be converted mechanically into an action. A separate validated `scripts/rebalance.py` result may be shown only as a non-executable `ADVISORY_SCENARIO` after specialist review.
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

5. Synthesize through `portfolio_cio_quant` or the main context. Include research rating, `action=no_trade`, `trade_gate=NO_TRADE`, null position delta/max position, review/invalidation conditions, confidence, opposing evidence, data gaps, and `requires_human_approval=true`. A single-security research packet never supplies trade sizing; use the separate portfolio rebalancing flow for a requested allocation scenario.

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

## Natural-Language Portfolio Rebalancing

If the user asks to rebalance a portfolio, recommend portfolio changes, decide what to buy or sell, or say how many shares to adjust, use `$stocksnet-portfolio-oversight` in `rebalance-consult` mode. Infer this intent from ordinary Korean or English; never require the user to know the mode name, policy schema, or CLI.

A pure question about what rebalancing means or how often to monitor or rebalance is portfolio-oversight guidance: do not resolve a ticker, fetch private holdings, or create a schedule. A genuine current-action request remains one `rebalance-consult` even when it includes a cadence, such as `I want monthly rebalancing for my portfolio`; it does not authorize recurring trading or create automation. Route only affirmative, explicit schedule, automatic-run, or reminder intent to the app's safe read-only scheduling path. Negation and questions about whether or how to automate are not creation authority. Never claim a recurring task exists unless the scheduler actually succeeded.

1. Retrieve an initial portfolio snapshot for context. Collect security research evidence once in the main context and share it with the specialist roles. Stage 1 includes data, macro, technical, fundamental, and news review plus a current-exposure pass by `portfolio_risk_quant` and a research-conclusion challenge by `red_team_quant`. Keep every `scripts/advisor.py` packet at `research_only / NO_TRADE` with null sizing.
2. The CIO then creates a complete versioned typed policy draft with every target, band, cap, quantity step, explicit `selfFinancing=true`, and required decimal-string `maxResidualWeight` plus `maxTargetDeviationWeight`. A supplied `quantityStep` must be a bounded decimal string accepted by the engine; omission alone selects the one-share default. Prefer user-supplied or stored targets and limits. If none exist, continue with a per-run `agent_assumption` policy using the disclosed defaults: long horizon, medium risk, diversification-first, self-financing listed-securities sleeve, and taxes, transaction costs, cash, and external assets outside scope. Do not save that assumption as the user's durable preference or let the CIO calculate share deltas.
3. In Stage 2, send that exact allocation-semantic policy revision—targets, bands, caps, quantity steps, exclusions, and required tolerances—to both `portfolio_risk_quant` and `red_team_quant`; each returns `ACCEPT`, `REVISE`, or `BLOCK`. Only a revision accepted by both may reach the calculator. Any substantive numeric revision repeats both reviews. Stored and user-approved policies also receive Stage 2 review; a CIO-modified revision cannot remain `user_approved` unless the user approves the changed values. `BLOCK` or hard data-quality `FAIL` returns `RECOMMENDATION_NOT_GENERATED` without quantities.
4. Verify real issuer/instrument identity upstream with separate sourced and timestamped typed evidence, especially for additions; a caller Boolean is not proof. Supply positive additions through the calculator's strict-schema `--instrument-identities-json` input, never inside the policy. Unknown and self-attestation fields fail closed. The engine validates syntax and cross-input consistency, not provider authentication or real-world identity. Immediately before planning, refresh and normalize holdings, current prices, and FX once without refetching research. Late-bind `decisionAsOf` from this refresh and update the planning snapshot; that timestamp is outside Stage 2's allocation-semantic revision identity. Any other policy-field change reopens both reviews. Include explicit FX when any current or proposed target is foreign. Run `scripts/rebalance.py plan` only with the accepted final policy and final snapshot.
5. Present quantities only when the deterministic result is `ADVISORY_SCENARIO` or `NO_ACTION`. If it returns `RECOMMENDATION_NOT_GENERATED`, say quantities were not generated and report its blockers. Missing or blocked quantities are null or absent, never zero shares. A zero adjustment is valid only in a successfully validated `HOLD` row.

Every scenario must report `policy_source`, `policy_approval_status`, validated `policy_constraints` with field provenance, `engine_safety_limits`, `planning_snapshot`, and user-facing `policy_review_status` plus `reviewers`, and preserve `execution_authorized=false`, `orders_submitted=false`, `requires_human_approval=true`, and `non_executable=true`. Policy-review disclosure describes orchestration; it is not a cryptographic or deterministic-engine attestation and must not be fabricated in engine JSON. Never submit, stage, export, modify, or cancel a broker order.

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

The repository-scoped `$stocksnet-portfolio-oversight` skill lives in `.agents/skills/stocksnet-portfolio-oversight/`. Use it for portfolio health checks, rebalancing consultations, drift, cadence questions, and scheduled read-only oversight. Select the smallest applicable mode: `rebalance-consult`, `daily-monitor`, `monthly-drift`, `quarterly-review`, or `event-review`. The skill must preserve this project's research/advisory-only, no-order, human-approval, and listed-securities scope boundaries.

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
