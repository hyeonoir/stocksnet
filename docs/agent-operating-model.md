# Agent Operating Model

This project is designed to be used by agents, maintained by agents, and reviewed by agents.

The human operator usually asks in natural language and does not directly run project scripts. The main agent owns intent, scope, local execution, safety, and final synthesis. Subagents own bounded read-heavy analysis. Scripts and tests enforce repeatable behavior.

The operator has given standing authorization for project specialist subagents in advisory and discovery workflows. Inside this repository, a natural-language investment or discovery request should be treated as an explicit request to use the project role agents by default, unless the user asks for serial or single-agent review. If the active Codex surface still blocks subagent calls, degrade to serial role simulation and disclose that limitation.

## Surfaces

- Natural-language chat: primary user interface for advisory, discovery, and maintenance requests.
- `AGENTS.md`: short durable instructions loaded by Codex.
- `.codex/agents/`: project-scoped specialist agent definitions.
- `.agents/skills/stocksnet-portfolio-oversight/`: repository-scoped oversight skill, available to Codex from this project tree.
- `scripts/agent_prompt.py`: coordination prompt generator for handoffs or fresh agent contexts.
- `scripts/advisor.py`: deterministic single-security research packet builder; always research-only with null sizing.
- `scripts/portfolio.py`: common-currency portfolio normalizer; schema v1.3 preserves quantity and provenance-bearing reference prices.
- `scripts/rebalance.py`: deterministic, non-executable quantity-step and feasibility calculator.
- `scripts/news_sources.py`, `scripts/fed.py`, `scripts/eodhd.py`: data-source CLIs.
- `scripts/setup_codex_agents.py`: subagent setup validation.
- `docs/`: detailed operating rules and architecture notes.
- `tests/`: regression checks for behavior that agents must not break.

## Default Task Routing

### Investment Advisory Request

Use this route for natural-language stock questions.

1. Resolve the ticker with `scripts/agent_prompt.py --print-resolution`.
2. Run `scripts/advisor.py analyze` once to collect structured evidence.
3. Run parallel subagent role review when available; the standing project authorization covers ordinary natural-language advisory requests.
4. Use serial role simulation only when subagents are unavailable, blocked, or the user asks for it.
5. Produce an advisory-only final answer with human approval required.

Do not answer from model memory first. Do not start with broad web search. Do not let subagents independently refetch the same APIs.

Do not give the human a command list as a substitute for the work. Run the local commands yourself when the current environment has the needed files and credentials. If execution is blocked, state the blocker and the exact data-quality implication.

### Portfolio Rebalancing Request

Use this route whenever ordinary Korean or English implies changing a portfolio, including `포트폴리오 좀 정리해줘. 뭘 몇 주 사고팔아?` and `What should I buy and sell in my portfolio, and how many shares?`. Do not require the operator to name `$stocksnet-portfolio-oversight`, `rebalance-consult`, a policy schema, or a CLI.

