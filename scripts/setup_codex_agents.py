#!/usr/bin/env python3
"""Validate stocksnet project-scoped Codex subagent definitions."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib


ROOT_DIR = Path(__file__).resolve().parents[1]
EXPECTED_AGENTS = {
    "data_quality_quant",
    "macro_fed_quant",
    "price_technical_quant",
    "fundamental_valuation_quant",
    "news_event_quant",
    "portfolio_risk_quant",
    "red_team_quant",
    "portfolio_cio_quant",
}
EXPECTED_DOCS = {
    "AGENTS.md",
    "docs/agent-operating-model.md",
    "docs/self-improvement-playbook.md",
    "docs/quality-gates.md",
    "docs/advisory-agent-architecture.md",
}
REPOSITORY_SKILL = ROOT_DIR / ".agents" / "skills" / "stocksnet-portfolio-oversight"
EXPECTED_REBALANCE_FILES = {
    "scripts/rebalance.py",
    "stocksnet/rebalancing.py",
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate project Codex subagent setup")
    parser.add_argument("--smoke", action="store_true", help="Run an offline prompt-generation smoke test")
    args = parser.parse_args()

    missing_docs = sorted(path for path in EXPECTED_DOCS if not (ROOT_DIR / path).exists())
    if missing_docs:
        raise SystemExit("Missing agent operating docs: " + ", ".join(missing_docs))
    print("OK agent operating docs are present")

    skill_file = REPOSITORY_SKILL / "SKILL.md"
    skill_interface = REPOSITORY_SKILL / "agents" / "openai.yaml"
    skill_reference = REPOSITORY_SKILL / "references" / "rebalance-consult.md"
    missing_skill_files = [
        str(path.relative_to(ROOT_DIR))
        for path in (skill_file, skill_interface, skill_reference)
        if not path.exists()
    ]
    if missing_skill_files:
        raise SystemExit("Missing repository oversight skill files: " + ", ".join(missing_skill_files))
    skill_text = skill_file.read_text(encoding="utf-8")
    interface_text = skill_interface.read_text(encoding="utf-8")
    skill_reference_text = skill_reference.read_text(encoding="utf-8")
    skill_sections = skill_text.split("---", 2)
    if len(skill_sections) != 3 or skill_sections[0].strip():
        raise SystemExit("Repository oversight skill must start with YAML frontmatter")
    frontmatter = {}
    for line in skill_sections[1].strip().splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            frontmatter[key.strip()] = value.strip()
    if frontmatter.get("name") != "stocksnet-portfolio-oversight":
        raise SystemExit("Repository oversight skill frontmatter has an invalid name")
    if not frontmatter.get("description"):
        raise SystemExit("Repository oversight skill frontmatter is missing a description")
    required_skill_fragments = (
        "name: stocksnet-portfolio-oversight",
        "listed-securities portfolio",
        "rebalance-consult",
        "daily-monitor",
        "monthly-drift",
        "quarterly-review",
        "event-review",
        "agent_assumption",
        "Stage 1",
        "Stage 2",
        "--instrument-identities-json",
        "planning_snapshot",
        "engine_safety_limits",
        "ADVISORY_SCENARIO",
        "RECOMMENDATION_NOT_GENERATED",
        "execution_authorized=false",
        "orders_submitted=false",
        "requires_human_approval=true",
        "non_executable=true",
        "NO_ACTION / MONITOR_ONLY",
    )
    missing_skill_fragments = [fragment for fragment in required_skill_fragments if fragment not in skill_text]
    if missing_skill_fragments:
        raise SystemExit("Repository oversight skill missing fragments: " + ", ".join(missing_skill_fragments))
    if "$stocksnet-portfolio-oversight" not in interface_text:
        raise SystemExit("Repository oversight skill interface must explicitly invoke $stocksnet-portfolio-oversight")
    required_reference_fragments = (
        "quantityStep",
        "selfFinancing=true",
        "maxResidualWeight",
        "maxTargetDeviationWeight",
        "--instrument-identities-json",
        "Unknown fields fail closed",
        "policy_review_status=ACCEPTED",
        "portfolio_risk_quant",
        "red_team_quant",
        "planning_snapshot",
        "engine_safety_limits",
        "exact fractional exit",
        "refresh and re-normalize",
        "ADVISORY_SCENARIO",
        "NO_ACTION",
        "RECOMMENDATION_NOT_GENERATED",
    )
    missing_reference_fragments = [
        fragment for fragment in required_reference_fragments if fragment not in skill_reference_text
    ]
    if missing_reference_fragments:
        raise SystemExit(
            "Repository rebalance reference missing fragments: "
            + ", ".join(missing_reference_fragments)
        )
    print("OK repository oversight skill is present and structurally validated")

    missing_rebalance_files = sorted(
        path for path in EXPECTED_REBALANCE_FILES if not (ROOT_DIR / path).exists()
    )
    if missing_rebalance_files:
        raise SystemExit("Missing deterministic rebalancing files: " + ", ".join(missing_rebalance_files))
    engine_text = (ROOT_DIR / "stocksnet" / "rebalancing.py").read_text(encoding="utf-8")
    required_engine_fragments = (
        '"ADVISORY_SCENARIO"',
        '"NO_ACTION"',
        '"RECOMMENDATION_NOT_GENERATED"',
        '"execution_authorized"',
        '"orders_submitted"',
        '"requires_human_approval"',
        '"non_executable"',
        '"planning_snapshot"',
        '"engine_safety_limits"',
        '"max_target_deviation_weight"',
        '"PROPOSED_ADDITION_IDENTITY_REQUIRED"',
        '"INSTRUMENT_IDENTITY_SELF_ATTESTATION_UNSUPPORTED"',
        '"TARGET_DEVIATION_LIMIT_EXCEEDED"',
        '"quantity_step_decimal_string_required"',
        'raw.get("quantityStep", "1")',
    )
    missing_engine_fragments = [
        fragment for fragment in required_engine_fragments if fragment not in engine_text
    ]
    if missing_engine_fragments:
        raise SystemExit(
            "Deterministic rebalancing engine missing contract fragments: "
            + ", ".join(missing_engine_fragments)
        )
    print("OK deterministic non-executable rebalancing files are present")

    agents_dir = ROOT_DIR / ".codex" / "agents"
    if not agents_dir.exists():
        raise SystemExit("Missing .codex/agents directory. Project subagents cannot be discovered.")

    found_agents = set()
    for path in sorted(agents_dir.glob("*.toml")):
        with path.open("rb") as file:
            payload = tomllib.load(file)
        name = payload.get("name")
        if not name:
            raise SystemExit(f"Agent file missing name: {path}")
        if name != path.stem:
            raise SystemExit(f"Agent name does not match filename: {path.name} -> {name}")
        for field in ("description", "developer_instructions"):
            if not str(payload.get(field) or "").strip():
                raise SystemExit(f"Agent file missing {field}: {path.name}")
        found_agents.add(name)

    missing_agents = sorted(EXPECTED_AGENTS - found_agents)
    if missing_agents:
        raise SystemExit("Missing project agent definitions: " + ", ".join(missing_agents))

    required_role_contracts = {
        "data_quality_quant": ("separate identity-evidence input", "does not authenticate"),
        "portfolio_cio_quant": ("Stage 1", "Stage 2", "maxTargetDeviationWeight", "decisionAsOf"),
        "portfolio_risk_quant": ("Stage 1", "Stage 2", "ACCEPT, REVISE, or BLOCK"),
        "red_team_quant": ("Stage 1", "Stage 2", "ACCEPT, REVISE, or BLOCK"),
    }
    for agent_name, fragments in required_role_contracts.items():
        agent_text = (agents_dir / f"{agent_name}.toml").read_text(encoding="utf-8")
        missing_fragments = [fragment for fragment in fragments if fragment not in agent_text]
        if missing_fragments:
            raise SystemExit(
                f"Agent {agent_name} missing rebalancing contract fragments: "
                + ", ".join(missing_fragments)
            )

    print("OK project Codex agents are present:")
    for agent in sorted(found_agents):
        print(f"- {agent}")

    if args.smoke:
        if not shutil.which("uv"):
            raise SystemExit("uv is required for --smoke. Install uv or run without --smoke.")
        result = subprocess.run(
            [
                "uv",
                "run",
                "python",
                "scripts/agent_prompt.py",
                "인텔 투자 의견 제시",
                "--offline-symbol-resolution",
            ],
            cwd=ROOT_DIR,
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            sys.stderr.write(result.stderr)
            raise SystemExit(result.returncode)
        required_phrases = (
            "기본 모드는 병렬 role review",
            "standing authorization",
            "data_quality_quant",
            "portfolio_cio_quant",
            "검증된 상장증권 슬리브",
        )
        missing_phrases = [phrase for phrase in required_phrases if phrase not in result.stdout]
        if missing_phrases:
            raise SystemExit("Prompt smoke test missing phrases: " + ", ".join(missing_phrases))
        print("OK prompt smoke test generated parallel role-review instructions")

        for request in (
            "내 포트폴리오 리밸런싱해줘. 뭘 몇 주 사고팔면 돼?",
            "What should I buy and sell in my portfolio, and how many shares?",
            "I want monthly rebalancing for my portfolio",
        ):
            result = subprocess.run(
                [
                    "uv",
                    "run",
                    "python",
                    "scripts/agent_prompt.py",
                    request,
                    "--offline-symbol-resolution",
                ],
                cwd=ROOT_DIR,
                check=False,
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                sys.stderr.write(result.stderr)
                raise SystemExit(result.returncode)
            required_rebalance_phrases = (
                "$stocksnet-portfolio-oversight",
                "rebalance-consult",
                "scripts/rebalance.py plan",
                "source=agent_assumption",
                "preliminary 단계",
                "portfolio_risk_quant의 현재 노출/context 검토",
                "red_team_quant의 research-conclusion challenge",
                "동일한 exact allocation-semantic policy draft revision",
                "둘 다 `ACCEPT`한 경우에만",
                "selfFinancing=true",
                "maxResidualWeight",
                "maxTargetDeviationWeight",
                "--instrument-identities-json",
                "planning_snapshot",
                "policy_constraints",
                "engine_safety_limits",
                "final planning refresh에서 late-bind",
                "ADVISORY_SCENARIO",
                "NO_ACTION",
                "RECOMMENDATION_NOT_GENERATED",
                "수량 미산출",
                "holdings, prices, FX를 다시 수집·정규화",
                "execution_authorized=false",
                "orders_submitted=false",
                "requires_human_approval=true",
                "non_executable=true",
            )
            missing_phrases = [phrase for phrase in required_rebalance_phrases if phrase not in result.stdout]
            if missing_phrases:
                raise SystemExit(
                    f"Rebalance prompt smoke test missing phrases for {request!r}: "
                    + ", ".join(missing_phrases)
                )
        print("OK naïve Korean and English requests route to rebalance-consult")

        for request in (
            "Automatically rebalance my portfolio monthly",
            "Rebalance my portfolio automatically every month",
            "Set up recurring monthly rebalancing for my portfolio",
            "Set up a recurring monthly rebalancing for my portfolio",
            "Run an automated monthly review of my portfolio",
            "Create a monthly reminder to review my portfolio",
            "Set up automated monthly portfolio monitoring",
            "매월 포트폴리오 자동점검해줘",
            "Schedule a monthly review of Nvidia",
            "Remind me monthly to review Nvidia",
        ):
            result = subprocess.run(
                [
                    "uv",
                    "run",
                    "python",
                    "scripts/agent_prompt.py",
                    request,
                    "--offline-symbol-resolution",
                ],
                cwd=ROOT_DIR,
                check=False,
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                sys.stderr.write(result.stderr)
                raise SystemExit(result.returncode)
            required_schedule_phrases = (
                "명시적 scheduling 요청",
                "read-only monitoring/review",
                "recurring_task_created=false",
            )
            missing_phrases = [
                phrase for phrase in required_schedule_phrases if phrase not in result.stdout
            ]
            if missing_phrases:
                raise SystemExit(
                    f"Schedule prompt smoke test missing phrases for {request!r}: "
                    + ", ".join(missing_phrases)
                )
        print("OK explicit automatic rebalancing requests route to safe scheduled oversight")

        routing_boundaries = (
            (
                "Should I buy or sell Nvidia?",
                "NVDA.US에 대한 read-only 투자 의견",
                "무엇을 얼마나 조정할지 인간 승인용",
            ),
            (
                "What stocks should I buy and sell?",
                "source-driven 종목 discovery",
                "무엇을 얼마나 조정할지 인간 승인용",
            ),
            (
                "Explain the schedule for portfolio reviews",
                "개념이나 적절한 점검 주기",
                "recurring_task_created=false",
            ),
            (
                "Explain how to automatically rebalance my portfolio",
                "개념이나 적절한 점검 주기",
                "recurring_task_created=false",
            ),
            (
                "Do not automatically rebalance my portfolio",
                "개념이나 적절한 점검 주기",
                "recurring_task_created=false",
            ),
            (
                "포트폴리오 자동 리밸런싱의 장단점은?",
                "개념이나 적절한 점검 주기",
                "recurring_task_created=false",
            ),
            (
                "What are the risks of automatically rebalancing a portfolio?",
                "개념이나 적절한 점검 주기",
                "recurring_task_created=false",
            ),
            (
                "자동 리밸런싱 해도 될까요?",
                "개념이나 적절한 점검 주기",
                "recurring_task_created=false",
            ),
            (
                "Would you recommend automatic portfolio rebalancing?",
                "개념이나 적절한 점검 주기",
                "recurring_task_created=false",
            ),
        )
        for request, expected_phrase, forbidden_phrase in routing_boundaries:
            result = subprocess.run(
                [
                    "uv",
                    "run",
                    "python",
                    "scripts/agent_prompt.py",
                    request,
                    "--offline-symbol-resolution",
                ],
                cwd=ROOT_DIR,
                check=False,
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                sys.stderr.write(result.stderr)
                raise SystemExit(result.returncode)
            if expected_phrase not in result.stdout or forbidden_phrase in result.stdout:
                raise SystemExit(
                    f"Routing boundary smoke test failed for {request!r}: "
                    f"expected {expected_phrase!r}, forbade {forbidden_phrase!r}"
                )
        print("OK research, discovery, guidance, and scheduling routing boundaries are distinct")


if __name__ == "__main__":
    main()
