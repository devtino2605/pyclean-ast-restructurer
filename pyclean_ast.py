#!/usr/bin/env python3
"""
pyclean_ast: Deterministic Python AST unused-import and dead-local-assignment cleaner.
Zero third-party dependencies (stdlib ast + difflib).
"""
from __future__ import annotations
import argparse
import ast
import difflib
import json
import pathlib
import sys
from dataclasses import dataclass, asdict


@dataclass
class CleanReport:
    path: str
    removed_imports: list[str]
    removed_dead_assigns: list[str]
    original_lines: int
    cleaned_lines: int
    changed: bool


class _UsageVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.loaded_names: set[str] = set()
        self.all_exports: set[str] = set()

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, (ast.Load, ast.Del)):
            self.loaded_names.add(node.id)
        self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == "__all__":
                if isinstance(node.value, (ast.List, ast.Tuple, ast.Set)):
                    for elt in node.value.elts:
                        if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                            self.all_exports.add(elt.value)
        self.generic_visit(node)


def _is_pure_literal(node: ast.AST | None) -> bool:
    if node is None:
        return True
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return all(_is_pure_literal(e) for e in node.elts)
    if isinstance(node, ast.Dict):
        return all(_is_pure_literal(k) and _is_pure_literal(v) for k, v in zip(node.keys, node.values))
    return False


def analyze_and_clean_source(source: str, filename: str = "<memory>") -> tuple[str, CleanReport]:
    tree = ast.parse(source, filename=filename)
    visitor = _UsageVisitor()
    visitor.visit(tree)
    used = visitor.loaded_names | visitor.all_exports

    lines = source.splitlines(keepends=True)
    drop_ranges: list[tuple[int, int]] = []
    removed_imports: list[str] = []
    removed_dead_assigns: list[str] = []

    for node in tree.body:
        if isinstance(node, ast.Import) and len(node.names) == 1:
            alias = node.names[0]
            bound = alias.asname or alias.name.split(".")[0]
            if bound not in used and not bound.startswith("_"):
                removed_imports.append(bound)
                drop_ranges.append((node.lineno, node.end_lineno or node.lineno))
        elif isinstance(node, ast.ImportFrom) and node.module != "__future__":
            if len(node.names) == 1 and node.names[0].name != "*":
                alias = node.names[0]
                bound = alias.asname or alias.name
                if bound not in used and not bound.startswith("_"):
                    removed_imports.append(bound)
                    drop_ranges.append((node.lineno, node.end_lineno or node.lineno))

    for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        fn_loads: set[str] = set()
        for sub in ast.walk(fn):
            if isinstance(sub, ast.Name) and isinstance(sub.ctx, (ast.Load, ast.Del)):
                fn_loads.add(sub.id)
        for stmt in fn.body:
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                var_name = stmt.targets[0].id
                if var_name not in fn_loads and not var_name.startswith("_") and _is_pure_literal(stmt.value):
                    removed_dead_assigns.append(f"{fn.name}:{var_name}")
                    drop_ranges.append((stmt.lineno, stmt.end_lineno or stmt.lineno))

    drop_lines: set[int] = set()
    for start, end in drop_ranges:
        for ln in range(start, end + 1):
            drop_lines.add(ln)

    kept = [line for idx, line in enumerate(lines, 1) if idx not in drop_lines]
    cleaned = "".join(kept)
    ast.parse(cleaned, filename=filename)

    report = CleanReport(
        path=filename,
        removed_imports=removed_imports,
        removed_dead_assigns=removed_dead_assigns,
        original_lines=len(lines),
        cleaned_lines=len(kept),
        changed=(cleaned != source),
    )
    return cleaned, report


def unified_diff(original: str, cleaned: str, filename: str) -> str:
    return "".join(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            cleaned.splitlines(keepends=True),
            fromfile=f"a/{filename}",
            tofile=f"b/{filename}",
        )
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic Python AST unused-import & dead-code cleaner")
    parser.add_argument("paths", nargs="+", help="Python files or directories to clean")
    parser.add_argument("--write", action="store_true", help="Write cleaned files in-place")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    args = parser.parse_args(argv)

    reports = []
    for raw_p in args.paths:
        p = pathlib.Path(raw_p)
        targets = sorted(p.rglob("*.py")) if p.is_dir() else [p]
        for tf in targets:
            src = tf.read_text(encoding="utf-8")
            cleaned, rep = analyze_and_clean_source(src, str(tf))
            reports.append(asdict(rep))
            if args.write and rep.changed:
                tf.write_text(cleaned, encoding="utf-8")
            elif not args.json and rep.changed:
                sys.stdout.write(unified_diff(src, cleaned, str(tf)))

    if args.json:
        sys.stdout.write(json.dumps(reports, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
