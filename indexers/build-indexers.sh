#!/usr/bin/env bash
# Compiles and bundles all AST indexers:
#   - Platform-specific native binaries -> skills/verify-and-fix/bin/<platform>/
#   - Platform-independent artifacts (.jar, .cjs, .py) -> skills/verify-and-fix/bin/common/
# Removes all intermediate build artifacts from indexers/ while preserving lockfiles.
set -euo pipefail

INDEXERS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$INDEXERS_DIR/.." && pwd)"
PLUGIN_ROOT="$REPO_ROOT/skills/verify-and-fix"

PLATFORM=""
SKIP_COMMON="false"

for arg in "$@"; do
    case "$arg" in
        --skip-common)
            SKIP_COMMON="true"
            ;;
        *)
            if [[ -z "$PLATFORM" ]]; then
                PLATFORM="$arg"
            else
                echo "ERROR: Unexpected argument: $arg" >&2
                exit 1
            fi
            ;;
    esac
done

if [[ -z "$PLATFORM" ]]; then
    OS_NAME="$(uname -s)"
    ARCH_NAME="$(uname -m)"
    case "$OS_NAME" in
        Linux*)
            if [[ "$ARCH_NAME" == "aarch64" || "$ARCH_NAME" == "arm64" ]]; then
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

RUST_TARGET=""
DOTNET_RID=""
GO_OS=""
GO_ARCH=""
EXE_EXT=""

case "$PLATFORM" in
    windows-amd64)
        RUST_TARGET="x86_64-pc-windows-msvc"
        DOTNET_RID="win-x64"
        GO_OS="windows"
        GO_ARCH="amd64"
        EXE_EXT=".exe"
        ;;
    windows-arm64)
        RUST_TARGET="aarch64-pc-windows-msvc"
        DOTNET_RID="win-arm64"
        GO_OS="windows"
        GO_ARCH="arm64"
        EXE_EXT=".exe"
        ;;
    linux-amd64)
        RUST_TARGET="x86_64-unknown-linux-gnu"
        DOTNET_RID="linux-x64"
        GO_OS="linux"
        GO_ARCH="amd64"
        ;;
    linux-arm64)
        RUST_TARGET="aarch64-unknown-linux-gnu"
        DOTNET_RID="linux-arm64"
        GO_OS="linux"
        GO_ARCH="arm64"
        ;;
    darwin-amd64)
        RUST_TARGET="x86_64-apple-darwin"
        DOTNET_RID="osx-x64"
        GO_OS="darwin"
        GO_ARCH="amd64"
        ;;
    darwin-arm64)
        RUST_TARGET="aarch64-apple-darwin"
        DOTNET_RID="osx-arm64"
        GO_OS="darwin"
        GO_ARCH="arm64"
        ;;
    *)
        echo "ERROR: Unsupported target platform '$PLATFORM'. Expected one of: windows-amd64, windows-arm64, linux-amd64, linux-arm64, darwin-amd64, darwin-arm64." >&2
        exit 1
        ;;
esac

BIN_DIR="$PLUGIN_ROOT/bin/$PLATFORM"
COMMON_BIN_DIR="$PLUGIN_ROOT/bin/common"
mkdir -p "$BIN_DIR" "$COMMON_BIN_DIR"

TEMP_BUILD_ROOT="${TMPDIR:-/tmp}/verify-and-fix-indexer-build-$$"

KOTLIN_VERSION="2.5.0"
KOTLIN_ZIP_SHA256="eed3e0c994d7588d27f74e80c5623a97118006d78ed2c5bb756af97903815a27"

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
        "$INDEXERS_DIR/ts/indexer.src.js" \
        "$INDEXERS_DIR/java/ast-indexer-java.jar" \
        "$INDEXERS_DIR/kotlin/ast-indexer-kotlin.jar"
    find "$INDEXERS_DIR" -type f \( -name "*.exe" -o -name "*.dll" -o -name "*.pdb" -o -name "*.obj" -o -name "*.o" -o -name "*.class" -o -name "*.jar" \) -delete 2>/dev/null || true
}

trap cleanup_artifacts EXIT

echo "==> Target native binary output directory: $BIN_DIR (Rust target: $RUST_TARGET, .NET RID: $DOTNET_RID)"
echo "==> Shared common artifact output directory: $COMMON_BIN_DIR"

