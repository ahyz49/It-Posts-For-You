# install_schedule.ps1 - registers the "FBPoster" task in Windows Task Scheduler.
# (This replaces the macOS launchd plist.)
#
# Install / update (re-run after editing $Times; it replaces the old task):
#   powershell -ExecutionPolicy Bypass -File install_schedule.ps1
# Remove:
#   powershell -ExecutionPolicy Bypass -File install_schedule.ps1 -Uninstall
#
# No administrator rights needed. The task runs as you, while you are signed in
# (a locked screen is fine). A slot missed because the PC was asleep or off runs
# once when it is available again; post.py's daily cap and minimum gap stop doubles.

param([switch]$Uninstall)

$TaskName = "FBPoster"

# Posting times, 24-hour local time. 12 posts a day, every 90 minutes 07:00-23:30.
$Times = @(
    "07:00", "08:30", "10:00", "11:30", "13:00", "14:30",
    "16:00", "17:30", "19:00", "20:30", "22:00", "23:30"
)

$ErrorActionPreference = "Stop"
$Dir = $PSScriptRoot

if ($Uninstall) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Task '$TaskName' removed."
    exit 0
}

# --- find Python (python.org install recommended, with "py launcher" ticked)
$Py = $null
foreach ($cmd in @(@("py", "-3"), @("python"))) {
    if (Get-Command $cmd[0] -ErrorAction SilentlyContinue) {
        $exeArgs = @($cmd | Select-Object -Skip 1) + @("-c", "import sys; print(sys.executable)")
        try { $Py = (& $cmd[0] @exeArgs 2>$null | Select-Object -First 1) } catch { $Py = $null }
        if ($Py) { $Py = $Py.Trim(); break }
    }
}
if (-not $Py -or -not (Test-Path $Py)) {
    Write-Error "Python not found. Install Python 3.10+ from https://www.python.org/downloads/windows/ and run this again."
}
& $Py -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
if ($LASTEXITCODE -ne 0) { Write-Error "Python 3.10 or newer is needed (found $Py)." }
if ($Py -like "*WindowsApps*") {
    Write-Warning "This is the Microsoft Store Python. Task Scheduler sometimes cannot start it; if posts never go out, install Python from python.org and re-run this script."
}

# pythonw.exe = same Python without a console window popping up 12 times a day
$Pyw = Join-Path (Split-Path $Py) "pythonw.exe"
if (-not (Test-Path $Pyw)) { $Pyw = $Py }

# --- build the task
$Action = New-ScheduledTaskAction -Execute $Pyw -Argument "`"$Dir\post.py`"" -WorkingDirectory $Dir
$Triggers = $Times | ForEach-Object { New-ScheduledTaskTrigger -Daily -At $_ }
$Settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
$Principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Triggers `
    -Settings $Settings -Principal $Principal -Force `
    -Description "Posts the next quote from $Dir\posts.txt to the Facebook Page." | Out-Null

Write-Host "Task '$TaskName' installed: $($Times.Count) posts a day at $($Times -join ', ')."
Write-Host "Python: $Pyw"
Write-Host "Run now:  Start-ScheduledTask -TaskName $TaskName   (then check post.log)"
