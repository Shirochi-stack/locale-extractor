# Locale Extractor

Extracts zip files as if Windows were set to a **Japanese locale**, without changing your system locale.

Zips made on Japanese Windows store file names in Shift-JIS (CP932) and don't say so, so most
extractors turn `表示/ソフト説明.txt` into mojibake like `\Ä/Ã\tgà¾.txt`. Locale Extractor reads
the raw name bytes and decodes them as CP932 (or another locale you pick).

- **Auto** mode: names flagged UTF-8 stay UTF-8; others try strict UTF-8, then Shift-JIS, then CP437.
- Other locales: EUC-JP, GBK, Big5, CP949 (Korean), UTF-8, CP437, or any Python codec on the command line.
- Handles the Shift-JIS `0x5C` trap (表, ソ, 能 … contain a backslash byte) correctly.
- Safe: `..` and absolute paths are stripped; names Windows forbids get full-width characters (`?` → `？`); long paths work.
- Password-protected (ZipCrypto) zips ask for the password; Japanese passwords are encoded as CP932. AES zips are not supported.
- Keeps file dates.

## Right-click menu (like 7-Zip)

```powershell
.\build.ps1
.\install.ps1
```

Right-click any `.zip` → **Locale Extractor (Japanese)** →
*Extract here*, *Extract to "name\"*, or *Open in Locale Extractor…*.

- **Windows 11 top-level menu**: a small shell extension (`shell/`, C++ `IExplorerCommand`) registered
  through a sparse package. Windows only installs signed packages, so `install.ps1` makes a local
  self-signed certificate, signs the package, trusts that one certificate in
  *Local Machine → Trusted People* (one admin prompt) and deletes its private key so nothing else can
  be signed with it. Building it needs Visual Studio C++ Build Tools and the Windows 10/11 SDK.
- **Classic menu** (Windows 10, and *Show more options* on Windows 11): per-user registry entries.
  `.\install.ps1 -Classic` installs only this, with no admin prompt.

Installs to `%LOCALAPPDATA%\Programs\LocaleExtractor`. Remove everything, certificate included,
with `.\uninstall.ps1`. If the new menu doesn't show right away, restart Explorer.

## Window

`python locale_extractor.py [zips…]` — add zips, pick the encoding, preview the decoded names, extract.

## Command line

```powershell
python locale_extractor.py --list archive.zip
python locale_extractor.py --cli archive.zip -o out -e cp932 -p password
```

## Tests

```powershell
python -m unittest discover tests
```
