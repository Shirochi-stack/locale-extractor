# Adds a "Locale Extractor" submenu to the right-click menu of .zip files,
# like 7-Zip's. Per-user: no admin rights needed. Run uninstall.ps1 to remove.
#   powershell -ExecutionPolicy Bypass -File install.ps1
param([switch]$Uninstall)
$ErrorActionPreference = 'Stop'

$dest = Join-Path $env:LOCALAPPDATA 'Programs\LocaleExtractor'
$exe  = Join-Path $dest 'LocaleExtractor.exe'
$ico  = Join-Path $dest 'halgakos.ico'
$key  = 'HKCU:\Software\Classes\SystemFileAssociations\.zip\shell\LocaleExtractor'

if ($Uninstall) {
    if (Test-Path $key) { Remove-Item $key -Recurse -Force }
    if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
    Write-Host 'Locale Extractor removed from the context menu.'
    return
}

$built = Join-Path $PSScriptRoot 'dist\LocaleExtractor.exe'
if (-not (Test-Path $built)) { throw "Build first: $built is missing (run build.ps1)." }
New-Item -ItemType Directory -Force $dest | Out-Null
Copy-Item $built $exe -Force
Copy-Item (Join-Path $PSScriptRoot 'halgakos.ico') $ico -Force

function Set-Verb($sub, $text, $flags) {
    $k = "$key\shell\$sub"
    New-Item -Path "$k\command" -Force | Out-Null
    Set-ItemProperty $k -Name 'MUIVerb' -Value $text
    Set-ItemProperty $k -Name 'Icon' -Value $ico
    Set-ItemProperty "$k\command" -Name '(default)' -Value "`"$exe`" $flags `"%1`""
}

if (Test-Path $key) { Remove-Item $key -Recurse -Force }
New-Item -Path $key -Force | Out-Null
Set-ItemProperty $key -Name 'MUIVerb' -Value 'Locale Extractor (Japanese)'
Set-ItemProperty $key -Name 'Icon' -Value $ico
Set-ItemProperty $key -Name 'SubCommands' -Value ''
Set-Verb '1here'   'Extract here (Japanese)'          '--here'
Set-Verb '2folder' 'Extract to "name\" (Japanese)'    '--to-folder'
Set-Verb '3open'   'Open in Locale Extractor...'       ''

Write-Host "Installed to $dest"
Write-Host 'Right-click a .zip -> Locale Extractor (Japanese). On Windows 11 it is under "Show more options".'