1. Route automatically to `$stocksnet-portfolio-oversight` in `rebalance-consult` mode.
2. Retrieve and normalize an initial complete listed-securities sleeve, collect research evidence once, and share it with the specialist roles. In Stage 1, `portfolio_risk_quant` reviews current exposure and `red_team_quant` challenges the research conclusions before targets exist. Supplemental-news 429s or sparse social coverage limit confidence; they do not by themselves stop the consultation.
3. Keep each `scripts/advisor.py` result at `research_only / NO_TRADE` with null sizing. The CIO then creates a complete, versioned typed-policy draft; it does not calculate share deltas. Prefer a user-supplied or stored policy. If neither exists, continue with a disclosed, per-run `agent_assumption`: long horizon, medium risk, diversification-first, KRW base, and self-financing within the supplied listed-securities sleeve. Disclose every numeric target, band, cap, quantity step, and required tolerance; do not save or describe the assumption as user-approved.
4. In Stage 2, both `portfolio_risk_quant` and `red_team_quant` independently return `ACCEPT`, `REVISE`, or `BLOCK` for the exact same allocation-semantic revision. Only a revision accepted by both can reach the calculator. Any target, band, cap, quantity-step, exclusion, or tolerance change creates a new revision and repeats both reviews. If the CIO changes user-approved values, the revised policy becomes `agent_assumption` unless the user approves it. A `BLOCK` or hard data-quality `FAIL` returns `RECOMMENDATION_NOT_GENERATED` without calculating quantities.
5. Verify positive additions against separate sourced and timestamped upstream identity evidence. Pass it with `--instrument-identities-json`, outside policy approval; calculator structure checks do not authenticate a provider or real-world listing.
6. Research evidence may be collected earlier, but review can exceed the normalizer's fifteen-minute decision window. Immediately before `scripts/rebalance.py plan`, refresh and re-normalize holdings, reference prices, and FX. Only `decisionAsOf` is late-bound to that final planning snapshot; any other policy change reopens Stage 2.
7. Present positive or negative step-aligned quantity changes only when the deterministic result is `ADVISORY_SCENARIO` or `NO_ACTION`. Policy v1.0 requires explicit `selfFinancing=true` and decimal-string `maxResidualWeight` plus `maxTargetDeviationWeight`. `quantityStep` defaults to one share; use a smaller bounded decimal string only with evidence that the instrument/account supports it. A zero target may use an exact fractional liquidation. On `RECOMMENDATION_NOT_GENERATED`, report the blockers and say quantities were not generated; a missing delta is never zero. Zero is valid only for a `HOLD` row in a successfully validated result.

Unavailable material ETF look-through should normally freeze or avoid increasing the affected ETF and known overlapping exposure while review continues elsewhere. It becomes a global blocker only when a required portfolio constraint cannot be validated. Every scenario remains non-executable and requires human approval; never create a broker payload, limit price, time-in-force, or order instructions.

### Project Maintenance Request

Use this route for bugs, setup problems, workflow gaps, or code improvements.

1. Inspect the current code and tests.
2. Reproduce or characterize the failure.
3. Classify the issue.
4. Fix the project surface that caused the failure.
5. Add or update tests when the issue can recur.
6. Update docs when the user workflow changes.
7. Run the relevant quality gates.

### Portfolio Oversight Or Cadence Request

Use `$stocksnet-portfolio-oversight` to separate `rebalance-consult`, daily exception monitoring, monthly drift review, quarterly full specialist review, and event-driven escalation. Treat the supplied listed securities as the complete analysis sleeve; cash, external assets or liabilities, taxes, and transaction costs are outside the current small-portfolio mandate. A missing durable policy blocks a literal drift comparison, but the agent should offer or automatically use `rebalance-consult` with a disclosed per-run assumption when the user's actual intent is a rebalance recommendation. Daily monitoring is read-only and does not imply daily trading. A cadence-bearing current-action request such as `I want monthly rebalancing for my portfolio` is one consultation, not scheduling authority. Create a read-only recurring task only for affirmative, explicit schedule, automatic-run, or reminder intent and only when the scheduler actually succeeds. Negated language and questions about whether or how to automate remain guidance.

### Setup Or Portability Request

Use this route when the user asks whether the project works on another machine.

1. Keep operational requirements in README.
2. Keep mechanical agent validation in scripts.
3. Do not auto-edit `.env` beyond documented templates.
4. Do not hide missing API keys or permissions. Report them as setup limits.

## Parallel Role Review

Parallel review is useful for interpretation, challenge, and summary. It is wasteful for duplicate data collection.

Main context responsibilities:

- Resolve ticker identity.
- Collect EODHD, Fed/FRED, news, and portfolio evidence once.
- Save run artifacts under `data/advisory-runs/` when producing advisory or discovery work, including discovery JSON, candidate advisory JSON, and available subagent review notes.
- Strip secrets and avoid printing private payloads.
- Provide shared JSON evidence to specialists.
- Own final synthesis and user-facing answer.

