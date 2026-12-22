# Test, build and install the bridge. Save and quit Minecraft first. Keeps a copy of the jar it replaces.
[CmdletBinding()]
param([string] $Instance = (Join-Path $env:APPDATA 'PrismLauncher\instances\GregTech Community Pack Modern'))
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (!$env:JAVA_HOME) { throw 'Set JAVA_HOME to a JDK 17 folder first.' }

python -m unittest
if ($LASTEXITCODE) { throw 'Python tests failed. Nothing was installed.' }
if (Get-Command node -ErrorAction SilentlyContinue) {
    node --check src/main/resources/web/app.js
    if ($LASTEXITCODE) { throw 'Dashboard script has an error. Nothing was installed.' }
}
$packMods = Join-Path $Instance 'minecraft\mods'
.\gradlew.bat "-PpackMods=$packMods" test jar
if ($LASTEXITCODE) { throw 'Java build failed. Nothing was installed. The old bridge still works for tools and bronze.' }

$old = Join-Path $Instance 'minecraft\mods\auto-player-0.1.0.jar'
if (Test-Path -LiteralPath $old) {
    New-Item -ItemType Directory -Force runtime | Out-Null
    Copy-Item -LiteralPath $old -Destination ('runtime\auto-player-before-{0}.jar' -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
}
.\install.ps1 -Instance $Instance -UpdateBridge
Write-Output 'Done. Start the pack, open Auto Player Test, then run: python progress.py'
