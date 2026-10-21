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


def index_python_file(file_path: str) -> List[Dict[str, Any]]:
    norm_path = file_path.replace("\\", "/")
    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
        content = f.read()

    tree = ast.parse(content, filename=file_path)
    symbols: List[Dict[str, Any]] = []

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            c_doc = ast.get_docstring(node)
            base_names = [ast.unparse(b) for b in node.bases] if hasattr(ast, "unparse") else []
            sig = f"class {node.name}" + (f"({', '.join(base_names)})" if base_names else "")
            symbols.append({
                "file": norm_path,
                "symbol_name": node.name,
                "symbol_type": "class",
                "line_range": [node.lineno, getattr(node, "end_lineno", node.lineno)],
                "signature": sig,
                "docstring": c_doc,
                "callees": [],
                "cyclomatic_complexity": 1
            })

            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    m_doc = ast.get_docstring(item)
                    prefix = "async def" if isinstance(item, ast.AsyncFunctionDef) else "def"
                    args = [a.arg for a in item.args.args if a.arg != "self" and a.arg != "cls"]
                    m_sig = f"{prefix} {node.name}.{item.name}({', '.join(args)})"

                    analyzer = BodyAnalyzer()
                    for b in item.body:
                        analyzer.visit(b)

                    symbols.append({
                        "file": norm_path,
                        "symbol_name": f"{node.name}.{item.name}",
                        "symbol_type": "method",
                        "line_range": [item.lineno, getattr(item, "end_lineno", item.lineno)],
                        "signature": m_sig,
                        "docstring": m_doc,
                        "callees": sorted(list(analyzer.callees)),
                        "cyclomatic_complexity": analyzer.complexity
                    })

        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            f_doc = ast.get_docstring(node)
            prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
            args = [a.arg for a in node.args.args]
            f_sig = f"{prefix} {node.name}({', '.join(args)})"

            analyzer = BodyAnalyzer()
            for b in node.body:
                analyzer.visit(b)

            symbols.append({
                "file": norm_path,
                "symbol_name": node.name,
                "symbol_type": "function",
                "line_range": [node.lineno, getattr(node, "end_lineno", node.lineno)],
                "signature": f_sig,
                "docstring": f_doc,
                "callees": sorted(list(analyzer.callees)),
                "cyclomatic_complexity": analyzer.complexity
            })

    return symbols


def collect_python_files(dir_path: str) -> List[str]:
    files = []
    for root, dirs, fnames in os.walk(dir_path):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("__pycache__", "venv", ".venv", "build", "dist", "node_modules", "bin", "obj", "target", "vendor", "packages")]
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
