#!/usr/bin/env python3
"""
Language-Specific AST Symbol Indexer: Python
Powered by Python's native standard library 'ast' module.
Conforms to the uniform Defect Verification & Resolution AST JSON schema.
"""

import ast
import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Set


class BodyAnalyzer(ast.NodeVisitor):
    def __init__(self) -> None:
        self.complexity = 1
        self.callees: Set[str] = set()

    def visit_If(self, node: ast.If) -> None:
        self.complexity += 1
        self.generic_visit(node)

    def visit_While(self, node: ast.While) -> None:
        self.complexity += 1
        self.generic_visit(node)

    def visit_For(self, node: ast.For) -> None:
        self.complexity += 1
        self.generic_visit(node)

    def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
        self.complexity += 1
        self.generic_visit(node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        self.complexity += 1
        self.generic_visit(node)

    def visit_IfExp(self, node: ast.IfExp) -> None:
        self.complexity += 1
        self.generic_visit(node)

    def visit_BoolOp(self, node: ast.BoolOp) -> None:
        if len(node.values) > 1:
            self.complexity += len(node.values) - 1
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        name = ""
        if isinstance(node.func, ast.Name):
            name = node.func.id
        elif isinstance(node.func, ast.Attribute):
            name = node.func.attr

        if name and not is_python_builtin(name):
            self.callees.add(name)
        self.generic_visit(node)


def is_python_builtin(name: str) -> bool:
    builtins = {
        "print", "len", "range", "str", "int", "float", "bool", "dict", "list", "set",
        "tuple", "isinstance", "issubclass", "hasattr", "getattr", "setattr", "enumerate",
        "zip", "map", "filter", "all", "any", "min", "max", "sum", "sorted", "reversed",
        "open", "super", "format", "repr", "id", "hash", "iter", "next"
    }
    return name in builtins


class SymbolCollector(ast.NodeVisitor):
    def __init__(self, norm_path: str) -> None:
        self.norm_path = norm_path
        self.symbols: List[Dict[str, Any]] = []
        self._scope_stack: List[str] = []

    def _current_scope(self) -> str:
        return ".".join(self._scope_stack)

    def _visit_statements(self, stmts: List[ast.stmt]) -> None:
        for stmt in stmts:
            self.visit(stmt)

    def visit_Module(self, node: ast.Module) -> None:
        self._visit_statements(node.body)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        scope = self._current_scope()
        qualified_name = f"{scope}.{node.name}" if scope else node.name
        c_doc = ast.get_docstring(node)
        base_names = [ast.unparse(b) for b in node.bases] if hasattr(ast, "unparse") else []
        sig = f"class {node.name}" + (f"({', '.join(base_names)})" if base_names else "")
        self.symbols.append({
            "file": self.norm_path,
            "symbol_name": qualified_name,
            "symbol_type": "class",
            "line_range": [node.lineno, getattr(node, "end_lineno", node.lineno)],
            "signature": sig,
            "docstring": c_doc,
            "callees": [],
            "cyclomatic_complexity": 1
        })

        self._scope_stack.append(node.name)
        try:
            self._visit_statements(node.body)
        finally:
            self._scope_stack.pop()

    def _visit_function(self, node: Any, is_async: bool) -> None:
        scope = self._current_scope()
        f_doc = ast.get_docstring(node)
        prefix = "async def" if is_async else "def"
        if scope:
            qualified_name = f"{scope}.{node.name}"
            args = [a.arg for a in node.args.args if a.arg not in ("self", "cls")]
            sig = f"{prefix} {qualified_name}({', '.join(args)})"
            symbol_type = "method"
        else:
            qualified_name = node.name
            args = [a.arg for a in node.args.args]
            sig = f"{prefix} {node.name}({', '.join(args)})"
            symbol_type = "function"

        analyzer = BodyAnalyzer()
        for b in node.body:
            analyzer.visit(b)

        self.symbols.append({
            "file": self.norm_path,
            "symbol_name": qualified_name,
            "symbol_type": symbol_type,
            "line_range": [node.lineno, getattr(node, "end_lineno", node.lineno)],
            "signature": sig,
            "docstring": f_doc,
            "callees": sorted(list(analyzer.callees)),
            "cyclomatic_complexity": analyzer.complexity
        })
        # Do not recurse into function/method bodies to avoid leaking local closures.

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node, is_async=False)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node, is_async=True)

    def visit_If(self, node: ast.If) -> None:
        self._visit_statements(node.body)
        self._visit_statements(node.orelse)

    def visit_Try(self, node: ast.Try) -> None:
        self._visit_statements(node.body)
        for handler in node.handlers:
            self._visit_statements(handler.body)
        self._visit_statements(node.orelse)
        self._visit_statements(node.finalbody)

    def visit_TryStar(self, node: Any) -> None:
        self._visit_statements(node.body)
        for handler in node.handlers:
            self._visit_statements(handler.body)
        self._visit_statements(node.orelse)
        self._visit_statements(node.finalbody)

    def visit_With(self, node: ast.With) -> None:
        self._visit_statements(node.body)

    def visit_AsyncWith(self, node: ast.AsyncWith) -> None:
        self._visit_statements(node.body)

    def visit_Match(self, node: Any) -> None:
        for case in node.cases:
            self._visit_statements(case.body)

    def generic_visit(self, node: ast.AST) -> None:
        # Only traverse explicit container/conditional blocks above.
        return


def index_python_file(file_path: str) -> List[Dict[str, Any]]:
    norm_path = file_path.replace("\\", "/")
    with open(file_path, "r", encoding="utf-8-sig", errors="replace") as f:
        content = f.read()

    tree = ast.parse(content, filename=file_path)
    collector = SymbolCollector(norm_path)
    collector.visit(tree)
    return collector.symbols


def collect_python_files(dir_path: str) -> List[str]:
    files = []
    for root, dirs, fnames in os.walk(dir_path):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("__pycache__", "venv", ".venv", "build", "dist", "node_modules", "bin", "obj", "target", "vendor")]
        for f in fnames:
            if f.endswith(".py"):
                files.append(os.path.join(root, f))
    return sorted(files)


def main() -> None:
    parser = argparse.ArgumentParser(description="Language-specific AST indexer for Python")
    parser.add_argument("path", nargs="?", help="Target file or directory")
    parser.add_argument("--file", help="Single Python file")
    parser.add_argument("--dir", help="Directory of Python files")
    args = parser.parse_args()

    target_files = []
    if args.file and os.path.isfile(args.file):
        target_files.append(args.file)
    elif args.dir and os.path.isdir(args.dir):
        target_files.extend(collect_python_files(args.dir))
    elif args.path:
        if os.path.isfile(args.path):
            target_files.append(args.path)
        elif os.path.isdir(args.path):
            target_files.extend(collect_python_files(args.path))

    all_symbols = []
    for f in target_files:
        try:
            syms = index_python_file(f)
            all_symbols.extend(syms)
        except Exception as e:
            sys.stderr.write(f"Warning: failed to index {f}: {e}\n")

    print(json.dumps(all_symbols, indent=2))


if __name__ == "__main__":
    main()
