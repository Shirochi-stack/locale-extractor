# Builds:
#   dist\LocaleExtractor.exe          one-file program, no console, Halgakos icon
#   dist\LocaleExtractorMenu.dll      Windows 11 top-level menu handler (needs VS C++ Build Tools)
#   dist\LocaleExtractorMenu.msix     sparse package for it, unsigned (install.ps1 signs it)
Set-Location $PSScriptRoot
$ErrorActionPreference = 'Stop'

python -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name LocaleExtractor --icon halgakos.ico `
    --add-data "halgakos.ico;." locale_extractor.py
if ($LASTEXITCODE) { throw 'PyInstaller failed' }

# --- Windows 11 menu handler ------------------------------------------------
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$vs = if (Test-Path $vswhere) { & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath }
$makeappx = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\10.*\x64\makeappx.exe" -ErrorAction SilentlyContinue |
            Sort-Object FullName | Select-Object -Last 1
if (-not $vs -or -not $makeappx) {
    Write-Warning 'VS C++ Build Tools or Windows SDK not found: skipping the Windows 11 top-level menu (classic menu still works).'
    return
}

$obj = Join-Path $PSScriptRoot 'build\shell'
New-Item -ItemType Directory -Force $obj | Out-Null
$vcvars = Join-Path $vs 'VC\Auxiliary\Build\vcvars64.bat'
$src = Join-Path $PSScriptRoot 'shell\LocaleExtractorMenu.cpp'
$def = Join-Path $PSScriptRoot 'shell\LocaleExtractorMenu.def'
$dll = Join-Path $PSScriptRoot 'dist\LocaleExtractorMenu.dll'
cmd /c "`"$vcvars`" >nul && cl /nologo /O2 /EHsc /MT /W4 /DUNICODE /D_UNICODE /LD `"$src`" /Fo`"$obj\\`" /Fe`"$dll`" /link /DEF:`"$def`" shell32.lib shlwapi.lib ole32.lib"
if ($LASTEXITCODE) { throw 'DLL build failed' }
Remove-Item (Join-Path $PSScriptRoot 'dist\LocaleExtractorMenu.exp'), (Join-Path $PSScriptRoot 'dist\LocaleExtractorMenu.lib') -ErrorAction SilentlyContinue

$pkg = Join-Path $obj 'pkg'
Remove-Item $pkg -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force "$pkg\Assets" | Out-Null
Copy-Item shell\AppxManifest.xml $pkg
Copy-Item shell\Assets\logo.png "$pkg\Assets"
& $makeappx.FullName pack /o /nv /d $pkg /p (Join-Path $PSScriptRoot 'dist\LocaleExtractorMenu.msix') | Out-Null
if ($LASTEXITCODE) { throw 'makeappx failed' }
Write-Host 'Built dist\LocaleExtractor.exe, dist\LocaleExtractorMenu.dll, dist\LocaleExtractorMenu.msix'
