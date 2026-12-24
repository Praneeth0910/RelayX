"""Offline static linter for RelayX fault-proxy and experiment harness scripts."""

from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import py_compile
import re
import subprocess
import sys

BANNED_MODULES: frozenset[str] = frozenset(
    {
        "aiohttp",
        "bottle",
        "fastapi",
        "flask",
        "httpx",
        "mitmproxy",
        "requests",
        "sanic",
        "starlette",
        "tornado",
        "toxiproxy",
        "twisted",
        "urllib3",
        "werkzeug",
    }
)

_LIVE_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Google API Key", re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b")),
    ("GitHub Token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("Slack Token", re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}\b")),
    ("Live Bearer Token", re.compile(r"\bBearer\s+(?!\*\*\*REDACTED\*\*\*|\[REDACTED|replace_me|test|dummy|example|fake|<)[A-Za-z0-9._\-+/=]{24,}")),
    ("Live Key Literal", re.compile(r"\b(?:rlx|sk)_live_[A-Za-z0-9_\-]{12,}\b")),
)


def _find_experiments_root(explicit_root: str | None = None) -> Path:
    if explicit_root:
        return Path(explicit_root).resolve()
    return Path(__file__).resolve().parents[1]


def _collect_python_files(experiments_root: Path) -> list[Path]:
    files: list[Path] = []
    for sub in ("fault-proxy", "scripts"):
        base = experiments_root / sub
        if not base.is_dir():
            continue
        for py_file in sorted(base.rglob("*.py")):
            parts = set(py_file.parts)
            if {"__pycache__", ".pytest_cache", ".venv", "venv"} & parts:
                continue
            files.append(py_file)
    return files


def _collect_ps1_files(experiments_root: Path) -> list[Path]:
    scripts_dir = experiments_root / "scripts"
    if not scripts_dir.is_dir():
        return []
    return sorted(scripts_dir.glob("*.ps1"))


def _extract_all_exports(tree: ast.Module) -> set[str]:
    exports: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "__all__":
                    if isinstance(node.value, (ast.List, ast.Tuple, ast.Set)):
                        for elt in node.value.elts:
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                exports.add(elt.value)
    return exports


def _is_type_checking_if(node: ast.stmt) -> bool:
    if not isinstance(node, ast.If):
        return False
    test = node.test
    if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
        return True
    if isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING":
        return True
    return False


def _collect_used_names(tree: ast.Module) -> set[str]:
    used: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            used.add(node.id)
        elif isinstance(node, ast.Attribute):
            # Capture root identifiers already handled by ast.Name; keep attr too? No, only root matters.
            pass
    # Also scan quoted type annotations on functions/arguments/AnnAssign
    for node in ast.walk(tree):
        annotation_nodes: list[ast.expr] = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.returns is not None:
                annotation_nodes.append(node.returns)
            for arg in (
                list(node.args.posonlyargs)
                + list(node.args.args)
                + list(node.args.kwonlyargs)
            ):
                if arg.annotation is not None:
                    annotation_nodes.append(arg.annotation)
            if node.args.vararg and node.args.vararg.annotation:
                annotation_nodes.append(node.args.vararg.annotation)
            if node.args.kwarg and node.args.kwarg.annotation:
                annotation_nodes.append(node.args.kwarg.annotation)
        elif isinstance(node, ast.AnnAssign) and node.annotation is not None:
            annotation_nodes.append(node.annotation)

        for ann in annotation_nodes:
            if isinstance(ann, ast.Constant) and isinstance(ann.value, str):
                for tok in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", ann.value):
                    used.add(tok)
    return used


