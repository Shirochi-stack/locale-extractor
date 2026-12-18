# Builds dist\LocaleExtractor.exe (one file, no console, Halgakos icon).
Set-Location $PSScriptRoot
python -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name LocaleExtractor --icon halgakos.ico `
    --add-data "halgakos.ico;." locale_extractor.py