# Fail fast if the requested Rust target is not installed
if command -v rustup >/dev/null 2>&1; then
    if ! rustup target list --installed | grep -Fxq "$RUST_TARGET"; then
        echo "ERROR: Rust target '$RUST_TARGET' is not installed. Install it via: rustup target add $RUST_TARGET" >&2
        exit 1
    fi
fi

# 1. Go AST Indexer
echo "==> [1/8] Compiling Go AST indexer for $GO_OS-$GO_ARCH ($INDEXERS_DIR/go/indexer.go)..."
(
    cd "$INDEXERS_DIR/go"
    GOOS="$GO_OS" GOARCH="$GO_ARCH" go build -ldflags="-s -w" -o "$BIN_DIR/ast-indexer-go$EXE_EXT" indexer.go
)

# 2. Rust AST Indexer
echo "==> [2/8] Compiling Rust AST indexer ($INDEXERS_DIR/rust/Cargo.toml) for $RUST_TARGET..."
cargo build --release --locked --target "$RUST_TARGET" --manifest-path "$INDEXERS_DIR/rust/Cargo.toml"
cp -f "$INDEXERS_DIR/rust/target/$RUST_TARGET/release/ast-indexer-rust$EXE_EXT" "$BIN_DIR/ast-indexer-rust$EXE_EXT"

# 3. C/C++ AST Indexer
echo "==> [3/8] Compiling C/C++ AST indexer ($INDEXERS_DIR/cpp/Cargo.toml) for $RUST_TARGET..."
cargo build --release --locked --target "$RUST_TARGET" --manifest-path "$INDEXERS_DIR/cpp/Cargo.toml"
cp -f "$INDEXERS_DIR/cpp/target/$RUST_TARGET/release/ast-indexer-cpp$EXE_EXT" "$BIN_DIR/ast-indexer-cpp$EXE_EXT"

# 4. C# AST Indexer (keep SelfContained=false)
echo "==> [4/8] Compiling C# AST indexer ($INDEXERS_DIR/csharp/indexer.cs) for $DOTNET_RID (SelfContained=false)..."
mkdir -p "$TEMP_BUILD_ROOT/csharp-publish"
dotnet publish "$INDEXERS_DIR/csharp/indexer.cs" -c Release -r "$DOTNET_RID" -p:SelfContained=false -p:PublishSingleFile=true -p:DebugType=none -p:DebugSymbols=false -o "$TEMP_BUILD_ROOT/csharp-publish"
cp -f "$TEMP_BUILD_ROOT/csharp-publish/indexer$EXE_EXT" "$BIN_DIR/ast-indexer-csharp$EXE_EXT"