def lint_python_file(py_file: Path) -> list[str]:
    errors: list[str] = []
    try:
        py_compile.compile(str(py_file), doraise=True)
    except py_compile.PyCompileError as exc:
        errors.append(f"{py_file}: py_compile failed: {exc.msg}")
        return errors

    source = py_file.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source, filename=str(py_file))
    except SyntaxError as exc:
        errors.append(f"{py_file}:{exc.lineno}: syntax error: {exc.msg}")
        return errors

    exports = _extract_all_exports(tree)
    used_names = _collect_used_names(tree)
    is_init = py_file.name == "__init__.py"

    # Walk for banned imports, bare except, and secret literals
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in BANNED_MODULES:
                    errors.append(
                        f"{py_file}:{node.lineno}: banned third-party HTTP/proxy import {alias.name!r}"
                    )
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                top = node.module.split(".")[0]
                if top in BANNED_MODULES:
                    errors.append(
                        f"{py_file}:{node.lineno}: banned third-party HTTP/proxy import from {node.module!r}"
                    )
        elif isinstance(node, ast.ExceptHandler):
            if node.type is None:
                errors.append(f"{py_file}:{node.lineno}: bare 'except:' is disallowed")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            for label, pattern in _LIVE_SECRET_PATTERNS:
                if pattern.search(node.value):
                    errors.append(
                        f"{py_file}:{node.lineno}: potential hardcoded {label} literal detected"
                    )

    # Check top-level unused imports (skipping TYPE_CHECKING guards and __init__.py __all__ exports)
    for stmt in tree.body:
        if _is_type_checking_if(stmt):
            continue
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                bound = alias.asname or alias.name.split(".")[0]
                if bound == "_" or (is_init and (not exports or bound in exports)):
                    continue
                if bound not in used_names:
                    errors.append(
                        f"{py_file}:{stmt.lineno}: unused import {bound!r}"
                    )
        elif isinstance(stmt, ast.ImportFrom):
            if stmt.module == "__future__":
                continue
            for alias in stmt.names:
                if alias.name == "*":
                    continue
                bound = alias.asname or alias.name
                if bound == "_" or (is_init and (not exports or bound in exports)):
                    continue
                if bound not in used_names:
                    errors.append(
                        f"{py_file}:{stmt.lineno}: unused import {bound!r} from {stmt.module!r}"
                    )

    return errors


def lint_ps1_files(ps1_files: list[Path]) -> list[str]:
    if not ps1_files:
        return []

    paths_json = json.dumps([str(p) for p in ps1_files])
    ps_script = (
        "$paths = ConvertFrom-Json -InputObject @'\n"
        + paths_json
        + "\n'@; "
        "$allErrors = @(); "
        "foreach ($p in $paths) { "
        "  $tokens = $null; $errs = $null; "
        "  [void][System.Management.Automation.Language.Parser]::ParseFile($p, [ref]$tokens, [ref]$errs); "
        "  foreach ($e in $errs) { "
        "    $allErrors += ('{0}:{1}:{2}: {3}' -f $p, $e.Extent.StartLineNumber, $e.Extent.StartColumnNumber, $e.Message) "
        "  } "
        "} "
        "if ($allErrors.Count -gt 0) { $allErrors | ForEach-Object { Write-Output $_ }; exit 1 }"
    )
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0:
        return []
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if not lines and proc.stderr.strip():
        lines = [proc.stderr.strip()]
    return lines or ["PowerShell parser reported syntax errors."]


def run_lint(experiments_root: Path) -> tuple[int, list[str], dict[str, int]]:
    py_files = _collect_python_files(experiments_root)
    ps1_files = _collect_ps1_files(experiments_root)

    errors: list[str] = []
    for py_file in py_files:
        errors.extend(lint_python_file(py_file))
    errors.extend(lint_ps1_files(ps1_files))

    stats = {
        "python_files_checked": len(py_files),
        "ps1_files_checked": len(ps1_files),
        "error_count": len(errors),
    }
    return (0 if not errors else 1), errors, stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Static linter for RelayX fault-proxy and experiment harness."
    )
    parser.add_argument(
        "--experiments-root",
        default=None,
        help="Path to experiments directory (defaults to parent of scripts/).",
    )
    args = parser.parse_args(argv)
    exp_root = _find_experiments_root(args.experiments_root)
    exit_code, errors, stats = run_lint(exp_root)
    for err in errors:
        print(f"LINT ERROR: {err}", file=sys.stderr)
    print(
        f"lint_harness: checked {stats['python_files_checked']} Python file(s) and "
        f"{stats['ps1_files_checked']} PowerShell file(s); errors={stats['error_count']}."
    )
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
