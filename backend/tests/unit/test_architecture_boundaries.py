# SPDX-License-Identifier: AGPL-3.0-only
"""Automated Clean Architecture boundary tests via Python AST."""

from __future__ import annotations

import ast
from pathlib import Path

_SRC_ROOT = Path(__file__).resolve().parents[2] / "src"


def _imported_modules(py_file: Path) -> list[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
    return modules


def test_domain_layer_has_zero_outer_layer_or_framework_imports() -> None:
    forbidden = (
        "src.application",
        "src.infrastructure",
        "src.presentation",
        "fastapi",
        "httpx",
        "sqlite3",
        "pymupdf",
        "fitz",
        "openai",
    )
    violations: list[str] = []
    for py_file in sorted((_SRC_ROOT / "domain").rglob("*.py")):
        for mod in _imported_modules(py_file):
            if mod == forbidden or any(mod == f or mod.startswith(f"{f}.") for f in forbidden):
                violations.append(f"{py_file.relative_to(_SRC_ROOT)} imports {mod}")
    assert not violations, "Domain boundary violations:\n" + "\n".join(violations)


def test_application_layer_never_imports_infrastructure_presentation_or_httpx() -> None:
    forbidden = (
        "src.infrastructure",
        "src.presentation",
        "fastapi",
        "httpx",
        "sqlite3",
    )
    violations: list[str] = []
    for py_file in sorted((_SRC_ROOT / "application").rglob("*.py")):
        for mod in _imported_modules(py_file):
            if any(mod == f or mod.startswith(f"{f}.") for f in forbidden):
                violations.append(f"{py_file.relative_to(_SRC_ROOT)} imports {mod}")
    assert not violations, "Application boundary violations:\n" + "\n".join(violations)
