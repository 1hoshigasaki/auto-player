# Private server for the bot, reachable from this PC only. Works on a copy of Auto Player Test.
#   .\server.ps1 setup    install Forge, copy mods, configs and the world, and make a bot instance in Prism
#   .\server.ps1 start    run the server in this window. Type stop to save and quit
#   .\server.ps1 bot      open the bot's game and join
#   .\server.ps1 worker   open the game of a second Auto Player that does tasks for the first. Makes its Prism instance once
#   .\server.ps1 stop     ask the games of the bots and the server to save and quit. Never kills them
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('setup','start','bot','worker','stop')][string] $Action,
    [string] $Instance = (Join-Path $env:APPDATA 'PrismLauncher\instances\GregTech Community Pack Modern'),
    [string] $Prism = (Join-Path $env:LOCALAPPDATA 'Programs\PrismLauncher\prismlauncher.exe'),
    [string] $Bot = 'AutoPlayer',
    [string] $Worker = 'AutoWorker1',
    [int] $WorkerPort = 8789,
    [int] $WorkerMemory = 3072,  # MB. The first game used 1.7 GB of its heap.
    [int] $Port = 25566,
    [switch] $NewWorldCopy
)
$ErrorActionPreference = 'Stop'
$forge = '1.20.1-47.4.10'
$world = 'Auto Player Test'
$server = Join-Path $PSScriptRoot 'runtime\server'
$botInstance = "$Instance Bot"
$workerInstance = "$Instance Worker"
$java = if ($env:JAVA_HOME) { Join-Path $env:JAVA_HOME 'bin\java.exe' } else { 'java' }
$jar = Join-Path $PSScriptRoot 'build\libs\auto-player-0.1.0.jar'
if (@($Bot, $Worker) -notmatch '^[A-Za-z0-9_]{3,16}$') { throw 'Use 3 to 16 letters, digits or underscores for the bot name.' }

function Copy-Bridge([string] $Folder) {
    if (!(Test-Path -LiteralPath $jar)) { throw 'Build the bridge first with update-bridge.ps1.' }
    Copy-Item -LiteralPath $jar -Destination $Folder -Force
}

function Copy-Instance([string] $From, [string] $To, $Wanted) {
    robocopy $From $To /E /XD saves backups logs crash-reports screenshots /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw 'Could not copy the Prism instance.' }
    $config = Join-Path $To 'instance.cfg'
    $lines = [Collections.Generic.List[string]](Get-Content -LiteralPath $config)
    foreach ($key in $Wanted.Keys) {
        $at = $lines.FindIndex([Predicate[string]]{ param($line) $line -like "$key=*" })
        if ($at -ge 0) { $lines[$at] = "$key=$($Wanted[$key])" }
        else { $lines.Insert([int]($lines.Count -gt 0 -and $lines[0] -like '`[*'), "$key=$($Wanted[$key])") }
    }
    [IO.File]::WriteAllLines($config, $lines)
}

if ($Action -eq 'start') {
    if (!(Test-Path -LiteralPath (Join-Path $server 'server.properties'))) { throw 'Run .\server.ps1 setup first.' }
    $eula = Join-Path $server 'eula.txt'
    if (!(Test-Path -LiteralPath $eula) -or !(Select-String -LiteralPath $eula -Pattern '^eula=true' -Quiet)) {
        throw "Read https://aka.ms/MinecraftEULA. If you agree, write eula=true in $eula yourself."
    }
    if (!(Select-String -LiteralPath (Join-Path $server 'server.properties') -Pattern '^server-ip=127\.0\.0\.1\s*$' -Quiet)) {
        throw 'server-ip must be 127.0.0.1. Nothing was started.'
    }
    Copy-Bridge (Join-Path $server 'mods')
    Push-Location -LiteralPath $server
    try { & $java -Xms2G -Xmx6G "-Dautoplayer.bot=$Bot,$Worker" "@libraries/net/minecraftforge/forge/$forge/win_args.txt" nogui }
    finally { Pop-Location }
    return
}
if ($Action -eq 'stop') {
    # The games first, so that they leave the world before the server closes.
    foreach ($part in @(@("The worker's game", (Join-Path $workerInstance 'minecraft'), $WorkerPort), @("The bot's game", (Join-Path $botInstance 'minecraft'), 8788), @('The server', $server, $Port))) {
        $name, $folder, $number = $part
        $id = (Get-NetTCPConnection -State Listen -LocalPort $number -ErrorAction SilentlyContinue | Select-Object -First 1).OwningProcess
        if (!$id) { Write-Output "$name is not running."; continue }
        $request = Join-Path $folder 'stop.request'
        New-Item -ItemType File -Force -Path $request | Out-Null
        $deadline = (Get-Date).AddSeconds(60)
        while ((Get-Process -Id $id -ErrorAction SilentlyContinue) -and (Get-Date) -lt $deadline) { Start-Sleep 1 }
        if (Get-Process -Id $id -ErrorAction SilentlyContinue) {
            Remove-Item -LiteralPath $request -ErrorAction SilentlyContinue
            throw "$name did not close within a minute. Close it by hand. Nothing was forced."
        }
        Write-Output "$name saved and closed."
    }
    return
}
if ($Action -eq 'bot') {
    if (!(Test-Path -LiteralPath $botInstance)) { throw 'Run .\server.ps1 setup first.' }
    if (!(Test-Path -LiteralPath $Prism)) { throw "Prism Launcher is not at $Prism. Pass -Prism with its path." }
    Copy-Bridge (Join-Path $botInstance 'minecraft\mods')
    & $Prism --launch (Split-Path $botInstance -Leaf) --offline $Bot --server "127.0.0.1:$Port"
    Write-Output "Joining as $Bot. When it is in the world, run: python progress.py run --port 8788"
    return
}

