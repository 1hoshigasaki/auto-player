# Run after .\gradlew.bat test jar and after exiting the game.
[CmdletBinding(SupportsShouldProcess)]
param(
    [string] $Instance = (Join-Path $env:APPDATA 'PrismLauncher\instances\GregTech Community Pack Modern'),
    [switch] $UpdateBridge
)
$ErrorActionPreference = 'Stop'
$pack = Get-Content -Raw -LiteralPath (Join-Path $Instance 'mmc-pack.json') | ConvertFrom-Json
$versions = @{}
foreach ($entry in $pack.components) { $versions[$entry.uid] = $entry.version }
if ($versions['net.minecraft'] -ne '1.20.1' -or $versions['net.minecraftforge'] -ne '47.4.10') {
    throw 'Expected Minecraft 1.20.1 and Forge 47.4.10.'
}
$mods = Join-Path $Instance 'minecraft\mods'
if (!(Test-Path -LiteralPath (Join-Path $mods 'gtceu-1.20.1-7.5.1.jar') -PathType Leaf)) {
    throw 'Expected GTCEu 7.5.1 in the Modern instance.'
}
$running = Get-Process javaw,java -ErrorAction SilentlyContinue | Where-Object {
    $_.MainWindowTitle -match 'Minecraft|GregTech|Forge'
}
if ($running) { throw 'Exit Minecraft before installing.' }

$baritone = Get-Item -LiteralPath (Join-Path $PSScriptRoot '.deps\baritone-api-forge-1.10.5.jar')
$bridge = Get-Item -LiteralPath (Join-Path $PSScriptRoot 'build\libs\auto-player-0.1.0.jar')
if ((Get-FileHash -LiteralPath $baritone.FullName).Hash -ne '6767478e2dd51c6ef278dcf76aabc78f238bc545e8806f82db718b9225ced45e') {
    throw 'Unexpected Baritone checksum.'
}
foreach ($file in (Get-ChildItem -LiteralPath $mods -File)) {
    if ($file.Name -match '^(baritone|auto-?player).*\.jar$' -and $file.Name -notin @($baritone.Name, $bridge.Name)) {
        throw "Resolve conflicting mod before installing: $($file.Name)"
    }
}
$pending = @()
foreach ($artifact in @($baritone, $bridge)) {
    $target = Join-Path $mods $artifact.Name
    if (Test-Path -LiteralPath $target) {
        if ((Get-FileHash -LiteralPath $target).Hash -eq (Get-FileHash -LiteralPath $artifact.FullName).Hash) {
            Write-Output "$($artifact.Name) already installed"
            continue
        }
        if ($artifact.Name -ne $bridge.Name -or !$UpdateBridge) {
            throw "Different file already installed at $target. Use -UpdateBridge only to replace the bridge."
        }
    }
    $pending += $artifact
}
foreach ($artifact in $pending) {
    $target = Join-Path $mods $artifact.Name
    if ($PSCmdlet.ShouldProcess($target, 'Install client mod')) {
        Copy-Item -LiteralPath $artifact.FullName -Destination $target
        if ((Get-FileHash -LiteralPath $target).Hash -ne (Get-FileHash -LiteralPath $artifact.FullName).Hash) {
            throw "Copy verification failed for $target"
        }
        Write-Output "Verified $target"
    }
}
