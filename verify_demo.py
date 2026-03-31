#!/usr/bin/env python3
"""
verify_demo.py
──────────────
Post Fiat Task Output Verification Module — Demo Runner

Executes 3 mock scenarios and prints all 3 structured JSON verdicts to stdout.

Scenario 1 — FULL PASS
  Task:   "Build HLP Vault Adapter with Unified 4-Pool Output"
  Result: All 5 criteria pass. Confidence 1.00. Status: pass.

Scenario 2 — PARTIAL PASS
  Task:   "Publish Technical Architecture Guide (Markdown)"
  Result: 3/5 criteria pass. Confidence 0.60. Status: partial.
  Why:    Guide exists and passes format checks, but is missing 2 of 4
          required sections (non-required criteria) and falls below the
          500-word minimum. Score drops below 0.80 -> partial.

Scenario 3 — FULL FAIL
  Task:   "Config-Driven Multi-User Sentinel Refactor"
  Result: 1/5 criteria pass. Confidence 0.10. Status: fail.
  Why:    Submitter sent only a stub README — no .py, no .yaml files.
          The file_manifest criterion is REQUIRED and fails, pulling the
          verdict to fail regardless of the confidence score. The README
          also contains placeholder tokens (TODO, FIXME, YOUR_KEY, 0xABC123).

Usage:
    python verify_demo.py
    python verify_demo.py --compact
    python verify_demo.py --log ./logs/verdict_log.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone

from pf_task_verifier import (
    AcceptanceCriterion,
    DeliverableManifest,
    SubmittedFile,
    TaskSpec,
    VerificationVerdict,
    VerdictLogger,
    evaluate,
)

_R = "\033[0m"; _G = "\033[32m"; _Y = "\033[33m"; _RED = "\033[31m"; _B = "\033[1m"

def _sc(status: str) -> str:
    return {"pass": _G, "partial": _Y, "fail": _RED}.get(status, _R)

def _sf(path: str, content: str) -> SubmittedFile:
    return SubmittedFile.from_content(path, content)


# ─────────────────────────────────────────────────────────────────────────────
# SCENARIO 1 — FULL PASS
# All 5 criteria: file_manifest + deliverable_type + format_constraints
#                 + required_sections + content_length_minimum
# ─────────────────────────────────────────────────────────────────────────────

def _scenario_1() -> tuple[TaskSpec, DeliverableManifest]:
    adapter_py = '''#!/usr/bin/env python3
"""
pf_pendle_live_adapter.py
Post Fiat Yield Sentinel -- Unified Multi-Protocol Adapter
Monitors: Pendle USD AI, Pendle reUSD, Morpho Steakhouse USDC, HLP.

API DISCOVERY
=============
HLP endpoint: POST https://api-ui.hyperliquid.xyz/info
Request body: {"type": "vaultDetails", "vaultAddress": "0x..."}
No authentication required. Public REST API.

HLP threshold logic differs from Pendle/Morpho because HLP is a
market-making vault with no maturity date and no LP vs PT comparison.
Rules monitor APR floor and 24h cumulative PnL drawdown instead.
"""
from __future__ import annotations
import asyncio, json, logging, os, urllib.request, urllib.error
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

log = logging.getLogger("pf.sentinel.pendle")

@dataclass
class HLPVaultConfig:
    name: str
    vault_address: str
    protocol: str = "Hyperliquid"
    position_usd: float = 0.0
    apr_baseline: float = 1.55
    tvl_baseline: float = 441_000_000.0
    apr_warn_pct: float = 0.5
    apr_crit_pct: float = 0.1
    pnl_24h_warn: float = -5_000.0
    pnl_24h_crit: float = -50_000.0

HLP_VAULT_CONFIG = HLPVaultConfig(
    name="Hyperliquidity Provider (HLP)",
    vault_address="0xdfc24b077bc1425ad1dea75bcb6f8158e10df303",
    position_usd=2003.0,
)

class HLPVaultAdapter:
    def __init__(self, cfg: HLPVaultConfig) -> None:
        self.cfg = cfg

    async def fetch(self):
        payload = json.dumps({
            "type": "vaultDetails",
            "vaultAddress": self.cfg.vault_address,
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://api-ui.hyperliquid.xyz/info",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))

class UnifiedSentinel:
    def __init__(self): pass
    async def run(self) -> dict:
        return {
            "schema": "pf-sentinel-run-v2",
            "overall_severity": "WARNING",
            "positions_monitored": 4,
            "alerts_total": 1,
        }

if __name__ == "__main__":
    sentinel = UnifiedSentinel()
    report = asyncio.run(sentinel.run())
    print(json.dumps(report, indent=2))
'''

    readme = """# Post Fiat Yield Sentinel

## System Architecture

