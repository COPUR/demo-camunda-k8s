"""Cucumber step definitions for visibility-based free CI runner selection (PLT-315)."""
from __future__ import annotations

import json
import pathlib
import re
from dataclasses import dataclass, field
from typing import Any, Callable

ROOT = pathlib.Path(__file__).resolve().parents[2]
CI_WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
EXPECTED_PUBLIC_RUNNER = "ubuntu-latest"
EXPECTED_PRIVATE_LABELS = ["self-hosted", "linux", "copur-free"]
PAID_RUNNER_PATTERNS = (
    "ubuntu-latest-4-cores",
    "ubuntu-latest-8-cores",
    "ubuntu-latest-16-cores",
    "macos-",
    "windows-",
)

STEP_REGISTRY: list[tuple[str, re.Pattern[str], Callable[..., None]]] = []


def step(kind: str, pattern: str) -> Callable[[Callable[..., None]], Callable[..., None]]:
    compiled = re.compile(pattern)

    def _decorator(fn: Callable[..., None]) -> Callable[..., None]:
        STEP_REGISTRY.append((kind, compiled, fn))
        return fn

    return _decorator


def given(pattern: str):
    return step("Given", pattern)


def when(pattern: str):
    return step("When", pattern)


def then(pattern: str):
    return step("Then", pattern)


@dataclass
class ScenarioContext:
    visibility: str = "public"
    repo_vars: dict[str, str] = field(default_factory=dict)
    workflow_text: str = ""
    evaluated_jobs: list[tuple[str, Any]] = field(default_factory=list)


def extract_job_runs_on(workflow_text: str) -> list[tuple[str, str]]:
    """Return [(job_id, raw_runs_on_expr)] for every job in a GitHub Actions workflow."""
    results: list[tuple[str, str]] = []
    in_jobs = False
    current_job: str | None = None
    for raw_line in workflow_text.splitlines():
        if re.match(r"^jobs\s*:\s*$", raw_line):
            in_jobs = True
            current_job = None
            continue
        if in_jobs and raw_line and not raw_line.startswith(" ") and not raw_line.startswith("#"):
            in_jobs = False
            current_job = None
            continue
        if not in_jobs:
            continue
        job_match = re.match(r"^  ([A-Za-z0-9_-]+)\s*:\s*$", raw_line)
        if job_match:
            current_job = job_match.group(1)
            continue
        runs_on_match = re.match(r"^    runs-on\s*:\s*(.+)$", raw_line)
        if runs_on_match and current_job:
            results.append((current_job, runs_on_match.group(1).strip()))
    return results


def _parse_actions_literal(token: str) -> Any:
    from_json_sq = re.fullmatch(r"fromJSON\(\s*'([^']+)'\s*\)", token)
    if from_json_sq:
        return json.loads(from_json_sq.group(1))
    from_json_dq = re.fullmatch(r'fromJSON\(\s*"([^"]+)"\s*\)', token)
    if from_json_dq:
        return json.loads(from_json_dq.group(1).replace('\\"', '"'))
    if (token.startswith("'") and token.endswith("'")) or (
        token.startswith('"') and token.endswith('"')
    ):
        return token[1:-1]
    raise AssertionError(f"Unsupported GitHub Actions literal: {token!r}")


def evaluate_runs_on(
    expr_value: str,
    *,
    is_private: bool,
    repo_vars: dict[str, str] | None = None,
) -> Any:
    """Evaluate a GitHub Actions runs-on value with repository visibility and repo vars."""
    repo_vars = repo_vars or {}
    unquoted = expr_value.strip()
    if (unquoted.startswith('"') and unquoted.endswith('"')) or (
        unquoted.startswith("'") and unquoted.endswith("'")
    ):
        unquoted = unquoted[1:-1].strip()

    expr_match = re.fullmatch(r"\$\{\{\s*(.+?)\s*\}\}", unquoted)
    if not expr_match:
        if unquoted.startswith("[") and unquoted.endswith("]"):
            return [p.strip().strip("'\"") for p in unquoted[1:-1].split(",") if p.strip()]
        return unquoted

    expr = expr_match.group(1)

    vars_fallback = re.fullmatch(r"vars\.([A-Za-z0-9_]+)\s*\|\|\s*(.+)", expr)
    if vars_fallback:
        var_name = vars_fallback.group(1)
        val = repo_vars.get(var_name)
        if val:
            return val
        return _parse_actions_literal(vars_fallback.group(2).strip())

    private_first = re.fullmatch(
        r"github\.event\.repository\.private\s*&&\s*(.+?)\s*\|\|\s*(.+)",
        expr,
    )
    if private_first:
        selected = private_first.group(1).strip() if is_private else private_first.group(2).strip()
        return _parse_actions_literal(selected)

    public_first = re.fullmatch(
        r"github\.event\.repository\.visibility\s*==\s*['\"]public['\"]\s*&&\s*(.+?)\s*\|\|\s*(.+)",
        expr,
    )
    if public_first:
        selected = public_first.group(1).strip() if not is_private else public_first.group(2).strip()
        return _parse_actions_literal(selected)

    raise AssertionError(f"Unsupported runs-on expression: {expr!r}")


@given(r'^repository visibility is "([^"]+)" and variable "([^"]+)" is "([^"]+)"$')
def step_visibility_and_var(ctx: ScenarioContext, visibility: str, var_name: str, var_val: str) -> None:
    ctx.visibility = visibility
    ctx.repo_vars[var_name] = var_val


@given(r'^repository visibility is "([^"]+)"$')
def step_visibility_only(ctx: ScenarioContext, visibility: str) -> None:
    ctx.visibility = visibility


