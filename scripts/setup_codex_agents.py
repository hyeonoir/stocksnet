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
    missing_skill_files = [str(path.relative_to(ROOT_DIR)) for path in (skill_file, skill_interface) if not path.exists()]
    if missing_skill_files:
        raise SystemExit("Missing repository oversight skill files: " + ", ".join(missing_skill_files))
    skill_text = skill_file.read_text(encoding="utf-8")
    interface_text = skill_interface.read_text(encoding="utf-8")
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
        "daily-monitor",
        "monthly-drift",
        "quarterly-review",
        "event-review",
        "NO_ACTION / MONITOR_ONLY",
    )
    missing_skill_fragments = [fragment for fragment in required_skill_fragments if fragment not in skill_text]
    if missing_skill_fragments:
        raise SystemExit("Repository oversight skill missing fragments: " + ", ".join(missing_skill_fragments))
    if "$stocksnet-portfolio-oversight" not in interface_text:
        raise SystemExit("Repository oversight skill interface must explicitly invoke $stocksnet-portfolio-oversight")
    print("OK repository oversight skill is present and structurally validated")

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


if __name__ == "__main__":
    main()
