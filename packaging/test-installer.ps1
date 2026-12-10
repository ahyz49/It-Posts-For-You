# Installs the Setup.exe silently, checks the installed app, updates over it while it runs, then
# uninstalls with "delete my data" and checks that nothing is left. GitHub Actions runs this after
# build.ps1. Don't run it on your own PC: it uninstalls the app and deletes its data at the end.
param([Parameter(Mandatory = $true)][string]$Setup)
$ErrorActionPreference = "Stop"
$dir = Join-Path $env:LOCALAPPDATA "Programs\IT Posts For You"
$exe = Join-Path $dir "ITPostsForYou.exe"
$data = Join-Path $env:LOCALAPPDATA "ITPostsForYou"
$run = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
function Check($ok, $what) { if (-not $ok) { throw "FAILED: $what" } ; Write-Host "ok    $what" }
function RunEntry { (Get-ItemProperty $run -ErrorAction SilentlyContinue)."IT Posts For You" }
function Install($log) {
    $p = Start-Process $Setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/LOG=$log" -Wait -PassThru
    Check ($p.ExitCode -eq 0) "Setup finished (exit code $($p.ExitCode))"
}

Install "build\install.log"
Check (Test-Path $exe) "installed to $dir"
Check (Test-Path (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\IT Posts For You.lnk")) "Start-menu shortcut"
$p = Start-Process $exe -ArgumentList "--self-test", "--report", "build\installed-selftest.txt" -Wait -PassThru
Get-Content build\installed-selftest.txt
Check ($p.ExitCode -eq 0) "the installed app's self-test"
Check ((RunEntry) -eq "`"$exe`" --background") "starts with Windows: $(RunEntry)"

# an update while the app is running: Setup closes it first
$app = Start-Process $exe -ArgumentList "--background" -PassThru
Start-Sleep -Seconds 10
Check (-not $app.HasExited) "the app is running"
Install "build\update.log"
Check ($app.WaitForExit(5000)) "the update closed the running app"
Check ((RunEntry) -eq "`"$exe`" --background") "the update kept the start-with-Windows entry"
Check (Test-Path $data) "the app's data folder exists"

# uninstall, deleting the data too
$uninstaller = Join-Path $dir "unins000.exe"
Start-Process $uninstaller -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/DeleteData=yes" -Wait
$deadline = (Get-Date).AddSeconds(120)    # the uninstaller finishes from a copy of itself
while ((Test-Path $exe) -and (Get-Date) -lt $deadline) { Start-Sleep -Seconds 2 }
Start-Sleep -Seconds 3
Check (-not (Test-Path $exe)) "uninstalled: the program is gone"
Check (-not (Test-Path (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\IT Posts For You.lnk"))) "shortcut removed"
Check ($null -eq (RunEntry)) "start-with-Windows entry removed"
Check (-not (Test-Path $data)) "data deleted (asked for with /DeleteData=yes)"
Write-Host "Installer test passed."
