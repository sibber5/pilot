#!/usr/bin/env pwsh
# Compiles and bundles all AST indexers:
#   - Platform-specific native binaries -> skills/verify-and-fix/bin/<platform>/
#   - Platform-independent artifacts (.jar, .cjs, .py) -> skills/verify-and-fix/bin/common/
# Removes all intermediate build artifacts from indexers/ while preserving lockfiles.
[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [string]$Platform = "",
    [Parameter(Mandatory = $false)]
    [switch]$SkipCommon
)

$ErrorActionPreference = "Stop"

function Join-PathSegments {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Segments
    )
    return [System.IO.Path]::Combine($Segments)
}

$IndexersDir = $PSScriptRoot
$RepoRoot = Split-Path -Parent $IndexersDir
$PluginRoot = Join-PathSegments @($RepoRoot, "skills", "verify-and-fix")

$HostIsWin = if ($PSVersionTable.PSVersion.Major -ge 6) { [bool]$IsWindows } else { $true }
$HostExeExt = if ($HostIsWin) { ".exe" } else { "" }

if ([string]::IsNullOrWhiteSpace($Platform)) {
    $Arch = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString().ToLowerInvariant()
    $isArm = $Arch -in @("arm64", "aarch64")
    if ($IsLinux) {
        $Platform = if ($isArm) { "linux-arm64" } else { "linux-amd64" }
    } elseif ($IsMacOS) {
        $Platform = if ($isArm) { "darwin-arm64" } else { "darwin-amd64" }
    } else {
        $Platform = if ($isArm) { "windows-arm64" } else { "windows-amd64" }
    }
}

$RustTargetMap = @{
    "windows-amd64" = "x86_64-pc-windows-msvc"
    "windows-arm64" = "aarch64-pc-windows-msvc"
    "linux-amd64"   = "x86_64-unknown-linux-gnu"
    "linux-arm64"   = "aarch64-unknown-linux-gnu"
    "darwin-amd64"  = "x86_64-apple-darwin"
    "darwin-arm64"  = "aarch64-apple-darwin"
}

$DotnetRidMap = @{
    "windows-amd64" = "win-x64"
    "windows-arm64" = "win-arm64"
    "linux-amd64"   = "linux-x64"
    "linux-arm64"   = "linux-arm64"
    "darwin-amd64"  = "osx-x64"
    "darwin-arm64"  = "osx-arm64"
}

if (-not $RustTargetMap.ContainsKey($Platform)) {
    throw "Unsupported target platform '$Platform'. Expected one of: $($RustTargetMap.Keys -join ', ')"
}

$RustTarget = $RustTargetMap[$Platform]
$DotnetRid = $DotnetRidMap[$Platform]

$TargetIsWin = $Platform.StartsWith("windows")
$ExeExt = if ($TargetIsWin) { ".exe" } else { "" }
$BinDir = Join-PathSegments @($PluginRoot, "bin", $Platform)
$CommonBinDir = Join-PathSegments @($PluginRoot, "bin", "common")
New-Item -ItemType Directory -Path $BinDir -Force | Out-Null
New-Item -ItemType Directory -Path $CommonBinDir -Force | Out-Null

$TempBuildRoot = Join-Path ([System.IO.Path]::GetTempPath()) "verify-and-fix-indexer-build-$PID"

$KotlinVersion = "2.5.0"
$KotlinZipSha256 = "eed3e0c994d7588d27f74e80c5623a97118006d78ed2c5bb756af97903815a27"

# Save caller environment variables so mutations are always restored in finally
$SavedGoOs = $env:GOOS
$SavedGoArch = $env:GOARCH
$SavedJavaHome = $env:JAVA_HOME
$SavedPath = $env:PATH

