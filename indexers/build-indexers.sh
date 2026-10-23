#!/usr/bin/env bash
# Compiles and bundles all AST indexers, copies outputs to skills/verify-and-fix/bin/<platform>/,
# and removes all intermediate build artifacts from indexers/.
set -euo pipefail

INDEXERS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$INDEXERS_DIR/.." && pwd)"
PLUGIN_ROOT="$REPO_ROOT/skills/verify-and-fix"

PLATFORM="${1:-}"
if [[ -z "$PLATFORM" ]]; then
    OS_NAME="$(uname -s)"
    ARCH_NAME="$(uname -m)"
    case "$OS_NAME" in
        Linux*)
            if [[ "$ARCH_NAME" == "aarch64" || "$ARCH_NAME" == "arm64" || "$ARCH_NAME" == armv8* ]]; then
                PLATFORM="linux-arm64"
            else
                PLATFORM="linux-amd64"
            fi
            ;;
        Darwin*)
            if [[ "$ARCH_NAME" == "arm64" || "$ARCH_NAME" == "aarch64" ]]; then
                PLATFORM="darwin-arm64"
            else
                PLATFORM="darwin-amd64"
            fi
            ;;
        CYGWIN*|MINGW*|MSYS*)
            if [[ "$ARCH_NAME" == "aarch64" || "$ARCH_NAME" == "arm64" ]]; then
                PLATFORM="windows-arm64"
            else
                PLATFORM="windows-amd64"
            fi
            ;;
        *)
            PLATFORM="linux-amd64"
            ;;
    esac
fi

EXE_EXT=""
if [[ "$PLATFORM" == windows* ]]; then
    EXE_EXT=".exe"
fi

BIN_DIR="$PLUGIN_ROOT/bin/$PLATFORM"
mkdir -p "$BIN_DIR"

TEMP_BUILD_ROOT="${TMPDIR:-/tmp}/verify-and-fix-indexer-build-$$"

cleanup_artifacts() {
    echo "==> Cleaning intermediate compilation and build artifacts..."
    rm -rf \
        "$INDEXERS_DIR/rust/target" \
        "$INDEXERS_DIR/cpp/target" \
        "$INDEXERS_DIR/ts/node_modules" \
        "$INDEXERS_DIR/csharp/bin" \
        "$INDEXERS_DIR/csharp/obj" \
        "$INDEXERS_DIR/python/__pycache__" \
        "${TMPDIR:-/tmp}/dotnet/runfile"/indexer-* \
        "$TEMP_BUILD_ROOT"
    rm -f \
        "$INDEXERS_DIR/rust/Cargo.lock" \
        "$INDEXERS_DIR/cpp/Cargo.lock" \
        "$INDEXERS_DIR/ts/package-lock.json" \
        "$INDEXERS_DIR/ts/indexer.src.js" \
        "$INDEXERS_DIR/java/ast-indexer-java.jar" \
        "$INDEXERS_DIR/kotlin/ast-indexer-kotlin.jar"
    find "$INDEXERS_DIR" -type f \( -name "*.exe" -o -name "*.dll" -o -name "*.pdb" -o -name "*.obj" -o -name "*.o" -o -name "*.class" -o -name "*.jar" \) -delete 2>/dev/null || true
}

trap cleanup_artifacts EXIT

echo "==> Target binary output directory: $BIN_DIR"

# 1. Go AST Indexer
GO_OS="linux"
if [[ "$PLATFORM" == windows* ]]; then
    GO_OS="windows"
elif [[ "$PLATFORM" == darwin* ]]; then
    GO_OS="darwin"
fi
GO_ARCH="amd64"
if [[ "$PLATFORM" == *-arm64 ]]; then
    GO_ARCH="arm64"
fi
echo "==> [1/8] Compiling Go AST indexer for $GO_OS-$GO_ARCH ($INDEXERS_DIR/go/indexer.go)..."
(
    cd "$INDEXERS_DIR/go"
    GOOS="$GO_OS" GOARCH="$GO_ARCH" go build -ldflags="-s -w" -o "$BIN_DIR/ast-indexer-go$EXE_EXT" indexer.go
)

# 2. Rust AST Indexer
echo "==> [2/8] Compiling Rust AST indexer ($INDEXERS_DIR/rust/Cargo.toml)..."
cargo build --release --manifest-path "$INDEXERS_DIR/rust/Cargo.toml"
cp -f "$INDEXERS_DIR/rust/target/release/ast-indexer-rust$EXE_EXT" "$BIN_DIR/ast-indexer-rust$EXE_EXT"