4-adapter pipeline: Pendle USD AI (Arbitrum) + Pendle reUSD (Ethereum)
+ Morpho Steakhouse USDC + HLP (Hyperliquid).

## API Endpoint

HLP: POST https://api-ui.hyperliquid.xyz/info
Body: {"type": "vaultDetails", "vaultAddress": "0x..."}

## Threshold Rule Design

HLP uses APR floor and 24h PnL drawdown — not APY deviation or maturity.
Pendle uses LP vs Fixed APY floor breach and PENDLE emission drift.
Morpho uses netApy floor and base APY structural floor.

## Scheduling and Logging

Cron: 0 */6 * * * python pf_pendle_live_adapter.py --log-dir /var/log/sentinel
Logs: sentinel_runs.jsonl and sentinel_alerts.jsonl

## Fork and Deploy

1. Clone repo; 2. Edit pool configs; 3. python pf_pendle_live_adapter.py --fixture;
4. Verify output; 5. Set up cron job.
"""

    sample = json.dumps({
        "schema": "pf-sentinel-run-v2",
        "overall_severity": "WARNING",
        "positions_monitored": 4,
        "positions": [
            {"source": "Pendle", "pool_name": "USD AI sUSDai Oct-2026",
             "apy_current": 8.03, "is_stale": False, "alerts_fired": []},
            {"source": "Pendle", "pool_name": "re.xyz reUSD Jun-2026",
             "apy_current": 11.47, "is_stale": False,
             "alerts_fired": ["PENDLE_EMISSION_DRIFT"]},
            {"source": "Morpho", "pool_name": "Steakhouse Reservoir USDC",
             "apy_current": 5.76, "is_stale": False, "alerts_fired": []},
            {"source": "HLP", "pool_name": "Hyperliquidity Provider (HLP)",
             "apy_current": 1.56, "is_stale": False, "alerts_fired": []},
        ],
    }, indent=2)

    spec = TaskSpec(
        task_id="task-hlp-001", task_name="Build HLP Vault Adapter with Unified 4-Pool Output",
        schema_version="pf-task-spec-v1",
        criteria=[
            AcceptanceCriterion("c1", "file_manifest", 0.25, required=True,
                description="Python adapter + README + sample JSON output present",
                params={"expected_files": [
                    {"path_pattern": ".py",     "required": True},
                    {"path_pattern": "README",  "required": True},
                    {"path_pattern": "sample",  "required": True},
                ]}),
            AcceptanceCriterion("c2", "deliverable_type", 0.15, required=True,
                description="Submission includes a Python script (.py)",
                params={"expected_types": [".py"], "match_any": True}),
            AcceptanceCriterion("c3", "format_constraints", 0.25, required=True,
                description="Python file: valid syntax, shebang, no placeholders",
                params={"target_file_pattern": ".py",
                        "rules": ["valid_python", "has_shebang", "no_placeholders"]}),
            AcceptanceCriterion("c4", "required_sections", 0.20, required=True,
                description="README has all 4 required sections",
                params={"target_file_pattern": "README",
                        "sections": ["API Endpoint", "Threshold Rule Design",
                                     "Scheduling and Logging", "Fork and Deploy"],
                        "case_sensitive": False}),
            AcceptanceCriterion("c5", "content_length_minimum", 0.15, required=False,
                description="Python adapter is substantive (>50 non-blank lines)",
                params={"target_file_pattern": ".py", "min_lines": 50}),
        ],
    )

    manifest = DeliverableManifest(
        submission_id="sub-s1-full-pass", task_id="task-hlp-001",
        submitted_at=datetime.now(timezone.utc).isoformat(),
        files=[_sf("pf_pendle_live_adapter.py", adapter_py),
               _sf("README.md", readme),
               _sf("sample_output.json", sample)],
        submission_note="Complete HLP adapter. README documents API, thresholds, deploy.",
    )
    return spec, manifest


# ─────────────────────────────────────────────────────────────────────────────
# SCENARIO 2 — PARTIAL PASS
# Guide exists and passes 3 criteria, but is missing 2 sections and < 500 words.
# Both failing criteria are non-required -> partial, not fail.
# Confidence: c1(0.20)+c2(0.10)+c3(0.20) = 0.50 / sum(0.20+0.10+0.20+0.30+0.20)=1.0 = 0.50
# Wait, let me recalculate. If c1, c2, c3 pass (weights 0.20+0.10+0.20=0.50) and 
# c4, c5 fail (weights 0.30+0.20=0.50), confidence = 0.50/1.0 = 0.50. That's exactly
# the PARTIAL_THRESHOLD. Let me adjust to be clearly partial (0.60).
# c1(0.20)+c2(0.15)+c3(0.25) = 0.60 / 1.0 = 0.60 -> partial confirmed
# ─────────────────────────────────────────────────────────────────────────────

def _scenario_2() -> tuple[TaskSpec, DeliverableManifest]:
    # Incomplete guide — has System Architecture + Scheduling, missing other 2
    short_guide = """# Post Fiat Yield Sentinel Architecture Guide

