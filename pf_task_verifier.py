#!/usr/bin/env python3
"""
pf_task_verifier.py - Post Fiat Middleware Stack: Task Output Verification Module

Pipeline: Context Injector -> Routing Engine -> Health Oracle -> [Verifier]

5 criterion types: deliverable_type | required_sections | format_constraints
                   content_length_minimum | file_manifest

Verdict schema: pf-verdict-v1  |  verdict_id = uuid4 hex (mirrors signal_id)
"""
from __future__ import annotations
import ast, dataclasses, hashlib, json, os, re, uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

SPEC_SCHEMA_VERSION    = "pf-task-spec-v1"
VERDICT_SCHEMA_VERSION = "pf-verdict-v1"
PASS_THRESHOLD         = 0.80
PARTIAL_THRESHOLD      = 0.50

# ---- Input dataclasses -------------------------------------------------------

@dataclass
class AcceptanceCriterion:
    criterion_id:   str
    criterion_type: str
    weight:         float
    required:       bool
    description:    str
    params:         dict = field(default_factory=dict)

@dataclass
class TaskSpec:
    task_id:        str
    task_name:      str
    schema_version: str
    criteria:       list[AcceptanceCriterion] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict) -> "TaskSpec":
        return cls(
            task_id=d["task_id"], task_name=d["task_name"],
            schema_version=d.get("schema_version", SPEC_SCHEMA_VERSION),
            criteria=[AcceptanceCriterion(
                criterion_id=c["criterion_id"], criterion_type=c["criterion_type"],
                weight=float(c.get("weight", 0.2)), required=bool(c.get("required", True)),
                description=c.get("description", ""), params=c.get("params", {}),
            ) for c in d.get("criteria", [])],
        )

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(dataclasses.asdict(self), indent=indent, default=str)

@dataclass
class SubmittedFile:
    path:       str
    size_bytes: int
    sha256:     str
    content:    Optional[str]
    line_count: int = 0
    word_count: int = 0
    char_count: int = 0

    @classmethod
    def from_content(cls, path: str, content: str) -> "SubmittedFile":
        enc = content.encode("utf-8")
        return cls(
            path=path, size_bytes=len(enc),
            sha256=hashlib.sha256(enc).hexdigest(), content=content,
            line_count=len([l for l in content.splitlines() if l.strip()]),
            word_count=len(content.split()), char_count=len(content),
        )

    @classmethod
    def from_path(cls, path: str, base_dir: str = ".") -> "SubmittedFile":
        with open(os.path.join(base_dir, path), "rb") as f: raw = f.read()
        sha = hashlib.sha256(raw).hexdigest()
        try:
            c = raw.decode("utf-8")
            return cls(path=path, size_bytes=len(raw), sha256=sha, content=c,
                       line_count=len([l for l in c.splitlines() if l.strip()]),
                       word_count=len(c.split()), char_count=len(c))
        except UnicodeDecodeError:
            return cls(path=path, size_bytes=len(raw), sha256=sha, content=None)

@dataclass
class DeliverableManifest:
    submission_id:   str
    task_id:         str
    submitted_at:    str
    files:           list[SubmittedFile] = field(default_factory=list)
    submission_note: str = ""

    @classmethod
    def from_dict(cls, d: dict) -> "DeliverableManifest":
        return cls(
            submission_id=d["submission_id"], task_id=d["task_id"],
            submitted_at=d.get("submitted_at", ""),
            files=[SubmittedFile(
                path=f["path"], size_bytes=f.get("size_bytes", 0),
                sha256=f.get("sha256", ""), content=f.get("content"),
                line_count=f.get("line_count", 0), word_count=f.get("word_count", 0),
                char_count=f.get("char_count", 0),
            ) for f in d.get("files", [])],
            submission_note=d.get("submission_note", ""),
        )

    def find_files(self, pattern: str) -> list[SubmittedFile]:
        p = pattern.lower()
        return [f for f in self.files if p in f.path.lower()]

# ---- Output dataclasses — match AlertPayload conventions --------------------

@dataclass
class CriterionResult:
    criterion_id:          str
    criterion_type:        str
    status:                str    # pass | fail | warning
    required:              bool
    weight:                float
    weighted_contribution: float  # weight if pass, 0.0 if fail
    reasoning:             str
    detail:                dict = field(default_factory=dict)

