# Adds "Locale Extractor (Japanese)" to the right-click menu of .zip files, like 7-Zip:
#   - classic menu (Windows 10, and "Show more options" on Windows 11): registry, per-user
#   - Windows 11 top-level menu: a sparse package holding a small shell extension.
#     Windows only installs signed packages, so the first install makes a local
#     self-signed certificate, signs the package, trusts that one certificate
#     (Local Machine > Trusted People, one admin prompt) and deletes its private
#     key, so nothing else can ever be signed with it.
#
#   powershell -ExecutionPolicy Bypass -File install.ps1            install / update
#   powershell -ExecutionPolicy Bypass -File install.ps1 -Classic   classic menu only
#   powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall
param([switch]$Uninstall, [switch]$Classic)
$ErrorActionPreference = 'Stop'

$dest    = Join-Path $env:LOCALAPPDATA 'Programs\LocaleExtractor'
$exe     = Join-Path $dest 'LocaleExtractor.exe'
$ico     = Join-Path $dest 'halgakos.ico'
$key     = 'HKCU:\Software\Classes\SystemFileAssociations\.zip\shell\LocaleExtractor'
$pkgName = 'LocaleExtractor.ContextMenu'
$subject = 'CN=LocaleExtractorLocal'

function Remove-MenuPackage {
    Get-AppxPackage -Name $pkgName | Remove-AppxPackage
}

if ($Uninstall) {
    Remove-MenuPackage
    if (Test-Path $key) { Remove-Item $key -Recurse -Force }
    if (Test-Path $dest) { Remove-Item $dest -Recurse -Force -ErrorAction SilentlyContinue }
    $trusted = Get-ChildItem Cert:\LocalMachine\TrustedPeople | Where-Object Subject -eq $subject
    if ($trusted) {
        Write-Host 'Removing the trusted certificate (admin prompt)...'
        $cmd = "Get-ChildItem Cert:\LocalMachine\TrustedPeople | Where-Object Subject -eq '$subject' | Remove-Item"
        Start-Process powershell -Verb RunAs -Wait -ArgumentList '-NoProfile', '-Command', $cmd
    }
    Write-Host 'Locale Extractor removed.'
    return
}

$dist = Join-Path $PSScriptRoot 'dist'
if (-not (Test-Path "$dist\LocaleExtractor.exe")) { throw "Build first: run build.ps1." }
$modern = -not $Classic -and (Test-Path "$dist\LocaleExtractorMenu.msix") -and
          [Environment]::OSVersion.Version.Build -ge 22000

# The shell extension DLL is loaded by Explorer; unregister before replacing it.
if ($modern) { Remove-MenuPackage }
New-Item -ItemType Directory -Force $dest | Out-Null
Copy-Item "$dist\LocaleExtractor.exe" $exe -Force
Copy-Item (Join-Path $PSScriptRoot 'halgakos.ico') $ico -Force

# --- classic menu ------------------------------------------------------------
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
Write-Host "Installed to $dest (classic menu)"

if (-not $modern) { return }

# --- Windows 11 top-level menu -----------------------------------------------
Copy-Item "$dist\LocaleExtractorMenu.dll" $dest -Force
$signtool = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\10.*\x64\signtool.exe" -ErrorAction SilentlyContinue |
            Sort-Object FullName | Select-Object -Last 1
if (-not $signtool) { Write-Warning 'Windows SDK signtool not found: Windows 11 top-level menu skipped.'; return }

$work = Join-Path $env:TEMP 'LocaleExtractorSign'
New-Item -ItemType Directory -Force $work | Out-Null
$msix = Join-Path $work 'LocaleExtractorMenu.msix'
Copy-Item "$dist\LocaleExtractorMenu.msix" $msix -Force

$pfx = Join-Path $work 'sign.pfx'
$cer = Join-Path $work 'sign.cer'
$pfxPass = ConvertTo-SecureString ([guid]::NewGuid().ToString()) -AsPlainText -Force
# A fresh certificate each time; its key never leaves this run.
$cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject $subject `
        -KeyUsage DigitalSignature -CertStoreLocation Cert:\CurrentUser\My `
        -TextExtension @('2.5.29.19={text}') -NotAfter (Get-Date).AddYears(20)
try {
    Export-PfxCertificate -Cert $cert -FilePath $pfx -Password $pfxPass | Out-Null
    Export-Certificate -Cert $cert -FilePath $cer | Out-Null
    $plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
             [Runtime.InteropServices.Marshal]::SecureStringToBSTR($pfxPass))
    & $signtool.FullName sign /q /fd SHA256 /f $pfx /p $plain $msix
    if ($LASTEXITCODE) { throw 'signtool failed' }
} finally {
    Remove-Item "Cert:\CurrentUser\My\$($cert.Thumbprint)" -DeleteKey -ErrorAction SilentlyContinue
    Remove-Item $pfx -ErrorAction SilentlyContinue
}

Write-Host 'Trusting the package certificate (admin prompt)...'
$cmd = "Get-ChildItem Cert:\LocalMachine\TrustedPeople | Where-Object Subject -eq '$subject' | Remove-Item; " +
       "Import-Certificate -FilePath '$cer' -CertStoreLocation Cert:\LocalMachine\TrustedPeople | Out-Null"
$p = Start-Process powershell -Verb RunAs -Wait -PassThru -ArgumentList '-NoProfile', '-Command', $cmd
if ($p.ExitCode) { throw 'Could not trust the certificate; Windows 11 top-level menu not installed.' }

Add-AppxPackage -Path $msix -ExternalLocation $dest
Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
Write-Host 'Windows 11 top-level menu installed. If it does not show yet, restart Explorer or sign out and in.'
