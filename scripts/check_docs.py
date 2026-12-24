"""Validate local Markdown links and AST source-line anchors in MATH_AND_PHYSICS_TUTORIAL.md."""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def _check_markdown_links() -> list[str]:
    errors: list[str] = []
    md_files = sorted(
        p for p in ROOT.rglob("*.md")
        if not any(part in {".git", ".venv", "build", "dist", ".pytest_cache"} for part in p.parts)
        and "outputs/audit-full-temp" not in p.as_posix()
    )
    for md in md_files:
        text = md.read_text(encoding="utf-8")
        for match in LINK_RE.finditer(text):
            target = match.group(1).strip()
            if not target or target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            path_part, _, anchor = target.partition("#")
            resolved = (md.parent / path_part).resolve()
            if not resolved.exists():
                errors.append(f"BROKEN LINK in {md.relative_to(ROOT)}: {target}")
                continue
            if anchor.startswith("L") and anchor[1:].isdigit() and resolved.suffix == ".py":
                line_no = int(anchor[1:])
                lines = resolved.read_text(encoding="utf-8").splitlines()
                if not (1 <= line_no <= len(lines)):
                    errors.append(f"OUT-OF-RANGE LINE in {md.relative_to(ROOT)}: {target} (file has {len(lines)} lines)")
    return errors


def _check_tutorial_ast_index() -> list[str]:
    errors: list[str] = []
    tutorial = ROOT / "MATH_AND_PHYSICS_TUTORIAL.md"
    if not tutorial.is_file():
        return ["Missing MATH_AND_PHYSICS_TUTORIAL.md"]
    text = tutorial.read_text(encoding="utf-8")
    if "## Exact source-line index" not in text:
        return ["Missing '## Exact source-line index' section in MATH_AND_PHYSICS_TUTORIAL.md"]
    section = text.split("## Exact source-line index", 1)[1]
    row_re = re.compile(r"\|\s*`([^`]+)`\s*\|\s*`([^`]+)`\s*\|\s*\[L(\d+)\]\(([^#]+)#L(\d+)\)\s*\|")
    rows = row_re.findall(section)
    if not rows:
        return ["No AST index rows found in MATH_AND_PHYSICS_TUTORIAL.md"]
    ast_cache: dict[str, dict[str, int]] = {}
    for mod, symbol, l_txt, link_mod, l_anchor in rows:
        if mod != link_mod or l_txt != l_anchor:
            errors.append(f"MISMATCHED ROW in tutorial index: {mod} {symbol} L{l_txt} vs {link_mod}#L{l_anchor}")
            continue
        if mod not in ast_cache:
            tree = ast.parse((ROOT / mod).read_text(encoding="utf-8"))
            mapping: dict[str, int] = {}
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    mapping[node.name] = node.lineno
                elif isinstance(node, ast.ClassDef):
                    for item in node.body:
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            mapping[f"{node.name}.{item.name}"] = item.lineno
            ast_cache[mod] = mapping
        actual = ast_cache[mod].get(symbol)
        if actual is None:
            errors.append(f"MISSING SYMBOL in tutorial index: {mod}::{symbol}")
        elif actual != int(l_txt):
            errors.append(f"STALE LINE in tutorial index: {mod}::{symbol} points to L{l_txt}, actual L{actual}")
    return errors


def main() -> int:
    errors = _check_markdown_links() + _check_tutorial_ast_index()
    if errors:
        print(f"Documentation check found {len(errors)} issue(s):")
        for err in errors:
            print(f"  - {err}")
        return 1
    print("Documentation check passed: all local links and tutorial AST anchors are valid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