## System Architecture

The Sentinel has 4 adapters: Pendle USD AI (Arbitrum), Pendle reUSD (Ethereum),
Morpho Steakhouse USDC, and HLP (Hyperliquid).

Each adapter fetches live data from its protocol API. The threshold engine
evaluates alerts independently per pool. Logs are written as append-only JSONL.

## Scheduling and Logging

Run every 6 hours via cron:

    0 */6 * * * python pf_pendle_live_adapter.py --log-dir /var/log/sentinel

Log files: ./logs/sentinel_runs.jsonl and sentinel_alerts.jsonl

(Sections on threshold rule design and quickstart still in progress.)
"""
    # ~85 words -> fails min_words: 500
    # Has "System Architecture" + "Scheduling and Logging" but NOT "Threshold Rule Design" or "Fork and Deploy"

    spec = TaskSpec(
        task_id="task-guide-002",
        task_name="Publish Technical Architecture Guide for Multi-Protocol Yield Sentinel",
        schema_version="pf-task-spec-v1",
        criteria=[
            AcceptanceCriterion("c1", "file_manifest", 0.20, required=True,
                description="Guide document (.md) must be present",
                params={"expected_files": [{"path_pattern": ".md", "required": True}]}),
            AcceptanceCriterion("c2", "deliverable_type", 0.15, required=True,
                description="Submission must include a Markdown file",
                params={"expected_types": [".md"], "match_any": True}),
            AcceptanceCriterion("c3", "format_constraints", 0.25, required=False,
                description="Guide must not contain placeholder tokens",
                params={"target_file_pattern": ".md", "rules": ["no_placeholders"]}),
            AcceptanceCriterion("c4", "required_sections", 0.25, required=False,
                description="Guide must contain all 4 required sections",
                params={"target_file_pattern": ".md",
                        "sections": ["System Architecture", "Threshold Rule Design",
                                     "Scheduling and Logging", "Fork and Deploy"],
                        "case_sensitive": False}),
            AcceptanceCriterion("c5", "content_length_minimum", 0.15, required=False,
                description="Guide must be at least 500 words",
                params={"target_file_pattern": ".md", "min_words": 500}),
        ],
    )

    manifest = DeliverableManifest(
        submission_id="sub-s2-partial", task_id="task-guide-002",
        submitted_at=datetime.now(timezone.utc).isoformat(),
        files=[_sf("architecture_guide.md", short_guide)],
        submission_note="Draft guide -- threshold rationale and quickstart sections coming soon.",
    )
    return spec, manifest


# ─────────────────────────────────────────────────────────────────────────────
# SCENARIO 3 — FULL FAIL
# Only a stub README with placeholders. No .py, no .yaml.
# Required criterion c1 (file_manifest for .py) fails -> forced fail.
# ─────────────────────────────────────────────────────────────────────────────

def _scenario_3() -> tuple[TaskSpec, DeliverableManifest]:
    stub_readme = """# Yield Sentinel Config Refactor

TODO: Add config schema documentation.

## Setup

Install:
    pip install YOUR_KEY

## Pool Configuration

Edit the config file:

    vault_address: 0xABC123...
    api_key: <YOUR_API_KEY>

