# Self-Improvement Playbook

Use this playbook when the project behavior is brittle, incomplete, hard to operate, or inconsistent with the agent operating model.

The goal is not to refactor for aesthetics. The goal is to remove failure modes that block real advisory use or agent maintenance.

## Improvement Triggers

Treat these as signals to inspect and likely improve the project:

- A natural-language request bypasses local project tooling.
- A user-boundary feature depends only on a fixed dictionary or hard-coded list.
- A command exits early when it could degrade with a clear data-quality warning.
- A data-source failure is treated as a bullish or bearish signal.
- A workflow requires undocumented local state.
- Setup works on one machine but is not reproducible from README.
- Subagents duplicate API calls instead of sharing evidence.
- A final investment answer omits missing data, source failures, or confidence limits.
- Manual user inputs cannot be merged into the evidence pipeline.
- Tests cover helper behavior but not the user-facing workflow.
- Documentation describes a workflow that no script or test validates.

The ticker-resolution issue is the reference example: a static alias map at the natural-language entrypoint was not enough. The correct fix was dynamic symbol resolution, unresolved fallback behavior, docs, and tests.

## Issue Classification

Classify before editing:

- `bug`: implemented behavior is wrong.
- `integration_gap`: pieces exist but the user workflow does not connect them.
- `data_quality_gap`: missing, stale, failed, or ambiguous data is not surfaced.
- `portability_gap`: another machine cannot reproduce the workflow.
- `agent_entrypoint_gap`: an agent cannot discover the right workflow from natural language.
- `safety_gap`: secrets, orders, or unsupported claims can leak into output.
- `test_gap`: important behavior has no regression coverage.
- `doc_gap`: setup or workflow knowledge exists only in the current conversation.

## Fix Standard

A good fix usually includes:

- Minimal code change that addresses the failure mode.
- A user-facing CLI or agent-entrypoint behavior that does not silently fail.
- Tests for reusable behavior.
- Documentation when setup, workflow, or agent behavior changes.
- Clear degradation when external data is unavailable.

Avoid fixes that only patch the observed example. If the issue is at a user boundary, solve the class of inputs.

## Decision Rules

- Prefer structured parsers and APIs over ad hoc string matching.
- Prefer a deterministic local step before asking the model to infer facts.
- Prefer explicit unresolved states over false certainty.
- Prefer one shared evidence fetch over per-agent duplicate fetches.
- Prefer small, tested workflow improvements over broad rewrites.
- Preserve existing public CLI behavior unless the old behavior is unsafe or clearly broken.
- Do not add abstractions unless they reduce real complexity, reuse, or test burden.

## Review Checklist

Before finishing a self-improvement task, check:

- Does the natural-language path use this project first?
- Does the code fail closed or degrade explicitly?
- Are missing keys, rate limits, and source failures reported as data-quality limits?
- Can another machine discover the setup path from README?
- Are subagent files still valid?
- Did tests cover the behavior that failed?
- Did docs change when user workflow changed?
- Did the final answer state what was not verified?

## Anti-Patterns

Avoid:

- Static alias maps as the only way to handle open-ended company names.
- Hidden network calls in tests.
- Subagents doing independent data collection for the same ticker.
- Broad web search before local evidence collection.
- Advice without a data-quality section.
- Committing generated local data, caches, or secrets.
- Adding one-off helper functions that only rename a single expression.
- Refactors that make the advisory path harder to audit.
