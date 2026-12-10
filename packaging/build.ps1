# Builds the app and its installer on Windows (GitHub Actions runs this; it also works on a PC
# with Python 3.12+ and Inno Setup 6):
#   python -m pip install . pyinstaller
#   powershell -ExecutionPolicy Bypass -File packaging\build.ps1
# Results: dist\ITPostsForYou\ (the app) and dist\ITPostsForYou-Setup-<version>.exe
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

$version = (python -c "import itposts; print(itposts.__version__)").Trim()
Write-Host "Building IT Posts For You $version"
New-Item -ItemType Directory -Force build | Out-Null

python -m itposts.notices build\THIRD-PARTY-NOTICES.txt
if ($LASTEXITCODE -ne 0) { throw "notices failed" }
Write-Host "Bundled packages:"
python -c "from itposts import notices; print('\n'.join('  ' + d.metadata['Name'] + ' ' + d.version for d in notices.bundled()))"
python -m PyInstaller packaging\itposts.spec --noconfirm --clean
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$exe = "dist\ITPostsForYou\ITPostsForYou.exe"
if (-not (Test-Path "dist\ITPostsForYou\_internal\THIRD-PARTY-NOTICES.txt")) { throw "notices missing from the build" }
$p = Start-Process $exe -ArgumentList "--self-test", "--report", "build\selftest.txt" -Wait -PassThru
Get-Content build\selftest.txt
if ($p.ExitCode -ne 0) { throw "the built app's self-test failed" }
$size = (Get-ChildItem dist\ITPostsForYou -Recurse | Measure-Object Length -Sum).Sum / 1MB
Write-Host ("App folder: {0:N0} MB" -f $size)

$iscc = Get-Command iscc -ErrorAction SilentlyContinue
$iscc = if ($iscc) { $iscc.Source } else { "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" }
if (-not (Test-Path $iscc)) { throw "Inno Setup 6 (ISCC.exe) not found" }
& $iscc "/DVersion=$version" packaging\installer.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
$setup = Get-Item "dist\ITPostsForYou-Setup-$version.exe"
Write-Host ("Installer: {0} ({1:N0} MB)" -f $setup.Name, ($setup.Length / 1MB))
