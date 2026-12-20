import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "skills", "verify-and-fix", "scripts")
BIN_ROOT = os.path.join(REPO_ROOT, "skills", "verify-and-fix", "bin")
COMMON_BIN_DIR = os.path.join(BIN_ROOT, "common")
FIXTURES_DIR = os.path.join(REPO_ROOT, "tests", "fixtures")
DECISION_ENGINE_PATH = os.path.join(SCRIPTS_DIR, "decision_engine.py")


def _load_decision_engine():
    spec = importlib.util.spec_from_file_location("decision_engine", DECISION_ENGINE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


de = _load_decision_engine()
PLATFORM_DIR = de.resolve_platform_dir()
PLATFORM_BIN_DIR = os.path.join(BIN_ROOT, PLATFORM_DIR)
EXE_EXT = ".exe" if sys.platform.startswith("win") else ""


def _has_jdk_compiler() -> bool:
    java_exe = de.find_jdk_java_executable()
    if not java_exe or not os.path.isfile(java_exe):
        return False
    javac_name = "javac.exe" if sys.platform.startswith("win") else "javac"
    sibling_javac = os.path.join(os.path.dirname(os.path.realpath(java_exe)), javac_name)
    return os.path.isfile(sibling_javac) or bool(shutil.which("javac"))


def _has_java_runtime() -> bool:
    java_exe = de.find_jdk_java_executable()
    return bool(java_exe and (os.path.isfile(java_exe) or shutil.which(java_exe)))


def _has_dotnet10_runtime() -> bool:
    dotnet = shutil.which("dotnet")
    if not dotnet:
        return False
    try:
        proc = subprocess.run(
            [dotnet, "--list-runtimes"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        return proc.returncode == 0 and "Microsoft.NETCore.App 10." in proc.stdout
    except Exception:
        return False


def _run_indexer(cmd, cwd):
    proc = subprocess.run(
        cmd,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        timeout=60,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"Indexer command failed (rc={proc.returncode}): {cmd}\nstderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
        )
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(
            f"Indexer emitted invalid JSON: {exc}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        ) from exc
    if not isinstance(data, list):
        raise AssertionError(f"Expected JSON list from indexer, got {type(data).__name__}")
    return data


def _by_name(symbols):
    result = {}
    for sym in symbols:
        result.setdefault(sym["symbol_name"], []).append(sym)
    return result


class TestIndexersGolden(unittest.TestCase):
    def test_go_indexer_golden(self):
        go_bin = de.find_indexer_path(PLATFORM_BIN_DIR, f"ast-indexer-go{EXE_EXT}")
        if not go_bin:
            self.skipTest(f"Go indexer binary missing for {PLATFORM_DIR}")

        go_dir = os.path.join(FIXTURES_DIR, "go")
        symbols = _run_indexer([go_bin, "--dir", "."], cwd=go_dir)
        by_name = _by_name(symbols)

        self.assertIn("Box", by_name)
        self.assertEqual(by_name["Box"][0]["symbol_type"], "struct")
        self.assertEqual(by_name["Box"][0]["signature"], "type Box[T any] struct")

        self.assertIn("*Box[T].Get", by_name)
        get_sym = by_name["*Box[T].Get"][0]
        self.assertEqual(get_sym["symbol_type"], "method")
        self.assertEqual(get_sym["signature"], "func (*Box[T]) Get() []T")

        self.assertIn("Filter", by_name)
        self.assertEqual(
            by_name["Filter"][0]["signature"],
            "func Filter(items []string, keep bool) []int",
        )
        self.assertGreaterEqual(by_name["Filter"][0]["cyclomatic_complexity"], 4)

        for sym in symbols:
            self.assertNotIn("*ast.", sym["symbol_name"])
            self.assertNotIn("*ast.", sym["signature"])

        self.assertIn("PkgHelper", by_name)
        self.assertIn("packages/", by_name["PkgHelper"][0]["file"].replace("\\", "/"))

    def test_rust_indexer_golden(self):
        rust_bin = de.find_indexer_path(PLATFORM_BIN_DIR, f"ast-indexer-rust{EXE_EXT}")
        if not rust_bin:
            self.skipTest(f"Rust indexer binary missing for {PLATFORM_DIR}")

        rust_dir = os.path.join(FIXTURES_DIR, "rust")
        symbols = _run_indexer([rust_bin, "--dir", "."], cwd=rust_dir)
        by_name = _by_name(symbols)

        self.assertIn("inner", by_name)
        self.assertEqual(by_name["inner"][0]["symbol_type"], "module")
        self.assertIn("inner::inside_mod", by_name)
        self.assertEqual(by_name["inner::inside_mod"][0]["symbol_type"], "function")

        self.assertIn("Processor", by_name)
        self.assertEqual(by_name["Processor"][0]["symbol_type"], "trait")
        self.assertIn("Processor::required_op", by_name)
        self.assertEqual(by_name["Processor::required_op"][0]["symbol_type"], "method")
        self.assertIn("Processor::default_op", by_name)
        self.assertGreaterEqual(by_name["Processor::default_op"][0]["cyclomatic_complexity"], 2)

        self.assertIn("loop_fn", by_name)
        self.assertGreaterEqual(by_name["loop_fn"][0]["cyclomatic_complexity"], 2)

        self.assertIn("pkg_rust", by_name)
        self.assertIn("packages/", by_name["pkg_rust"][0]["file"].replace("\\", "/"))

    def test_cpp_indexer_golden(self):
        cpp_bin = de.find_indexer_path(PLATFORM_BIN_DIR, f"ast-indexer-cpp{EXE_EXT}")
        if not cpp_bin:
            self.skipTest(f"C/C++ indexer binary missing for {PLATFORM_DIR}")

        cpp_dir = os.path.join(FIXTURES_DIR, "cpp")
        symbols = _run_indexer([cpp_bin, "--dir", "."], cwd=cpp_dir)
        by_name = _by_name(symbols)

        self.assertIn("with_brace_default", by_name)
        self.assertIn("Opts{42}", by_name["with_brace_default"][0]["signature"])

        self.assertIn("MyStruct", by_name)
        self.assertEqual(by_name["MyStruct"][0]["symbol_type"], "struct")
        self.assertIn("MyEnum", by_name)
        self.assertEqual(by_name["MyEnum"][0]["symbol_type"], "enum")

        self.assertIn("header_proto", by_name)
        self.assertEqual(by_name["header_proto"][0]["symbol_type"], "function")
        self.assertIn("IService::pure_op", by_name)
        self.assertEqual(by_name["IService::pure_op"][0]["symbol_type"], "method")

        self.assertIn("pkg_cpp", by_name)
        self.assertIn("packages/", by_name["pkg_cpp"][0]["file"].replace("\\", "/"))

    def test_java_indexer_golden(self):
        java_jar = de.find_indexer_path(COMMON_BIN_DIR, "ast-indexer-java.jar", fallback_dirs=[PLATFORM_BIN_DIR])
        if not java_jar:
            self.skipTest("ast-indexer-java.jar missing")
        if not _has_jdk_compiler():
            self.skipTest("Java JDK (javac / ToolProvider.getSystemJavaCompiler) not available")

        java_dir = os.path.join(FIXTURES_DIR, "java")
        with open(os.path.join(java_dir, "Sample.java"), "rb") as f:
            self.assertTrue(f.read(3) == b"\xef\xbb\xbf", "Sample.java fixture must start with UTF-8 BOM")

        java_exe = de.find_jdk_java_executable()
        symbols = _run_indexer(
            [java_exe, "-Dfile.encoding=UTF-8", "-Dstdout.encoding=UTF-8", "-jar", java_jar, "--dir", "."],
            cwd=java_dir,
        )
        by_name = _by_name(symbols)

        self.assertIn("A", by_name)
        a_doc = by_name["A"][0]["docstring"] or ""
        self.assertIn("Café — λ 🔍 测试", a_doc)
        self.assertIn("\x1b", a_doc)

        self.assertIn("A.B", by_name)
        self.assertEqual(by_name["A.B"][0]["symbol_type"], "class")
        self.assertIn("A.B.inner", by_name)
        self.assertEqual(by_name["A.B.inner"][0]["symbol_type"], "method")
        self.assertIn("A.m", by_name)

        self.assertNotIn("A.run", by_name)
        self.assertNotIn("run", by_name)

        self.assertIn("PkgJava", by_name)
        self.assertIn("PkgJava.run", by_name)
        self.assertIn("packages/", by_name["PkgJava"][0]["file"].replace("\\", "/"))

    def test_kotlin_indexer_golden(self):
        kt_jar = de.find_indexer_path(COMMON_BIN_DIR, "ast-indexer-kotlin.jar", fallback_dirs=[PLATFORM_BIN_DIR])
        if not kt_jar:
            self.skipTest("ast-indexer-kotlin.jar missing")
        if not _has_java_runtime():
            self.skipTest("Java runtime not available")

        kt_dir = os.path.join(FIXTURES_DIR, "kotlin")
        with open(os.path.join(kt_dir, "Sample.kt"), "rb") as f:
            raw_kt = f.read()
        self.assertTrue(raw_kt.startswith(b"\xef\xbb\xbf"), "Sample.kt fixture must start with UTF-8 BOM")
        self.assertIn(b"\r\n", raw_kt, "Sample.kt fixture must contain CRLF line endings")

        java_exe = de.find_jdk_java_executable()
        symbols = _run_indexer(
            [java_exe, "-Dfile.encoding=UTF-8", "-Dstdout.encoding=UTF-8", "-jar", kt_jar, "--dir", "."],
            cwd=kt_dir,
        )
        by_name = _by_name(symbols)

        self.assertIn("annotated", by_name)
        self.assertEqual(by_name["annotated"][0]["signature"], "@JvmStatic\nfun annotated(): Int")

        self.assertIn("oneLiner", by_name)
        self.assertIn("second", by_name)
        self.assertEqual(by_name["oneLiner"][0]["callees"], ["helper"])

        self.assertIn("Foo", by_name)
        foo_doc = by_name["Foo"][0]["docstring"] or ""
        self.assertIn("Café — λ 🔍 测试", foo_doc)
        self.assertIn("\x1b", foo_doc)

        self.assertIn("Foo.Companion", by_name)
        self.assertEqual(by_name["Foo.Companion"][0]["symbol_type"], "object")
        self.assertIn("Foo.Companion.create", by_name)
        self.assertEqual(by_name["Foo.Companion.create"][0]["symbol_type"], "method")
        self.assertIn("Foo.member", by_name)
        self.assertEqual(by_name["Foo.member"][0]["symbol_type"], "method")

        self.assertIn("higherOrder", by_name)
        self.assertEqual(
            by_name["higherOrder"][0]["signature"],
            "fun higherOrder(cb: (Int) -> Unit, items: List<String> = emptyList()): Int",
        )

        for excluded in ("FakeClass", "insideBlockComment", "insideString"):
            self.assertNotIn(excluded, by_name)

        for sym in symbols:
            short_name = sym["symbol_name"].split(".")[-1]
            self.assertNotIn(short_name, sym["callees"], f"Self-callee pollution on {sym['symbol_name']}")

        self.assertIn("pkgKt", by_name)
        self.assertIn("packages/", by_name["pkgKt"][0]["file"].replace("\\", "/"))

    def test_csharp_indexer_golden(self):
        cs_bin = de.find_indexer_path(PLATFORM_BIN_DIR, f"ast-indexer-csharp{EXE_EXT}")
        if not cs_bin:
            self.skipTest(f"C# indexer binary missing for {PLATFORM_DIR}")
        if not _has_dotnet10_runtime():
            self.skipTest(".NET 10 runtime not available")

        cs_dir = os.path.join(FIXTURES_DIR, "csharp")
        self.assertFalse(os.path.exists(os.path.join(cs_dir, "packages.config")))
        symbols = _run_indexer([cs_bin, "--dir", "."], cwd=cs_dir)
        by_name = _by_name(symbols)

        self.assertIn("Svc", by_name)
        self.assertEqual(by_name["Svc"][0]["docstring"], "Single line summary")

        self.assertIn("Svc.Count", by_name)
        self.assertEqual(by_name["Svc.Count"][0]["symbol_type"], "property")
        self.assertEqual(by_name["Svc.Count"][0]["docstring"], "Computes a * b")

        self.assertIn("Svc.Svc", by_name)
        self.assertEqual(by_name["Svc.Svc"][0]["symbol_type"], "constructor")

        self.assertIn("Svc.Evaluate", by_name)
        self.assertGreaterEqual(by_name["Svc.Evaluate"][0]["cyclomatic_complexity"], 7)

        self.assertIn("PkgCsService", by_name)
        self.assertIn("PkgCsService.Run", by_name)
        self.assertIn("packages/", by_name["PkgCsService"][0]["file"].replace("\\", "/"))

    def test_ts_indexer_golden(self):
        ts_cjs = de.find_indexer_path(COMMON_BIN_DIR, "ast-indexer-ts.cjs", fallback_dirs=[PLATFORM_BIN_DIR])
        if not ts_cjs:
            self.skipTest("ast-indexer-ts.cjs missing")
        if not shutil.which("node"):
            self.skipTest("Node.js runtime not available")

        ts_dir = os.path.join(FIXTURES_DIR, "ts")
        symbols = _run_indexer(["node", ts_cjs, "--dir", "."], cwd=ts_dir)
        by_name = _by_name(symbols)

        self.assertIn("greet", by_name)
        self.assertIn(
            "{ name, role }: { name: string; role: string }",
            by_name["greet"][0]["signature"],
        )

        self.assertIn("arrowOuter", by_name)
        self.assertNotIn("insideArrowOuter", by_name)

        self.assertIn("Svc.handler", by_name)
        self.assertEqual(by_name["Svc.handler"][0]["symbol_type"], "method")
        self.assertIn("Svc.value", by_name)
        accessor_types = {s["symbol_type"] for s in by_name["Svc.value"]}
        self.assertEqual(accessor_types, {"getter", "setter"})

        self.assertIn("pkgTs", by_name)
        self.assertIn("packages/", by_name["pkgTs"][0]["file"].replace("\\", "/"))

    def test_python_indexer_golden(self):
        py_idx = de.find_indexer_path(COMMON_BIN_DIR, "ast-indexer-python.py", fallback_dirs=[PLATFORM_BIN_DIR])
        if not py_idx:
            self.skipTest("ast-indexer-python.py missing")

        py_dir = os.path.join(FIXTURES_DIR, "python")
        with open(os.path.join(py_dir, "sample.py"), "rb") as f:
            self.assertTrue(f.read(3) == b"\xef\xbb\xbf", "sample.py fixture must start with UTF-8 BOM")

        symbols = _run_indexer([sys.executable, py_idx, "--dir", "."], cwd=py_dir)
        by_name = _by_name(symbols)

        self.assertIn("Outer", by_name)
        self.assertEqual(by_name["Outer"][0]["symbol_type"], "class")
        self.assertIn("Outer.Inner", by_name)
        self.assertEqual(by_name["Outer.Inner"][0]["symbol_type"], "class")
        self.assertIn("Outer.Inner.method", by_name)
        self.assertEqual(by_name["Outer.Inner.method"][0]["symbol_type"], "method")
        self.assertIn("cond_fn", by_name)
        self.assertEqual(by_name["cond_fn"][0]["symbol_type"], "function")

        self.assertIn("pkg_py", by_name)
        self.assertIn("packages/", by_name["pkg_py"][0]["file"].replace("\\", "/"))

    def test_decision_engine_ast_index_monorepo_packages(self):
        if not shutil.which("node"):
            self.skipTest("Node.js runtime not available for TypeScript monorepo indexing")

        monorepo_dir = os.path.join(FIXTURES_DIR, "monorepo")
        with tempfile.TemporaryDirectory() as tmp_dir:
            proc = subprocess.run(
                [
                    sys.executable,
                    DECISION_ENGINE_PATH,
                    "ast-index",
                    "--path",
                    monorepo_dir,
                    "--force",
                    "--format",
                    "json",
                ],
                cwd=tmp_dir,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="strict",
                timeout=60,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"decision_engine.py ast-index failed:\nstderr:\n{proc.stderr}\nstdout:\n{proc.stdout}",
            )
            payload = json.loads(proc.stdout)

        self.assertEqual(payload["status"], "SUCCESS")
        self.assertGreaterEqual(payload["total_files"], 2)
        self.assertGreater(payload["total_symbols"], 0)
        self.assertEqual(payload.get("indexer_errors"), [])

        sym_names = {s["symbol_name"] for s in payload["ranked_symbols"]}
        sym_files = {s["file"].replace("\\", "/") for s in payload["ranked_symbols"]}
        self.assertIn("coreIndex", sym_names)
        self.assertIn("core_app", sym_names)
        self.assertTrue(any(f.endswith("packages/core/src/index.ts") for f in sym_files))
        self.assertTrue(any(f.endswith("packages/core/src/app.py") for f in sym_files))


if __name__ == "__main__":
    unittest.main()