if ($Action -eq 'worker') {
    if (!(Test-Path -LiteralPath $botInstance)) { throw 'Run .\server.ps1 setup first.' }
    if (!(Test-Path -LiteralPath $Prism)) { throw "Prism Launcher is not at $Prism. Pass -Prism with its path." }
    if (!(Test-Path -LiteralPath $workerInstance)) { Copy-Instance $botInstance $workerInstance ([ordered]@{
        name = Split-Path $workerInstance -Leaf; OverrideJavaArgs = 'true'; JvmArgs = "-Dautoplayer.port=$WorkerPort"
        OverrideMemory = 'true'; MinMemAlloc = '1024'; MaxMemAlloc = "$WorkerMemory" }) }
    Copy-Bridge (Join-Path $workerInstance 'minecraft\mods')
    & $Prism --launch (Split-Path $workerInstance -Leaf) --offline $Worker --server "127.0.0.1:$Port"
    Write-Output "Joining as $Worker. When it is in the world, run: python progress.py run --port $WorkerPort --worker 1 --wait"
    return
}

# Setup. Reads the normal instance and writes only to runtime\server and the bot instance.
if (Get-Process javaw,java -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -match 'Minecraft|GregTech|Forge' }) {
    throw 'Save and quit Minecraft first, so the world copy is complete.'
}
$source = Join-Path $Instance 'minecraft'
$save = Join-Path $source "saves\$world"
if (!(Test-Path -LiteralPath (Join-Path $save 'level.dat'))) { throw "World not found at $save" }
New-Item -ItemType Directory -Force $server | Out-Null

if (!(Test-Path -LiteralPath (Join-Path $server "libraries\net\minecraftforge\forge\$forge\win_args.txt"))) {
    $installer = Join-Path $server "forge-$forge-installer.jar"
    $url = "https://maven.minecraftforge.net/net/minecraftforge/forge/$forge/forge-$forge-installer.jar"
    Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $installer
    $answer = (Invoke-WebRequest -UseBasicParsing -Uri "$url.sha1").Content
    if ($answer -is [byte[]]) { $answer = [Text.Encoding]::ASCII.GetString($answer) }
    if ((Get-FileHash -Algorithm SHA1 -LiteralPath $installer).Hash -ne $answer.Trim()) { throw 'Forge installer checksum mismatch.' }
    Push-Location -LiteralPath $server
    try { & $java -jar $installer --installServer } finally { Pop-Location }
    if ($LASTEXITCODE) { throw 'Forge server installation failed.' }
}

# The pack marks these as client only.
$clientOnly = '^(Better Tags|Controlling|FpsReducer|InventoryProfilesNext|MouseTweaks|Searchables|ToastControl|YeetusExperimentus|clienttweaks|defaultoptions|embeddium|modelfix|baritone)'
$mods = Join-Path $server 'mods'
New-Item -ItemType Directory -Force $mods | Out-Null
Get-ChildItem -LiteralPath $mods -Filter *.jar | Remove-Item
Get-ChildItem -LiteralPath (Join-Path $source 'mods') -Filter *.jar | Where-Object Name -NotMatch $clientOnly |
    Copy-Item -Destination $mods
Copy-Bridge $mods
foreach ($folder in 'config','defaultconfigs','kubejs') {
    $from = Join-Path $source $folder
    if (Test-Path -LiteralPath $from) { Copy-Item -LiteralPath $from -Destination $server -Recurse -Force }
}

$copy = Join-Path $server $world
if ($NewWorldCopy -and (Test-Path -LiteralPath $copy)) {
    Rename-Item -LiteralPath $copy ("$world before {0}" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
}
if (!(Test-Path -LiteralPath $copy)) {
    Copy-Item -LiteralPath $save -Destination $copy -Recurse
    Remove-Item -LiteralPath (Join-Path $copy 'session.lock') -ErrorAction SilentlyContinue
    python (Join-Path $PSScriptRoot 'server_world.py') $server --world $world --bot $Bot --port $Port
    if ($LASTEXITCODE) {
        Remove-Item -LiteralPath $copy -Recurse
        throw 'Could not prepare the world copy. The original is untouched.'
    }
    $progress = Join-Path $PSScriptRoot 'runtime\progress.json'
    if (Test-Path -LiteralPath $progress) {
        Copy-Item -LiteralPath $progress -Destination (Join-Path $PSScriptRoot 'runtime\server-progress.json') -Force
    }
}

if (!(Test-Path -LiteralPath $botInstance)) {
    Copy-Instance $Instance $botInstance ([ordered]@{ name = Split-Path $botInstance -Leaf; OverrideJavaArgs = 'true'; JvmArgs = '-Dautoplayer.port=8788' })
}
Write-Output "Ready. Read https://aka.ms/MinecraftEULA. If you agree, write eula=true in $(Join-Path $server 'eula.txt')."
Write-Output 'Then run .\server.ps1 start here and .\server.ps1 bot in a second window.'