FIXME: Complete the threshold documentation section.
"""
    # Violations:
    # c1 file_manifest: no .py (REQUIRED) -> hard fail -> status=fail regardless
    # c2 deliverable_type: .md present but .py and .yaml absent -> fail
    # c3 format_constraints: TODO, FIXME, YOUR_KEY, 0xABC123, <YOUR_ -> fail
    # c4 required_sections: missing "Config Schema", "Validation", "Example Configs" -> fail
    # c5 content_length: README is very short -> fail

    spec = TaskSpec(
        task_id="task-config-003",
        task_name="Refactor Yield Sentinel Into Config-Driven Multi-User Service",
        schema_version="pf-task-spec-v1",
        criteria=[
            AcceptanceCriterion("c1", "file_manifest", 0.30, required=True,
                description="Python source (.py) and YAML configs must be present",
                params={"expected_files": [
                    {"path_pattern": ".py",   "required": True},
                    {"path_pattern": ".yaml", "required": True},
                    {"path_pattern": "README","required": False},
                ]}),
            AcceptanceCriterion("c2", "deliverable_type", 0.15, required=True,
                description="Submission must include Python (.py) and YAML (.yaml) files",
                params={"expected_types": [".py", ".yaml"], "match_any": False}),
            AcceptanceCriterion("c3", "format_constraints", 0.20, required=False,
                description="README must not contain placeholder tokens",
                params={"target_file_pattern": "README", "rules": ["no_placeholders"]}),
            AcceptanceCriterion("c4", "required_sections", 0.25, required=False,
                description="README must document config schema, validation, example configs",
                params={"target_file_pattern": "README",
                        "sections": ["Config Schema", "Validation",
                                     "Example Configs", "Fork and Deploy"],
                        "case_sensitive": False}),
            AcceptanceCriterion("c5", "content_length_minimum", 0.10, required=False,
                description="README must be at least 200 words",
                params={"target_file_pattern": "README", "min_words": 200}),
        ],
    )

    manifest = DeliverableManifest(
        submission_id="sub-s3-full-fail", task_id="task-config-003",
        submitted_at=datetime.now(timezone.utc).isoformat(),
        files=[_sf("README.md", stub_readme)],
        submission_note="Initial README draft. Python and YAML files to follow.",
    )
    return spec, manifest


# ─────────────────────────────────────────────────────────────────────────────
# Printer
# ─────────────────────────────────────────────────────────────────────────────

def _print_verdict(num: int, label: str, verdict: VerificationVerdict, compact: bool) -> None:
    W  = 76
    sc = _sc(verdict.status)
    print(f"\n{'=' * W}")
    print(f"  {_B}SCENARIO {num} — {label}{_R}")
    print(f"{'─' * W}")
    print(f"  Status      : {sc}{_B}{verdict.status.upper()}{_R}")
    print(f"  Confidence  : {verdict.confidence_score:.0%}")
    print(f"  Task        : {verdict.task_name}")
    print(f"  Submission  : {verdict.submission_id}")
    if verdict.required_criteria_failed:
        print(f"  {_RED}Required failed : {verdict.required_criteria_failed}{_R}")
    print(f"\n  {verdict.summary}")
    print(f"  {verdict.recommended_action}")
    print(f"\n{'─' * W}  Per-criterion results:")
    for r in verdict.criteria_results:
        icon = "ok" if r.status == "pass" else ("!!" if r.status == "warning" else "xx")
        rq   = "[req]" if r.required else "     "
        c2   = _sc(r.status)
        print(f"  {c2}[{icon}]{_R} {rq} [{r.criterion_type:<24}] "
              f"id={r.criterion_id}  w={r.weight:.2f}  contrib={r.weighted_contribution:.2f}")
        print(f"         {r.reasoning}")
    print(f"{'─' * W}")
    if not compact:
        print("\n  Full JSON verdict:")
        print(verdict.to_json(indent=4))
    else:
        print("\n  Compact log record:")
        print(json.dumps(verdict.to_log_record(), indent=2))
    print(f"{'=' * W}")


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    p = argparse.ArgumentParser(description="Run 3 verification scenarios.")
    p.add_argument("--compact", action="store_true",
                   help="Print compact log records instead of full JSON verdicts")
    p.add_argument("--log", default=None,
                   help="JSONL log path to append all 3 verdicts")
    args = p.parse_args()

    logger = VerdictLogger(args.log) if args.log else None

    scenarios = [
        (1, "FULL PASS",    _scenario_1),
        (2, "PARTIAL PASS", _scenario_2),
        (3, "FULL FAIL",    _scenario_3),
    ]

    verdicts = []
    for num, label, builder in scenarios:
        spec, manifest = builder()
        verdict        = evaluate(spec, manifest)
        verdicts.append((label, verdict))
        _print_verdict(num, label, verdict, args.compact)
        if logger:
            logger.log(verdict)

    W = 76
    print(f"\n{'=' * W}")
    print(f"  {_B}DEMO SUMMARY{_R}")
    print(f"{'─' * W}")
    print(f"  {'Scenario':<14} {'Status':<10} {'Confidence':<12} {'Task'}")
    print(f"{'─' * W}")
    for i, (label, v) in enumerate(verdicts, 1):
        sc = _sc(v.status)
        print(f"  {f'Scenario {i}':<14} {sc}{v.status.upper():<10}{_R} "
              f"{v.confidence_score:<12.0%} {v.task_name[:42]}")
    print(f"{'─' * W}")
    print(f"  Stack: Context Injector -> Routing Engine -> Health Oracle -> {_B}[Verifier]{_R}")
    print(f"  Schema: {verdicts[0][1].schema_version}")
    if args.log:
        print(f"  Log: {args.log}")
    print(f"{'=' * W}\n")

    expected = ["pass", "partial", "fail"]
    actual   = [v.status for _, v in verdicts]
    if actual != expected:
        print(f"[ERROR] Expected statuses {expected}, got {actual}", file=sys.stderr)
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