@dataclass
class VerificationVerdict:
    verdict_id:              str    # uuid4 hex — mirrors signal_id in AlertPayload
    schema_version:          str    # pf-verdict-v1
    task_id:                 str
    task_name:               str
    submission_id:           str
    evaluated_at:            str
    status:                  str    # pass | partial | fail
    confidence_score:        float
    criteria_results:        list[CriterionResult] = field(default_factory=list)
    required_criteria_failed: list[str] = field(default_factory=list)
    summary:                 str = ""
    recommended_action:      str = ""

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(dataclasses.asdict(self), indent=indent, default=str)

    def to_log_record(self) -> dict:
        """Compact form for JSONL append — mirrors _build_run_log_entry pattern."""
        return {
            "verdict_id":       self.verdict_id,
            "schema_version":   self.schema_version,
            "task_id":          self.task_id,
            "task_name":        self.task_name,
            "submission_id":    self.submission_id,
            "evaluated_at":     self.evaluated_at,
            "status":           self.status,
            "confidence_score": round(self.confidence_score, 4),
            "criteria_passed":  sum(1 for r in self.criteria_results if r.status == "pass"),
            "criteria_failed":  sum(1 for r in self.criteria_results if r.status == "fail"),
            "required_failed":  self.required_criteria_failed,
            "summary":          self.summary,
        }

# ---- Evaluators -------------------------------------------------------------

def _eval_deliverable_type(c: AcceptanceCriterion, m: DeliverableManifest) -> CriterionResult:
    expected  = [t.lower() for t in c.params.get("expected_types", [])]
    match_any = c.params.get("match_any", True)
    if not expected:
        return CriterionResult(c.criterion_id, c.criterion_type, "fail", c.required,
                               c.weight, 0.0, "No expected_types specified.")
    submitted_exts = {os.path.splitext(f.path)[1].lower() for f in m.files}
    matched        = [e for e in expected if e in submitted_exts]
    if match_any:
        passed    = len(matched) > 0
        reasoning = f"Found {len(matched)}/{len(expected)} expected type(s): {matched or 'none'}. Submitted: {sorted(submitted_exts)}."
    else:
        missing   = [e for e in expected if e not in submitted_exts]
        passed    = len(missing) == 0
        reasoning = f"All types required. {'All present.' if passed else f'Missing: {missing}.'}"
    return CriterionResult(c.criterion_id, c.criterion_type, "pass" if passed else "fail",
                           c.required, c.weight, c.weight if passed else 0.0, reasoning,
                           {"expected": expected, "matched": matched, "submitted": sorted(submitted_exts)})

def _eval_required_sections(c: AcceptanceCriterion, m: DeliverableManifest) -> CriterionResult:
    pattern   = c.params.get("target_file_pattern", "")
    sections  = c.params.get("sections", [])
    case_sens = c.params.get("case_sensitive", False)
    text_files = [f for f in (m.find_files(pattern) if pattern else m.files) if f.content is not None]
    if not text_files:
        return CriterionResult(c.criterion_id, c.criterion_type, "fail", c.required,
                               c.weight, 0.0, f"No text file matching '{pattern}' found.")
    search  = "\n".join(f.content for f in text_files)
    if not case_sens: search = search.lower()
    found   = [s for s in sections if (s if case_sens else s.lower()) in search]
    missing = [s for s in sections if s not in found]
    passed  = len(missing) == 0
    reasoning = (f"Checked {len(text_files)} file(s) matching '{pattern}'. "
                 f"{len(found)}/{len(sections)} sections found."
                 + (f" Missing: {missing}" if missing else " All present."))
    return CriterionResult(c.criterion_id, c.criterion_type, "pass" if passed else "fail",
                           c.required, c.weight, c.weight if passed else 0.0, reasoning,
                           {"found": found, "missing": missing, "files": [f.path for f in text_files]})

_PLACEHOLDER_RE = re.compile(r"\bTODO\b|\bFIXME\b|0x[Aa][Bb][Cc]123|YOUR_KEY|<YOUR_|PLACEHOLDER", re.IGNORECASE)