if [[ "$SKIP_COMMON" != "true" ]]; then
    # 5 & 6. Java & Kotlin AST Indexers -> bin/common/
    # Preserve valid JAVA_HOME containing javac; only probe macOS /usr/libexec/java_home
    # or PATH when JAVA_HOME is unset or lacks javac (avoiding macOS /usr/bin/javac shim).
    if [[ -n "${JAVA_HOME:-}" && -x "$JAVA_HOME/bin/javac" ]]; then
        export PATH="$JAVA_HOME/bin:$PATH"
    else
        RESOLVED_JAVA_HOME=""
        if [[ "$(uname -s)" == Darwin* && -x "/usr/libexec/java_home" ]]; then
            RESOLVED_JAVA_HOME="$(/usr/libexec/java_home 2>/dev/null || true)"
        fi
        if [[ -z "$RESOLVED_JAVA_HOME" ]] && command -v javac >/dev/null 2>&1; then
            JAVAC_PATH="$(command -v javac)"
            JAVAC_REAL="$(readlink -f "$JAVAC_PATH" 2>/dev/null || echo "$JAVAC_PATH")"
            if [[ "$JAVAC_REAL" != "/usr/bin/javac" ]]; then
                RESOLVED_JAVA_HOME="$(dirname "$(dirname "$JAVAC_REAL")")"
            fi
        fi
        if [[ -n "$RESOLVED_JAVA_HOME" && -x "$RESOLVED_JAVA_HOME/bin/javac" ]]; then
            export JAVA_HOME="$RESOLVED_JAVA_HOME"
            export PATH="$JAVA_HOME/bin:$PATH"
        fi
    fi

    KOTLINC_BIN=""
    if command -v kotlinc >/dev/null 2>&1; then
        KOTLINC_BIN="$(command -v kotlinc)"
    elif [[ -n "${KOTLIN_HOME:-}" && -x "$KOTLIN_HOME/bin/kotlinc" ]]; then
        KOTLINC_BIN="$KOTLIN_HOME/bin/kotlinc"
    else
        echo "==> kotlinc not found on PATH; bootstrapping temporary Kotlin ${KOTLIN_VERSION} compiler..."
        mkdir -p "$TEMP_BUILD_ROOT"
        KOTLIN_ZIP="$TEMP_BUILD_ROOT/kotlin-compiler-${KOTLIN_VERSION}.zip"
        curl -fsSL "https://github.com/JetBrains/kotlin/releases/download/v${KOTLIN_VERSION}/kotlin-compiler-${KOTLIN_VERSION}.zip" -o "$KOTLIN_ZIP"
        if command -v sha256sum >/dev/null 2>&1; then
            ACTUAL_SHA256="$(sha256sum "$KOTLIN_ZIP" | awk '{print tolower($1)}')"
        elif command -v shasum >/dev/null 2>&1; then
            ACTUAL_SHA256="$(shasum -a 256 "$KOTLIN_ZIP" | awk '{print tolower($1)}')"
        else
            echo "ERROR: Neither sha256sum nor shasum is available to verify $KOTLIN_ZIP." >&2
            exit 1
        fi
        if [[ "$ACTUAL_SHA256" != "$KOTLIN_ZIP_SHA256" ]]; then
            echo "ERROR: SHA-256 verification failed for kotlin-compiler-${KOTLIN_VERSION}.zip!" >&2
            echo "  Expected: $KOTLIN_ZIP_SHA256" >&2
            echo "  Actual:   $ACTUAL_SHA256" >&2
            exit 1
        fi
        echo "==> Verified kotlin-compiler-${KOTLIN_VERSION}.zip SHA-256 ($ACTUAL_SHA256)."
        unzip -q "$KOTLIN_ZIP" -d "$TEMP_BUILD_ROOT"
        KOTLINC_BIN="$TEMP_BUILD_ROOT/kotlinc/bin/kotlinc"
    fi

    echo "==> [5/8] Compiling Java AST indexer ($INDEXERS_DIR/java/indexer.kt -> $COMMON_BIN_DIR/ast-indexer-java.jar)..."
    "$KOTLINC_BIN" "$INDEXERS_DIR/java/indexer.kt" -jvm-target 17 -include-runtime -d "$COMMON_BIN_DIR/ast-indexer-java.jar"

    echo "==> [6/8] Compiling Kotlin AST indexer ($INDEXERS_DIR/kotlin/indexer.kt -> $COMMON_BIN_DIR/ast-indexer-kotlin.jar)..."
    "$KOTLINC_BIN" "$INDEXERS_DIR/kotlin/indexer.kt" -jvm-target 17 -include-runtime -d "$COMMON_BIN_DIR/ast-indexer-kotlin.jar"

    # 7. TypeScript / JavaScript AST Indexer -> bin/common/
    echo "==> [7/8] Bundling TypeScript/JavaScript AST indexer ($INDEXERS_DIR/ts/indexer.js -> $COMMON_BIN_DIR/ast-indexer-ts.cjs)..."
    (
        cd "$INDEXERS_DIR/ts"
        npm ci --ignore-scripts --no-audit --no-fund --silent
        ./node_modules/.bin/esbuild indexer.js --bundle --minify --platform=node --target=node18 --outfile="$COMMON_BIN_DIR/ast-indexer-ts.cjs"
    )

    # 8. Python AST Indexer -> bin/common/
    echo "==> [8/8] Copying Python AST indexer ($INDEXERS_DIR/python/indexer.py -> $COMMON_BIN_DIR/ast-indexer-python.py)..."
    cp -f "$INDEXERS_DIR/python/indexer.py" "$COMMON_BIN_DIR/ast-indexer-python.py"
fi

echo "==> Build and cleanup completed successfully. Installed outputs:"
ls -lh "$BIN_DIR"
if [[ "$SKIP_COMMON" != "true" ]]; then
    ls -lh "$COMMON_BIN_DIR"
fi