function Remove-BuildArtifacts {
    Write-Host "==> Cleaning intermediate compilation and build artifacts..."
    $artifactDirs = @(
        (Join-PathSegments @($IndexersDir, "rust", "target")),
        (Join-PathSegments @($IndexersDir, "cpp", "target")),
        (Join-PathSegments @($IndexersDir, "ts", "node_modules")),
        (Join-PathSegments @($IndexersDir, "csharp", "bin")),
        (Join-PathSegments @($IndexersDir, "csharp", "obj")),
        (Join-PathSegments @($IndexersDir, "python", "__pycache__")),
        $TempBuildRoot
    )
    foreach ($dir in $artifactDirs) {
        if (Test-Path $dir) {
            Remove-Item -Recurse -Force $dir -ErrorAction SilentlyContinue
        }
    }

    # Clean dotnet single-file build cache for indexer.cs in temp directory
    $DotnetRunfileCache = Join-PathSegments @([System.IO.Path]::GetTempPath(), "dotnet", "runfile")
    if (Test-Path $DotnetRunfileCache) {
        Get-ChildItem -Path $DotnetRunfileCache -Directory -Filter "indexer-*" -ErrorAction SilentlyContinue |
            ForEach-Object { Remove-Item -Recurse -Force $_.FullName -ErrorAction SilentlyContinue }
    }

    $artifactFiles = @(
        (Join-PathSegments @($IndexersDir, "ts", "indexer.src.js")),
        (Join-PathSegments @($IndexersDir, "java", "ast-indexer-java.jar")),
        (Join-PathSegments @($IndexersDir, "kotlin", "ast-indexer-kotlin.jar"))
    )
    foreach ($file in $artifactFiles) {
        if (Test-Path $file) {
            Remove-Item -Force $file -ErrorAction SilentlyContinue
        }
    }

    # Sweep any stray compiled object/archive/binary files inside indexers/
    Get-ChildItem -Path $IndexersDir -Recurse -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Extension -in @(".exe", ".dll", ".pdb", ".obj", ".o", ".lib", ".exp", ".class", ".jar") } |
        ForEach-Object { Remove-Item -Force $_.FullName -ErrorAction SilentlyContinue }
}

function Assert-RustTargetInstalled {
    param([string]$TargetTriple)
    $RustupCmd = Get-Command rustup -ErrorAction SilentlyContinue
    if ($RustupCmd) {
        $InstalledTargets = @(& rustup target list --installed 2>$null | ForEach-Object { $_.Trim() })
        if ($LASTEXITCODE -eq 0 -and ($InstalledTargets -notcontains $TargetTriple)) {
            throw "Rust target '$TargetTriple' is not installed. Install it via: rustup target add $TargetTriple"
        }
    }
}