def _eval_format_constraints(c: AcceptanceCriterion, m: DeliverableManifest) -> CriterionResult:
    pattern    = c.params.get("target_file_pattern", "")
    rules      = c.params.get("rules", [])
    text_files = [f for f in (m.find_files(pattern) if pattern else m.files) if f.content is not None]
    if not text_files:
        return CriterionResult(c.criterion_id, c.criterion_type, "fail", c.required,
                               c.weight, 0.0, f"No text file matching '{pattern}' found.")
    target  = text_files[0]
    content = target.content
    results: dict[str, tuple[bool, str]] = {}
    for rule in rules:
        if rule == "valid_json":
            try:    json.loads(content); results[rule] = (True, "Valid JSON.")
            except json.JSONDecodeError as e: results[rule] = (False, f"Invalid JSON: {e}")
        elif rule == "valid_yaml":
            try:
                import yaml as _y; _y.safe_load(content); results[rule] = (True, "Valid YAML.")
            except Exception:
                try:    json.loads(content); results[rule] = (True, "Valid JSON (YAML superset).")
                except: results[rule] = (False, "Neither valid YAML nor JSON.")
        elif rule == "valid_python":
            try:    ast.parse(content); results[rule] = (True, "ast.parse() passed — no syntax errors.")
            except SyntaxError as e: results[rule] = (False, f"SyntaxError at line {e.lineno}: {e.msg}")
        elif rule == "no_placeholders":
            hits = _PLACEHOLDER_RE.findall(content)
            if hits: results[rule] = (False, f"Found {len(hits)} placeholder token(s): {list(set(hits))[:5]}")
            else:    results[rule] = (True, "No placeholder tokens.")
        elif rule == "has_shebang":
            first = content.splitlines()[0] if content.splitlines() else ""
            ok    = first.startswith("#!")
            results[rule] = (ok, f"Shebang {'found' if ok else 'missing'}: {first!r}")
        elif rule == "no_print_only":
            try:
                tree   = ast.parse(content)
                stmts  = [n for n in ast.walk(tree) if isinstance(n, ast.stmt)]
                prints = [n for n in stmts if isinstance(n, ast.Expr)
                          and isinstance(getattr(n,"value",None), ast.Call)
                          and getattr(getattr(n.value,"func",None),"id","") == "print"]
                ok = len(prints) < len(stmts)
                results[rule] = (ok, f"{len(stmts)} stmts, {len(prints)} bare print() calls.")
            except SyntaxError: results[rule] = (False, "Cannot check — syntax errors.")
        else:
            results[rule] = (False, f"Unknown rule '{rule}'.")
    failed = [r for r, (ok, _) in results.items() if not ok]
    passed = len(failed) == 0
    reasoning = (f"File: {target.path}. {len(rules)-len(failed)}/{len(rules)} rules passed."
                 + (f" Failed: {failed}." if failed else " All rules passed."))
    return CriterionResult(c.criterion_id, c.criterion_type, "pass" if passed else "fail",
                           c.required, c.weight, c.weight if passed else 0.0, reasoning,
                           {"target": target.path,
                            "rules": {r: {"passed": ok, "detail": msg} for r,(ok,msg) in results.items()}})

def _eval_content_length_minimum(c: AcceptanceCriterion, m: DeliverableManifest) -> CriterionResult:
    pattern    = c.params.get("target_file_pattern", "")
    min_lines  = int(c.params.get("min_lines", 0))
    min_words  = int(c.params.get("min_words", 0))
    min_chars  = int(c.params.get("min_chars", 0))
    text_files = [f for f in (m.find_files(pattern) if pattern else m.files) if f.content is not None]
    if not text_files:
        return CriterionResult(c.criterion_id, c.criterion_type, "fail", c.required,
                               c.weight, 0.0, f"No text file matching '{pattern}' found.")
    t = text_files[0]
    checks: list[tuple[str, int, int, bool]] = []
    if min_lines: checks.append(("lines", t.line_count, min_lines, t.line_count >= min_lines))
    if min_words: checks.append(("words", t.word_count, min_words, t.word_count >= min_words))
    if min_chars: checks.append(("chars", t.char_count, min_chars, t.char_count >= min_chars))
    passed    = all(ok for _, _, _, ok in checks)
    parts     = [f"{l}: {a}/{mn} {'ok' if ok else 'FAIL'}" for l,a,mn,ok in checks]
    reasoning = (f"File: {t.path}. "
                 + ("No thresholds." if not checks else f"Size checks: {', '.join(parts)}."))
    return CriterionResult(c.criterion_id, c.criterion_type,
                           "pass" if (passed or not checks) else "fail",
                           c.required, c.weight,
                           c.weight if (passed or not checks) else 0.0, reasoning,
                           {"target": t.path,
                            "checks": [{"metric":l,"actual":a,"min":mn,"passed":ok} for l,a,mn,ok in checks]})

def _eval_file_manifest(c: AcceptanceCriterion, m: DeliverableManifest) -> CriterionResult:
    ef_list = c.params.get("expected_files", [])
    if not ef_list:
        return CriterionResult(c.criterion_id, c.criterion_type, "fail", c.required,
                               c.weight, 0.0, "No expected_files in params.")
    results       = []
    hard_failures = 0
    for ef in ef_list:
        pat    = ef.get("path_pattern", "")
        is_req = ef.get("required", True)
        exp_h  = ef.get("sha256_expected")
        hits   = m.find_files(pat)
        if not hits:
            if is_req: hard_failures += 1
            results.append({"pattern": pat, "status": "fail" if is_req else "warning",
                            "reason": f"No file matching '{pat}' found."})
            continue
        f = hits[0]
        if exp_h:
            if f.sha256.lower() == exp_h.lower():
                results.append({"pattern": pat, "status": "pass", "file": f.path,
                                "reason": f"Found '{f.path}' with matching SHA-256."})
            else:
                hard_failures += 1
                results.append({"pattern": pat, "status": "fail", "file": f.path,
                                "reason": f"SHA-256 mismatch. Expected {exp_h[:16]}..., got {f.sha256[:16]}..."})
        else:
            results.append({"pattern": pat, "status": "pass", "file": f.path,
                            "reason": f"Found '{f.path}'."})
    passed    = hard_failures == 0
    reasoning = (f"{sum(1 for r in results if r['status']=='pass')}/{len(ef_list)} "
                 f"manifest checks passed. {hard_failures} hard failure(s).")
    return CriterionResult(c.criterion_id, c.criterion_type, "pass" if passed else "fail",
                           c.required, c.weight, c.weight if passed else 0.0, reasoning,
                           {"file_checks": results})