# 3. C/C++ AST Indexer
echo "==> [3/8] Compiling C/C++ AST indexer ($INDEXERS_DIR/cpp/Cargo.toml)..."
cargo build --release --manifest-path "$INDEXERS_DIR/cpp/Cargo.toml"
cp -f "$INDEXERS_DIR/cpp/target/release/ast-indexer-cpp$EXE_EXT" "$BIN_DIR/ast-indexer-cpp$EXE_EXT"

# 4. C# AST Indexer
DOTNET_RID="linux-x64"
case "$PLATFORM" in
    windows-amd64) DOTNET_RID="win-x64" ;;
    windows-arm64) DOTNET_RID="win-arm64" ;;
    linux-amd64)   DOTNET_RID="linux-x64" ;;
    linux-arm64)   DOTNET_RID="linux-arm64" ;;
    darwin-amd64)  DOTNET_RID="osx-x64" ;;
    darwin-arm64)  DOTNET_RID="osx-arm64" ;;
    *)             DOTNET_RID="linux-x64" ;;
esac
echo "==> [4/8] Compiling C# AST indexer ($INDEXERS_DIR/csharp/indexer.cs) for $DOTNET_RID..."
mkdir -p "$TEMP_BUILD_ROOT/csharp-publish"
dotnet publish "$INDEXERS_DIR/csharp/indexer.cs" -c Release -r "$DOTNET_RID" -p:SelfContained=false -p:PublishSingleFile=true -p:DebugType=none -p:DebugSymbols=false -o "$TEMP_BUILD_ROOT/csharp-publish"
cp -f "$TEMP_BUILD_ROOT/csharp-publish/indexer$EXE_EXT" "$BIN_DIR/ast-indexer-csharp$EXE_EXT"

# 5 & 6. Java & Kotlin AST Indexers
if command -v javac >/dev/null 2>&1; then
    JAVAC_REAL="$(readlink -f "$(command -v javac)" 2>/dev/null || command -v javac)"
    JDK_BIN_DIR="$(dirname "$JAVAC_REAL")"
    export JAVA_HOME="$(dirname "$JDK_BIN_DIR")"
    export PATH="$JDK_BIN_DIR:$PATH"
fi

KOTLINC_BIN=""
if command -v kotlinc >/dev/null 2>&1; then
    KOTLINC_BIN="$(command -v kotlinc)"
elif [[ -n "${KOTLIN_HOME:-}" && -x "$KOTLIN_HOME/bin/kotlinc" ]]; then
    KOTLINC_BIN="$KOTLIN_HOME/bin/kotlinc"
else
    echo "==> kotlinc not found on PATH; bootstrapping temporary Kotlin 2.1.10 compiler..."
    mkdir -p "$TEMP_BUILD_ROOT"
    KOTLIN_ZIP="$TEMP_BUILD_ROOT/kotlin-compiler-2.1.10.zip"
    curl -fsSL "https://github.com/JetBrains/kotlin/releases/download/v2.1.10/kotlin-compiler-2.1.10.zip" -o "$KOTLIN_ZIP"
    unzip -q "$KOTLIN_ZIP" -d "$TEMP_BUILD_ROOT"
    KOTLINC_BIN="$TEMP_BUILD_ROOT/kotlinc/bin/kotlinc"
fi

echo "==> [5/8] Compiling Java AST indexer ($INDEXERS_DIR/java/indexer.kt)..."
"$KOTLINC_BIN" "$INDEXERS_DIR/java/indexer.kt" -include-runtime -d "$BIN_DIR/ast-indexer-java.jar"

echo "==> [6/8] Compiling Kotlin AST indexer ($INDEXERS_DIR/kotlin/indexer.kt)..."
"$KOTLINC_BIN" "$INDEXERS_DIR/kotlin/indexer.kt" -include-runtime -d "$BIN_DIR/ast-indexer-kotlin.jar"

# 7. TypeScript / JavaScript AST Indexer
echo "==> [7/8] Bundling TypeScript/JavaScript AST indexer ($INDEXERS_DIR/ts/indexer.js)..."
(
    cd "$INDEXERS_DIR/ts"
    npm install --no-audit --no-fund --silent
    ./node_modules/.bin/esbuild indexer.js --bundle --minify --platform=node --target=node18 --outfile="$BIN_DIR/ast-indexer-ts.cjs"
)

# 8. Python AST Indexer
echo "==> [8/8] Copying Python AST indexer ($INDEXERS_DIR/python/indexer.py)..."
cp -f "$INDEXERS_DIR/python/indexer.py" "$BIN_DIR/ast-indexer-python.py"

echo "==> Build and cleanup completed successfully. Installed outputs:"
ls -lh "$BIN_DIR"