Subagent responsibilities:

- Stay within the assigned role.
- Review shared evidence and data gaps.
- Return stance, confidence, evidence, risks, and missing data.
- Preserve useful qualitative judgment. Structured fields are audit summaries, not a replacement for citing source evidence, objections, and uncertainty in prose.
- Never invent or hand-calculate share deltas. Single-security research packets preserve `NO_TRADE` and null sizing. In `rebalance-consult`, `portfolio_cio_quant` may synthesize complete typed targets and constraints, but only `scripts/rebalance.py` may calculate quantities.

## Data And Safety Boundaries

- Missing data is not bullish or bearish.
- Deterministic single-security advisory output is research-only and always carries a no-trade gate. Data quality, portfolio constraints, and red-team objections are not directional alpha.
- Deterministic rebalancing output is a separate feasibility result, not a conversion of the research score. It can show a non-executable `ADVISORY_SCENARIO` only after portfolio, policy, price, FX, separate identity evidence for additions, self-financing, instrument quantity-step, oversell, cap, residual, and post-rounding target-deviation checks pass.
- Source failures and weak attribution cap confidence and claim scope, but they do not prohibit an evidence-limited opinion.
- News sentiment is monitor-only catalyst context, not a price forecast.
- All deterministic news is zero-direction pending authenticated provenance. Social and messaging items remain higher-risk attention/manipulation sensors; even official-labelled raw items cannot alter position impact.
- Technicals are timing and risk overlays, not standalone alpha.
- Fundamentals must not be used for historical claims unless filing availability is known.
- Portfolio risk can override single-name conviction.
- Red-team objections reduce confidence and can force an unusable-research label; the trade gate remains no-trade in all cases.
- Missing policy defaults to a disclosed per-run assumption only for `rebalance-consult`; it does not silently become a durable user preference or enable scheduled breach monitoring.
- Missing or blocked quantities remain null or absent. Never render them as zero shares.
- Orders, order tickets, broker exports, execution parameters, and autonomous execution remain outside this project.

## Output Standard

Single-security research outputs should include:

- Ticker and ticker-resolution confidence.
- Research rating, `action=no_trade`, and `trade_gate=NO_TRADE`.
- Null maximum position and position delta; portfolio sizing belongs only to the separate rebalancing route.
- Review plan and invalidation conditions, not an executable entry plan.
- Evidence by role.
- Opposing evidence.
- Data-quality limits.
- `requires_human_approval=true`.

Rebalancing outputs should include:

- `rebalance-consult` mode and the complete listed-securities sleeve basis.
- Policy source (`user_approved` or `agent_assumption`), every numeric target/band/cap/step/tolerance, and field-level `policy_constraints` provenance separated from `engine_safety_limits`.
- Stage-2 user-facing `policy_review_status` and both reviewers for the exact accepted revision; these are orchestration disclosures, not deterministic or cryptographic attestations.
- Final `planning_snapshot` holdings, price, FX, retrieval, and decision timestamps, with `point_in_time_certified=false`.
- Separate upstream identity provenance for proposed additions and the explicit limitation that structural acceptance does not authenticate the provider or listing.
- Engine status: `ADVISORY_SCENARIO`, `NO_ACTION`, or `RECOMMENDATION_NOT_GENERATED`.
- Positive or negative quantity-step-aligned deltas only after validation passes, plus projected weights, gross sells/buys, unallocated rounding proceeds, and maximum target deviation.
- Opposing evidence, source failures, ETF limitations, and other confidence limits.
- `execution_authorized=false`, `orders_submitted=false`, `requires_human_approval=true`, and `non_executable=true`.

Maintenance outputs should include:

- What changed.
- Why it changed.
- Files changed.
- Commands run.
- Residual risks or skipped checks.
