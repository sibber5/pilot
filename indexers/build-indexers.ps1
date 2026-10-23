#!/usr/bin/env pwsh
# Compiles and bundles all AST indexers, copies outputs to skills/verify-and-fix/bin/<platform>/,
# and removes all intermediate build artifacts from indexers/.
[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [string]$Platform = ""
)

$ErrorActionPreference = "Stop"

$IndexersDir = $PSScriptRoot
$RepoRoot = Split-Path -Parent $IndexersDir
$PluginRoot = Join-Path $RepoRoot "skills\verify-and-fix"

if ([string]::IsNullOrWhiteSpace($Platform)) {
    $Arch = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString().ToLowerInvariant()
    $isArm = $Arch -in @("arm64", "arm")
    if ($IsLinux) {
        $Platform = if ($isArm) { "linux-arm64" } else { "linux-amd64" }
    } elseif ($IsMacOS) {
        $Platform = if ($isArm) { "darwin-arm64" } else { "darwin-amd64" }
    } else {
        $Platform = if ($isArm) { "windows-arm64" } else { "windows-amd64" }
    }
}

$IsWin = $Platform.StartsWith("windows")
$ExeExt = if ($IsWin) { ".exe" } else { "" }
$BinDir = Join-Path $PluginRoot "bin" $Platform
New-Item -ItemType Directory -Path $BinDir -Force | Out-Null

$TempBuildRoot = Join-Path ([System.IO.Path]::GetTempPath()) "verify-and-fix-indexer-build-$PID"