_EVALUATORS = {
    "deliverable_type":       _eval_deliverable_type,
    "required_sections":      _eval_required_sections,
    "format_constraints":     _eval_format_constraints,
    "content_length_minimum": _eval_content_length_minimum,
    "file_manifest":          _eval_file_manifest,
}

# ---- Aggregator -------------------------------------------------------------

def _aggregate(spec: TaskSpec, manifest: DeliverableManifest,
               results: list[CriterionResult]) -> VerificationVerdict:
    total_w    = sum(r.weight for r in results) or 1.0
    confidence = min(1.0, sum(r.weighted_contribution for r in results) / total_w)
    req_failed = [r.criterion_id for r in results if r.required and r.status == "fail"]
    status     = ("fail"    if (req_failed or confidence < PARTIAL_THRESHOLD)
                  else "partial" if confidence < PASS_THRESHOLD
                  else "pass")
    n_pass = sum(1 for r in results if r.status == "pass")
    summary = (f"Task '{spec.task_name}': {status.upper()}. "
               f"Confidence {confidence:.0%}. {n_pass}/{len(results)} criteria passed."
               + (f" Required failed: {req_failed}." if req_failed else ""))
    if status == "pass":
        action = "Approve submission — all acceptance criteria met."
    elif status == "partial":
        failed_ids = [r.criterion_id for r in results if r.status == "fail"]
        action = f"Request revision. {len(failed_ids)} non-critical criterion(s) failed: {failed_ids}."
    else:
        action = (f"Reject. {len(req_failed)} required criterion(s) failed: {req_failed}."
                  if req_failed else
                  f"Reject. Confidence {confidence:.0%} below {PARTIAL_THRESHOLD:.0%} minimum.")
    return VerificationVerdict(
        verdict_id=uuid.uuid4().hex, schema_version=VERDICT_SCHEMA_VERSION,
        task_id=spec.task_id, task_name=spec.task_name, submission_id=manifest.submission_id,
        evaluated_at=datetime.now(timezone.utc).isoformat(),
        status=status, confidence_score=round(confidence, 4),
        criteria_results=results, required_criteria_failed=req_failed,
        summary=summary, recommended_action=action,
    )

# ---- Public interface -------------------------------------------------------

def evaluate(spec: TaskSpec, manifest: DeliverableManifest) -> VerificationVerdict:
    results = []
    for c in spec.criteria:
        ev = _EVALUATORS.get(c.criterion_type)
        if ev is None:
            results.append(CriterionResult(c.criterion_id, c.criterion_type, "fail",
                                           c.required, c.weight, 0.0,
                                           f"Unknown type '{c.criterion_type}'. Supported: {sorted(_EVALUATORS)}."))
        else:
            results.append(ev(c, manifest))
    return _aggregate(spec, manifest, results)

def evaluate_from_dicts(spec_dict: dict, manifest_dict: dict) -> VerificationVerdict:
    return evaluate(TaskSpec.from_dict(spec_dict), DeliverableManifest.from_dict(manifest_dict))

# ---- Verdict logger — append-only JSONL ------------------------------------

class VerdictLogger:
    def __init__(self, log_path: str = "./logs/verdict_log.jsonl") -> None:
        self.log_path = log_path
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
    def log(self, verdict: VerificationVerdict) -> None:
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(verdict.to_log_record(), default=str) + "\n")

# ---- CLI -------------------------------------------------------------------

if __name__ == "__main__":
    import argparse, sys
    p = argparse.ArgumentParser(description="Evaluate a submission against a task spec.")
    p.add_argument("--spec",     required=True)
    p.add_argument("--manifest", required=True)
    p.add_argument("--log",      default=None)
    p.add_argument("--compact",  action="store_true")
    args = p.parse_args()
    with open(args.spec)     as f: spec_d = json.load(f)
    with open(args.manifest) as f: man_d  = json.load(f)
    v = evaluate_from_dicts(spec_d, man_d)
    print(json.dumps(v.to_log_record(), indent=2) if args.compact else v.to_json())
    if args.log: VerdictLogger(args.log).log(v)
    sys.exit(0 if v.status == "pass" else 1)
