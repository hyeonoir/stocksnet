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
- `scripts/advisor.py`: deterministic evidence and decision packet builder.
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

Use `$stocksnet-portfolio-oversight` to separate daily exception monitoring, monthly drift review, quarterly full specialist review, and event-driven escalation. Treat the supplied listed securities as the complete analysis sleeve; cash, external assets or liabilities, taxes, and transaction costs are outside the current small-portfolio mandate. Daily monitoring is read-only and does not imply daily trading. Do not create a schedule merely because the user asks whether one would be appropriate; create it only after the user explicitly chooses a cadence.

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
- Avoid final portfolio action. `portfolio_cio_quant` may synthesize research and constraints but must preserve `NO_TRADE` and null sizing.

## Data And Safety Boundaries

- Missing data is not bullish or bearish.
- Deterministic advisory output is research-only and always carries a no-trade gate. Data quality, portfolio constraints, and red-team objections are not directional alpha.
- Source failures and weak attribution cap confidence and claim scope, but they do not prohibit an evidence-limited opinion.
- News sentiment is monitor-only catalyst context, not a price forecast.
- All deterministic news is zero-direction pending authenticated provenance. Social and messaging items remain higher-risk attention/manipulation sensors; even official-labelled raw items cannot alter position impact.
- Technicals are timing and risk overlays, not standalone alpha.
- Fundamentals must not be used for historical claims unless filing availability is known.
- Portfolio risk can override single-name conviction.
- Red-team objections reduce confidence and can force an unusable-research label; the trade gate remains no-trade in all cases.
- Orders remain outside this project.

## Output Standard

Investment outputs should include:

- Ticker and ticker-resolution confidence.
- Research rating, `action=no_trade`, and `trade_gate=NO_TRADE`.
- Null maximum position and position delta until a typed policy/feasibility validator exists.
- Review plan and invalidation conditions, not an executable entry plan.
- Evidence by role.
- Opposing evidence.
- Data-quality limits.
- `requires_human_approval=true`.

Maintenance outputs should include:

- What changed.
- Why it changed.
- Files changed.
- Commands run.
- Residual risks or skipped checks.