try {
    Write-Host "==> Target native binary output directory: $BinDir (Rust target: $RustTarget, .NET RID: $DotnetRid)"
    Write-Host "==> Shared common artifact output directory: $CommonBinDir"

    # Fail fast before starting Cargo builds if the requested Rust target is not installed
    Assert-RustTargetInstalled -TargetTriple $RustTarget

    # -------------------------------------------------------------------------
    # 1. Go AST Indexer (indexers/go/indexer.go -> bin/<platform>/ast-indexer-go[.exe])
    # -------------------------------------------------------------------------
    $GoSrcDir = Join-Path $IndexersDir "go"
    $GoOut = Join-Path $BinDir "ast-indexer-go$ExeExt"
    $goOs = if ($Platform.StartsWith("windows")) { "windows" } elseif ($Platform.StartsWith("darwin")) { "darwin" } else { "linux" }
    $goArch = if ($Platform.EndsWith("-arm64")) { "arm64" } else { "amd64" }
    Write-Host "==> [1/8] Compiling Go AST indexer for $goOs-$goArch ($GoSrcDir/indexer.go)..."
    Push-Location $GoSrcDir
    try {
        $env:GOOS = $goOs
        $env:GOARCH = $goArch
        & go build -ldflags="-s -w" -o $GoOut indexer.go
        if ($LASTEXITCODE -ne 0) { throw "Go build failed with exit code $LASTEXITCODE" }
    } finally {
        if ($null -eq $SavedGoOs) { Remove-Item Env:GOOS -ErrorAction SilentlyContinue } else { $env:GOOS = $SavedGoOs }
        if ($null -eq $SavedGoArch) { Remove-Item Env:GOARCH -ErrorAction SilentlyContinue } else { $env:GOARCH = $SavedGoArch }
        Pop-Location
    }

    # -------------------------------------------------------------------------
    # 2. Rust AST Indexer (indexers/rust/indexer.rs -> bin/<platform>/ast-indexer-rust[.exe])
    # -------------------------------------------------------------------------
    $RustManifest = Join-PathSegments @($IndexersDir, "rust", "Cargo.toml")
    $RustBuiltBin = Join-PathSegments @($IndexersDir, "rust", "target", $RustTarget, "release", "ast-indexer-rust$ExeExt")
    $RustOut = Join-Path $BinDir "ast-indexer-rust$ExeExt"
    Write-Host "==> [2/8] Compiling Rust AST indexer ($RustManifest) for $RustTarget..."
    & cargo build --release --locked --target $RustTarget --manifest-path $RustManifest
    if ($LASTEXITCODE -ne 0) { throw "Cargo build for Rust indexer ($RustTarget) failed with exit code $LASTEXITCODE" }
    if (-not (Test-Path $RustBuiltBin)) { throw "Expected Rust binary not found at $RustBuiltBin" }
    Copy-Item -Force $RustBuiltBin $RustOut

    # -------------------------------------------------------------------------
    # 3. C/C++ AST Indexer (indexers/cpp/indexer.rs -> bin/<platform>/ast-indexer-cpp[.exe])
    # -------------------------------------------------------------------------
    $CppManifest = Join-PathSegments @($IndexersDir, "cpp", "Cargo.toml")
    $CppBuiltBin = Join-PathSegments @($IndexersDir, "cpp", "target", $RustTarget, "release", "ast-indexer-cpp$ExeExt")
    $CppOut = Join-Path $BinDir "ast-indexer-cpp$ExeExt"
    Write-Host "==> [3/8] Compiling C/C++ AST indexer ($CppManifest) for $RustTarget..."
    & cargo build --release --locked --target $RustTarget --manifest-path $CppManifest
    if ($LASTEXITCODE -ne 0) { throw "Cargo build for C/C++ indexer ($RustTarget) failed with exit code $LASTEXITCODE" }
    if (-not (Test-Path $CppBuiltBin)) { throw "Expected C/C++ binary not found at $CppBuiltBin" }
    Copy-Item -Force $CppBuiltBin $CppOut

    # -------------------------------------------------------------------------
    # 4. C# AST Indexer (indexers/csharp/indexer.cs -> bin/<platform>/ast-indexer-csharp[.exe])
    # -------------------------------------------------------------------------
    $CsSrc = Join-PathSegments @($IndexersDir, "csharp", "indexer.cs")
    $CsTempOut = Join-Path $TempBuildRoot "csharp-publish"
    $CsOut = Join-Path $BinDir "ast-indexer-csharp$ExeExt"
    Write-Host "==> [4/8] Compiling C# AST indexer ($CsSrc) for $DotnetRid (SelfContained=false)..."
    & dotnet publish $CsSrc -c Release -r $DotnetRid -p:SelfContained=false -p:PublishSingleFile=true -p:DebugType=none -p:DebugSymbols=false -o $CsTempOut
    if ($LASTEXITCODE -ne 0) { throw "dotnet publish for C# indexer failed with exit code $LASTEXITCODE" }
    Copy-Item -Force (Join-Path $CsTempOut "indexer$ExeExt") $CsOut

    if (-not $SkipCommon) {
        # ---------------------------------------------------------------------
        # 5 & 6. Java & Kotlin AST Indexers (indexer.kt -> bin/common/ast-indexer-{java,kotlin}.jar)
        # ---------------------------------------------------------------------
        # Preserve valid JAVA_HOME containing javac; otherwise resolve from javac on PATH
        $ValidJavaHome = $false
        if ($env:JAVA_HOME) {
            $HomeJavac = Join-PathSegments @($env:JAVA_HOME, "bin", "javac$HostExeExt")
            if (Test-Path $HomeJavac) {
                $ValidJavaHome = $true
                $JdkBinDir = Split-Path -Parent $HomeJavac
                $env:PATH = "$JdkBinDir$([System.IO.Path]::PathSeparator)$env:PATH"
            }
        }
        if (-not $ValidJavaHome) {
            $JavacCmd = Get-Command javac -ErrorAction SilentlyContinue
            if ($JavacCmd) {
                $JdkBinDir = Split-Path -Parent $JavacCmd.Source
                $env:JAVA_HOME = Split-Path -Parent $JdkBinDir
                $env:PATH = "$JdkBinDir$([System.IO.Path]::PathSeparator)$env:PATH"
            }
        }

        $KotlincCmd = Get-Command kotlinc -ErrorAction SilentlyContinue
        $KotlincBin = if ($KotlincCmd) { $KotlincCmd.Source } else { $null }
        $KotlincName = "kotlinc" + $(if ($HostIsWin) { ".bat" } else { "" })

        if (-not $KotlincBin -and $env:KOTLIN_HOME) {
            $Candidate = Join-PathSegments @($env:KOTLIN_HOME, "bin", $KotlincName)
            if (Test-Path $Candidate) { $KotlincBin = $Candidate }
        }

        if (-not $KotlincBin) {
            Write-Host "==> kotlinc not found on PATH; bootstrapping temporary Kotlin $KotlinVersion compiler in $TempBuildRoot..."
            New-Item -ItemType Directory -Path $TempBuildRoot -Force | Out-Null
            $KotlinZip = Join-Path $TempBuildRoot "kotlin-compiler-$KotlinVersion.zip"
            $KotlinUrl = "https://github.com/JetBrains/kotlin/releases/download/v$KotlinVersion/kotlin-compiler-$KotlinVersion.zip"
            Invoke-WebRequest -Uri $KotlinUrl -OutFile $KotlinZip -UseBasicParsing
            $ActualSha256 = (Get-FileHash -Path $KotlinZip -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($ActualSha256 -ne $KotlinZipSha256) {
                throw "SHA-256 verification failed for kotlin-compiler-$KotlinVersion.zip! Expected $KotlinZipSha256, got $ActualSha256."
            }
            Write-Host "==> Verified kotlin-compiler-$KotlinVersion.zip SHA-256 ($ActualSha256)."
            Expand-Archive -Path $KotlinZip -DestinationPath $TempBuildRoot -Force
            $KotlincBin = Join-PathSegments @($TempBuildRoot, "kotlinc", "bin", $KotlincName)
        }

        $JavaKtSrc = Join-PathSegments @($IndexersDir, "java", "indexer.kt")
        $JavaJarOut = Join-Path $CommonBinDir "ast-indexer-java.jar"
        Write-Host "==> [5/8] Compiling Java AST indexer ($JavaKtSrc -> $JavaJarOut)..."
        & $KotlincBin $JavaKtSrc -jvm-target 17 -include-runtime -d $JavaJarOut
        if ($LASTEXITCODE -ne 0) { throw "Kotlin build for Java indexer failed with exit code $LASTEXITCODE" }

        $KotlinKtSrc = Join-PathSegments @($IndexersDir, "kotlin", "indexer.kt")
        $KotlinJarOut = Join-Path $CommonBinDir "ast-indexer-kotlin.jar"
        Write-Host "==> [6/8] Compiling Kotlin AST indexer ($KotlinKtSrc -> $KotlinJarOut)..."
        & $KotlincBin $KotlinKtSrc -jvm-target 17 -include-runtime -d $KotlinJarOut
        if ($LASTEXITCODE -ne 0) { throw "Kotlin build for Kotlin indexer failed with exit code $LASTEXITCODE" }

        # ---------------------------------------------------------------------
        # 7. TypeScript / JavaScript AST Indexer (indexers/ts/indexer.js -> bin/common/ast-indexer-ts.cjs)
        # ---------------------------------------------------------------------
        $TsDir = Join-Path $IndexersDir "ts"
        $TsOut = Join-Path $CommonBinDir "ast-indexer-ts.cjs"
        Write-Host "==> [7/8] Bundling TypeScript/JavaScript AST indexer ($TsDir/indexer.js -> $TsOut)..."
        Push-Location $TsDir
        try {
            & npm ci --ignore-scripts --no-audit --no-fund --silent
            if ($LASTEXITCODE -ne 0) { throw "npm ci in indexers/ts failed with exit code $LASTEXITCODE" }
            $EsbuildName = "esbuild" + $(if ($HostIsWin) { ".cmd" } else { "" })
            $EsbuildCmd = Join-PathSegments @($TsDir, "node_modules", ".bin", $EsbuildName)
            & $EsbuildCmd indexer.js --bundle --minify --platform=node --target=node18 "--outfile=$TsOut"
            if ($LASTEXITCODE -ne 0) { throw "esbuild bundling failed with exit code $LASTEXITCODE" }
        } finally {
            Pop-Location
        }

        # ---------------------------------------------------------------------
        # 8. Python AST Indexer (indexers/python/indexer.py -> bin/common/ast-indexer-python.py)
        # ---------------------------------------------------------------------
        $PySrc = Join-PathSegments @($IndexersDir, "python", "indexer.py")
        $PyOut = Join-Path $CommonBinDir "ast-indexer-python.py"
        Write-Host "==> [8/8] Copying Python AST indexer ($PySrc -> $PyOut)..."
        Copy-Item -Force $PySrc $PyOut
    }

    Write-Host "==> Indexers compiled and installed to $BinDir and $CommonBinDir."
} finally {
    if ($null -eq $SavedGoOs) { Remove-Item Env:GOOS -ErrorAction SilentlyContinue } else { $env:GOOS = $SavedGoOs }
    if ($null -eq $SavedGoArch) { Remove-Item Env:GOARCH -ErrorAction SilentlyContinue } else { $env:GOARCH = $SavedGoArch }
    if ($null -eq $SavedJavaHome) { Remove-Item Env:JAVA_HOME -ErrorAction SilentlyContinue } else { $env:JAVA_HOME = $SavedJavaHome }
    if ($null -eq $SavedPath) { Remove-Item Env:PATH -ErrorAction SilentlyContinue } else { $env:PATH = $SavedPath }
    Remove-BuildArtifacts
}

Write-Host "==> Build and cleanup completed successfully. Installed outputs:"
Get-ChildItem -Path $BinDir -File | Select-Object Name, Length, LastWriteTime | Format-Table -AutoSize
if (-not $SkipCommon -and (Test-Path $CommonBinDir)) {
    Get-ChildItem -Path $CommonBinDir -File | Select-Object Name, Length, LastWriteTime | Format-Table -AutoSize
}