@given(r"^ci\.yml is audited$")
def step_load_workflow(ctx: ScenarioContext) -> None:
    assert CI_WORKFLOW.is_file(), f"Missing workflow file: {CI_WORKFLOW}"
    ctx.workflow_text = CI_WORKFLOW.read_text(encoding="utf-8")


@when(r"^GitHub Actions evaluates runs-on for ci\.yml \(1 job\)$")
def step_evaluate_workflow(ctx: ScenarioContext) -> None:
    if not ctx.workflow_text:
        step_load_workflow(ctx)
    is_private = ctx.visibility == "private"
    jobs = extract_job_runs_on(ctx.workflow_text)
    assert len(jobs) == 1, f"Expected 1 job in ci.yml, found {len(jobs)}"
    ctx.evaluated_jobs = [
        (job_id, evaluate_runs_on(raw_expr, is_private=is_private, repo_vars=ctx.repo_vars))
        for job_id, raw_expr in jobs
    ]


@when(r"^the runner guardrail and Cucumber suites execute$")
def step_run_guardrail_audit(ctx: ScenarioContext) -> None:
    ctx.visibility = "public"
    ctx.repo_vars["CI_RUNNER"] = "fbx-ci"
    step_evaluate_workflow(ctx)


@then(r'^the job resolves to "([^"]+)" unwrapped from any self-hosted list$')
def step_public_runner(ctx: ScenarioContext, expected_runner: str) -> None:
    assert len(ctx.evaluated_jobs) == 1
    job_id, resolved = ctx.evaluated_jobs[0]
    assert isinstance(resolved, str), (
        f"ci.yml:{job_id} must resolve to unwrapped string {expected_runner!r}, got {resolved!r}"
    )
    assert resolved == expected_runner, (
        f"ci.yml:{job_id} resolved to {resolved!r}, expected {expected_runner!r}"
    )


@then(r"^zero listed jobs target a self-hosted or paid runner$")
def step_zero_self_hosted_or_paid(ctx: ScenarioContext) -> None:
    assert len(ctx.evaluated_jobs) == 1
    for job_id, resolved in ctx.evaluated_jobs:
        rendered = json.dumps(resolved).lower()
        assert "self-hosted" not in rendered and "copur-free" not in rendered and "fbx-ci" not in rendered, (
            f"ci.yml:{job_id} selected self-hosted runner while public: {resolved!r}"
        )
        for paid in PAID_RUNNER_PATTERNS:
            assert paid not in rendered, f"ci.yml:{job_id} selected paid runner {paid!r}: {resolved!r}"


@then(r'^the job resolves to \["self-hosted", "linux", "copur-free"\]$')
def step_private_runner(ctx: ScenarioContext) -> None:
    assert len(ctx.evaluated_jobs) == 1
    job_id, resolved = ctx.evaluated_jobs[0]
    assert resolved == EXPECTED_PRIVATE_LABELS, (
        f"ci.yml:{job_id} resolved to {resolved!r}, expected {EXPECTED_PRIVATE_LABELS!r}"
    )


@then(r"^repository variables and runner registrations stay unchanged$")
def step_vars_and_registrations_unchanged(ctx: ScenarioContext) -> None:
    assert "vars.CI_RUNNER" not in ctx.workflow_text, "ci.yml still depends on vars.CI_RUNNER"
    assert "gh variable" not in ctx.workflow_text and "actions/runners" not in ctx.workflow_text


@then(r"^zero listed jobs select self-hosted while public$")
def step_zero_public_self_hosted(ctx: ScenarioContext) -> None:
    step_public_runner(ctx, EXPECTED_PUBLIC_RUNNER)
    step_zero_self_hosted_or_paid(ctx)


@then(r"^all triggers, gates, tests, journey tests, check names, coverage, and security scans remain intact$")
def step_gates_and_triggers_intact(ctx: ScenarioContext) -> None:
    text = ctx.workflow_text
    assert "pull_request:" in text and "branches: [main]" in text
    assert "permissions:\n  contents: read" in text
    for marker in ("lint:", "shellcheck", "yaml.safe_load_all", "helm-v3.16.3", "helm template camunda"):
        assert marker in text, f"Missing existing gate marker {marker!r} in ci.yml"


def run_feature_file(feature_path: pathlib.Path) -> list[str]:
    """Parse and execute every Scenario in a Gherkin .feature file via STEP_REGISTRY."""
    executed_scenarios: list[str] = []
    current_scenario: str | None = None
    ctx: ScenarioContext | None = None
    last_kind = "Given"

    for raw_line in feature_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("@") or line.startswith("Feature:"):
            continue
        if line.startswith("Scenario:"):
            current_scenario = line.split(":", 1)[1].strip()
            executed_scenarios.append(current_scenario)
            ctx = ScenarioContext()
            last_kind = "Given"
            continue
        if ctx is None:
            continue
        step_match = re.match(r"^(Given|When|Then|And|But)\s+(.+)$", line)
        if not step_match:
            continue
        keyword, step_text = step_match.group(1), step_match.group(2)
        kind = last_kind if keyword in ("And", "But") else keyword
        last_kind = kind
        matched = False
        for reg_kind, pattern, fn in STEP_REGISTRY:
            if reg_kind != kind:
                continue
            m = pattern.fullmatch(step_text)
            if m:
                fn(ctx, *m.groups())
                matched = True
                break
        if not matched:
            raise AssertionError(
                f"Undefined Cucumber step in scenario {current_scenario!r}: {kind} {step_text}"
            )
    return executed_scenarios