function Remove-BuildArtifacts {
    Write-Host "==> Cleaning intermediate compilation and build artifacts..."
    $artifactDirs = @(
        (Join-Path $IndexersDir "rust\target"),
        (Join-Path $IndexersDir "cpp\target"),
        (Join-Path $IndexersDir "ts\node_modules"),
        (Join-Path $IndexersDir "csharp\bin"),
        (Join-Path $IndexersDir "csharp\obj"),
        (Join-Path $IndexersDir "python\__pycache__"),
        $TempBuildRoot
    )
    foreach ($dir in $artifactDirs) {
        if (Test-Path $dir) {
            Remove-Item -Recurse -Force $dir -ErrorAction SilentlyContinue
        }
    }

    # Clean dotnet single-file build cache for indexer.cs in temp directory
    $DotnetRunfileCache = Join-Path ([System.IO.Path]::GetTempPath()) "dotnet\runfile"
    if (Test-Path $DotnetRunfileCache) {
        Get-ChildItem -Path $DotnetRunfileCache -Directory -Filter "indexer-*" -ErrorAction SilentlyContinue |
            ForEach-Object { Remove-Item -Recurse -Force $_.FullName -ErrorAction SilentlyContinue }
    }

    $artifactFiles = @(
        (Join-Path $IndexersDir "rust\Cargo.lock"),
        (Join-Path $IndexersDir "cpp\Cargo.lock"),
        (Join-Path $IndexersDir "ts\package-lock.json"),
        (Join-Path $IndexersDir "ts\indexer.src.js"),
        (Join-Path $IndexersDir "java\ast-indexer-java.jar"),
        (Join-Path $IndexersDir "kotlin\ast-indexer-kotlin.jar")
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

try {
    Write-Host "==> Target binary output directory: $BinDir"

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
        Pop-Location
    }

    # -------------------------------------------------------------------------
    # 2. Rust AST Indexer (indexers/rust/indexer.rs -> bin/<platform>/ast-indexer-rust[.exe])
    # -------------------------------------------------------------------------
    $RustManifest = Join-Path $IndexersDir "rust\Cargo.toml"
    $RustBuiltBin = Join-Path $IndexersDir "rust\target\release\ast-indexer-rust$ExeExt"
    $RustOut = Join-Path $BinDir "ast-indexer-rust$ExeExt"
    Write-Host "==> [2/8] Compiling Rust AST indexer ($RustManifest)..."
    & cargo build --release --manifest-path $RustManifest
    if ($LASTEXITCODE -ne 0) { throw "Cargo build for Rust indexer failed with exit code $LASTEXITCODE" }
    Copy-Item -Force $RustBuiltBin $RustOut

    # -------------------------------------------------------------------------
    # 3. C/C++ AST Indexer (indexers/cpp/indexer.rs -> bin/<platform>/ast-indexer-cpp[.exe])
    # -------------------------------------------------------------------------
    $CppManifest = Join-Path $IndexersDir "cpp\Cargo.toml"
    $CppBuiltBin = Join-Path $IndexersDir "cpp\target\release\ast-indexer-cpp$ExeExt"
    $CppOut = Join-Path $BinDir "ast-indexer-cpp$ExeExt"
    Write-Host "==> [3/8] Compiling C/C++ AST indexer ($CppManifest)..."
    & cargo build --release --manifest-path $CppManifest
    if ($LASTEXITCODE -ne 0) { throw "Cargo build for C/C++ indexer failed with exit code $LASTEXITCODE" }
    Copy-Item -Force $CppBuiltBin $CppOut

    # -------------------------------------------------------------------------
    # 4. C# AST Indexer (indexers/csharp/indexer.cs -> bin/<platform>/ast-indexer-csharp[.exe])
    # -------------------------------------------------------------------------
    $CsSrc = Join-Path $IndexersDir "csharp\indexer.cs"
    $CsTempOut = Join-Path $TempBuildRoot "csharp-publish"
    $CsOut = Join-Path $BinDir "ast-indexer-csharp$ExeExt"
    $DotnetRid = switch ($Platform) {
        "windows-amd64" { "win-x64" }
        "windows-arm64" { "win-arm64" }
        "linux-amd64"   { "linux-x64" }
        "linux-arm64"   { "linux-arm64" }
        "darwin-amd64"  { "osx-x64" }
        "darwin-arm64"  { "osx-arm64" }
        default         { "win-x64" }
    }
    Write-Host "==> [4/8] Compiling C# AST indexer ($CsSrc) for $DotnetRid..."
    & dotnet publish $CsSrc -c Release -r $DotnetRid -p:SelfContained=false -p:PublishSingleFile=true -p:DebugType=none -p:DebugSymbols=false -o $CsTempOut
    if ($LASTEXITCODE -ne 0) { throw "dotnet publish for C# indexer failed with exit code $LASTEXITCODE" }
    Copy-Item -Force (Join-Path $CsTempOut "indexer$ExeExt") $CsOut

    # -------------------------------------------------------------------------
    # 5 & 6. Java & Kotlin AST Indexers (indexer.kt -> bin/<platform>/ast-indexer-{java,kotlin}.jar)
    # -------------------------------------------------------------------------
    # Ensure JAVA_HOME points to the full JDK (sibling of javac) rather than a legacy JRE shim
    $JavacCmd = Get-Command javac -ErrorAction SilentlyContinue
    if ($JavacCmd) {
        $JdkBinDir = Split-Path -Parent $JavacCmd.Source
        $env:JAVA_HOME = Split-Path -Parent $JdkBinDir
        $env:PATH = "$JdkBinDir$([System.IO.Path]::PathSeparator)$env:PATH"
    }

    $KotlincCmd = Get-Command kotlinc -ErrorAction SilentlyContinue
    $KotlincBin = if ($KotlincCmd) { $KotlincCmd.Source } else { $null }

    if (-not $KotlincBin -and $env:KOTLIN_HOME) {
        $Candidate = Join-Path $env:KOTLIN_HOME ("bin\kotlinc" + $(if ($IsWin) { ".bat" } else { "" }))
        if (Test-Path $Candidate) { $KotlincBin = $Candidate }
    }

    if (-not $KotlincBin) {
        Write-Host "==> kotlinc not found on PATH; bootstrapping temporary Kotlin 2.1.10 compiler in $TempBuildRoot..."
        New-Item -ItemType Directory -Path $TempBuildRoot -Force | Out-Null
        $KotlinZip = Join-Path $TempBuildRoot "kotlin-compiler-2.1.10.zip"
        $KotlinUrl = "https://github.com/JetBrains/kotlin/releases/download/v2.1.10/kotlin-compiler-2.1.10.zip"
        Invoke-WebRequest -Uri $KotlinUrl -OutFile $KotlinZip -UseBasicParsing
        Expand-Archive -Path $KotlinZip -DestinationPath $TempBuildRoot -Force
        $KotlincBin = Join-Path $TempBuildRoot ("kotlinc\bin\kotlinc" + $(if ($IsWin) { ".bat" } else { "" }))
    }

    $JavaKtSrc = Join-Path $IndexersDir "java\indexer.kt"
    $JavaJarOut = Join-Path $BinDir "ast-indexer-java.jar"
    Write-Host "==> [5/8] Compiling Java AST indexer ($JavaKtSrc)..."
    & $KotlincBin $JavaKtSrc -include-runtime -d $JavaJarOut
    if ($LASTEXITCODE -ne 0) { throw "Kotlin build for Java indexer failed with exit code $LASTEXITCODE" }

    $KotlinKtSrc = Join-Path $IndexersDir "kotlin\indexer.kt"
    $KotlinJarOut = Join-Path $BinDir "ast-indexer-kotlin.jar"
    Write-Host "==> [6/8] Compiling Kotlin AST indexer ($KotlinKtSrc)..."
    & $KotlincBin $KotlinKtSrc -include-runtime -d $KotlinJarOut
    if ($LASTEXITCODE -ne 0) { throw "Kotlin build for Kotlin indexer failed with exit code $LASTEXITCODE" }

    # -------------------------------------------------------------------------
    # 7. TypeScript / JavaScript AST Indexer (indexers/ts/indexer.js -> bin/<platform>/ast-indexer-ts.cjs)
    # -------------------------------------------------------------------------
    $TsDir = Join-Path $IndexersDir "ts"
    $TsOut = Join-Path $BinDir "ast-indexer-ts.cjs"
    Write-Host "==> [7/8] Bundling TypeScript/JavaScript AST indexer ($TsDir/indexer.js)..."
    Push-Location $TsDir
    try {
        & npm install --no-audit --no-fund --silent
        if ($LASTEXITCODE -ne 0) { throw "npm install in indexers/ts failed with exit code $LASTEXITCODE" }
        $EsbuildCmd = Join-Path $TsDir ("node_modules\.bin\esbuild" + $(if ($IsWin) { ".cmd" } else { "" }))
        & $EsbuildCmd indexer.js --bundle --minify --platform=node --target=node18 "--outfile=$TsOut"
        if ($LASTEXITCODE -ne 0) { throw "esbuild bundling failed with exit code $LASTEXITCODE" }
    } finally {
        Pop-Location
    }

    # -------------------------------------------------------------------------
    # 8. Python AST Indexer (indexers/python/indexer.py -> bin/<platform>/ast-indexer-python.py)
    # -------------------------------------------------------------------------
    $PySrc = Join-Path $IndexersDir "python\indexer.py"
    $PyOut = Join-Path $BinDir "ast-indexer-python.py"
    Write-Host "==> [8/8] Copying Python AST indexer ($PySrc)..."
    Copy-Item -Force $PySrc $PyOut

    Write-Host "==> All indexers compiled and copied to $BinDir."
} finally {
    Remove-BuildArtifacts
}

Write-Host "==> Build and cleanup completed successfully. Installed outputs:"
Get-ChildItem -Path $BinDir -File | Select-Object Name, Length, LastWriteTime | Format-Table -AutoSize
