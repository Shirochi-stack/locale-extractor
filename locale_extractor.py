"""Locale Extractor - unzip archives as if Windows were set to a Japanese locale.

Zip files made on Japanese Windows store file names in Shift-JIS (CP932)
without saying so. Most extractors read those names as CP437 or UTF-8 and
produce mojibake such as "âüâXâg.txt". This tool reads the raw name bytes
and decodes them as CP932 (or another locale you pick), so the names come
out right, without changing the system locale.

Usage:
    GUI:  python locale_extractor.py [archive.zip ...]
    CLI:  python locale_extractor.py --cli archive.zip [-o OUT] [-e auto|cp932|...]
          python locale_extractor.py --list archive.zip
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "Locale Extractor"
VERSION = "1.0.0"

# label -> codec. "auto" tries strict UTF-8 first (some tools write UTF-8 names
# without setting the flag), then Japanese, then the zip default CP437.
ENCODINGS = {
    "Auto (Japanese)": "auto",
    "Japanese - Shift-JIS / CP932": "cp932",
    "Japanese - EUC-JP": "euc_jp",
    "UTF-8": "utf-8",
    "Chinese Simplified - GBK": "gbk",
    "Chinese Traditional - Big5": "big5",
    "Korean - CP949": "cp949",
    "Western - CP437 (zip default)": "cp437",
}
AUTO_CHAIN = ("utf-8", "cp932", "cp437")

UTF8_FLAG = 0x800
ENCRYPTED_FLAG = 0x1

# Characters Windows forbids in names -> the full-width forms Japanese
# Windows users would recognise.
_FORBIDDEN = {
    "<": "＜", ">": "＞", ":": "：", '"': "＂",
    "|": "｜", "?": "？", "*": "＊",
}
_RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\..*)?$", re.I)


# --------------------------------------------------------------------------- #
# Core
# --------------------------------------------------------------------------- #

def raw_name_bytes(info: zipfile.ZipInfo) -> bytes | None:
    """The name exactly as stored, or None when the archive marks it UTF-8."""
    if info.flag_bits & UTF8_FLAG:
        return None
    # zipfile decoded the bytes as CP437 (lossless). orig_filename keeps any
    # 0x5C bytes, which are the second half of many Shift-JIS characters
    # (表, ソ, 能 ...) and must not be treated as path separators yet.
    return info.orig_filename.encode("cp437")


def decode_name(info: zipfile.ZipInfo, encoding: str) -> tuple[str, str]:
    """Return (decoded name, codec actually used)."""
    raw = raw_name_bytes(info)
    if raw is None:
        return info.filename, "utf-8 (flagged)"
    chain = AUTO_CHAIN if encoding == "auto" else (encoding, "cp437")
    for codec in chain:
        try:
            return raw.decode(codec), codec
        except UnicodeDecodeError:
            continue
    return raw.decode(encoding if encoding != "auto" else "cp932", "replace"), "lossy"


def safe_relpath(name: str) -> Path | None:
    """Turn an archive name into a safe relative Windows path (no traversal)."""
    name = name.replace("\\", "/")
    parts = []
    for part in name.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if parts:
                parts.pop()
            continue
        part = "".join(_FORBIDDEN.get(c, "_" if ord(c) < 32 else c) for c in part)
        part = part.rstrip(" .") or "_"
        if _RESERVED.match(part):
            part = "_" + part
        parts.append(part)
    # Drop a drive letter such as "C:" (already turned into "C：").
    return Path(*parts) if parts else None


def long_path(p: Path) -> str:
    """Prefix with \\\\?\\ on Windows so paths over 260 chars still work."""
    s = str(p.resolve())
    if os.name == "nt" and not s.startswith("\\\\?\\"):
        s = "\\\\?\\UNC\\" + s[2:] if s.startswith("\\\\") else "\\\\?\\" + s
    return s


@dataclass
class Entry:
    info: zipfile.ZipInfo
    name: str
    codec: str
    path: Path | None

    @property
    def is_dir(self) -> bool:
        return self.info.is_dir() or self.name.endswith(("/", "\\"))


def read_entries(zf: zipfile.ZipFile, encoding: str) -> list[Entry]:
    out = []
    for info in zf.infolist():
        name, codec = decode_name(info, encoding)
        out.append(Entry(info, name, codec, safe_relpath(name)))
    return out


def detect_encoding(zip_path: str | Path) -> str:
    """Best guess for a whole archive: the codec 'auto' used most."""
    with zipfile.ZipFile(zip_path) as zf:
        counts: dict[str, int] = {}
        for e in read_entries(zf, "auto"):
            raw = raw_name_bytes(e.info)
            if raw is None or raw.isascii():
                continue
            counts[e.codec] = counts.get(e.codec, 0) + 1
    if not counts:
        return "ascii / utf-8"
    return max(counts, key=counts.get)


def default_output_dir(zip_path: str | Path) -> Path:
    p = Path(zip_path)
    return p.with_name(p.stem)


def encode_password(pw: str | None, encoding: str) -> bytes | None:
    if not pw:
        return None
    codec = "cp932" if encoding in ("auto", "cp437") else encoding
    try:
        return pw.encode(codec)
    except UnicodeEncodeError:
        return pw.encode("utf-8")


class NeedPassword(Exception):
    pass


def extract(zip_path, out_dir=None, encoding="auto", password=None,
            overwrite=True, progress=None, log=print) -> tuple[int, int]:
    """Extract an archive. Returns (files written, errors).

    progress(done, total, name) is called per entry when given.
    Raises NeedPassword when an entry is encrypted and no/wrong password.
    """
    out_dir = Path(out_dir) if out_dir else default_output_dir(zip_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    pwd = encode_password(password, encoding)
    written = errors = 0
    with zipfile.ZipFile(zip_path) as zf:
        entries = read_entries(zf, encoding)
        if pwd is None and any(e.info.flag_bits & ENCRYPTED_FLAG for e in entries):
            raise NeedPassword(str(zip_path))
        total = len(entries)
        for i, e in enumerate(entries, 1):
            if progress:
                progress(i, total, e.name)
            if e.path is None:
                continue
            target = out_dir / e.path
            try:
                if e.is_dir:
                    os.makedirs(long_path(target), exist_ok=True)
                    continue
                os.makedirs(long_path(target.parent), exist_ok=True)
                if target.exists() and not overwrite:
                    log(f"skip (exists): {e.path}")
                    continue
                with zf.open(e.info, pwd=pwd) as src, open(long_path(target), "wb") as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
                try:
                    ts = time.mktime(e.info.date_time + (0, 0, -1))
                    os.utime(long_path(target), (ts, ts))
                except (OverflowError, ValueError, OSError):
                    pass
                written += 1
            except RuntimeError as ex:  # zipfile: bad password / encrypted
                if "password" in str(ex).lower():
                    raise NeedPassword(str(zip_path)) from ex
                errors += 1
                log(f"ERROR {e.name}: {ex}")
            except NotImplementedError as ex:
                errors += 1
                log(f"ERROR {e.name}: {ex} (AES-encrypted zips are not supported; use 7-Zip)")
            except (OSError, zipfile.BadZipFile, EOFError) as ex:
                errors += 1
                log(f"ERROR {e.name}: {ex}")
    return written, errors


# --------------------------------------------------------------------------- #
# Command line
# --------------------------------------------------------------------------- #

def cli(argv: list[str]) -> int:
    codecs = sorted(set(ENCODINGS.values()))
    ap = argparse.ArgumentParser(
        prog="locale_extractor",
        description="Extract zip files reading names as Japanese (CP932) or another locale.")
    ap.add_argument("--cli", action="store_true", help="run without the window")
    ap.add_argument("archives", nargs="+", help="zip files")
    ap.add_argument("-o", "--out", help="output folder (default: next to each zip)")
    ap.add_argument("-e", "--encoding", default="auto",
                    help=f"name encoding: {', '.join(codecs)} or any Python codec (default auto)")
    ap.add_argument("-p", "--password", help="password for encrypted zips")
    ap.add_argument("-l", "--list", action="store_true", help="only list decoded names")
    ap.add_argument("-n", "--no-overwrite", action="store_true", help="keep existing files")
    args = ap.parse_args(argv)

    if sys.stdout is None:  # windowed exe has no console
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    rc = 0
    for arc in args.archives:
        try:
            if args.list:
                print(f"== {arc}  (detected: {detect_encoding(arc)})")
                with zipfile.ZipFile(arc) as zf:
                    for e in read_entries(zf, args.encoding):
                        print(f"{e.info.file_size:>12}  {e.name}")
                continue
            out = Path(args.out) / Path(arc).stem if args.out and len(args.archives) > 1 \
                else (args.out or default_output_dir(arc))
            w, err = extract(arc, out, args.encoding, args.password,
                             overwrite=not args.no_overwrite)
            print(f"{arc} -> {out}: {w} files, {err} errors")
            rc |= bool(err)
        except NeedPassword:
            print(f"{arc}: encrypted - give the password with -p", file=sys.stderr)
            rc = 2
        except (OSError, zipfile.BadZipFile) as ex:
            print(f"{arc}: {ex}", file=sys.stderr)
            rc = 1
    return rc


# --------------------------------------------------------------------------- #
# Window
# --------------------------------------------------------------------------- #

def gui(initial: list[str]) -> None:
    import threading
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk

    root = tk.Tk()
    set_icon(root)
    root.title(f"{APP_NAME} {VERSION}")
    root.geometry("860x600")
    root.minsize(640, 420)
    try:
        root.tk.call("tk", "scaling", root.winfo_fpixels("1i") / 72)
    except tk.TclError:
        pass

    archives: list[str] = []
    enc_var = tk.StringVar(value="Auto (Japanese)")
    out_var = tk.StringVar(value="")
    overwrite_var = tk.BooleanVar(value=True)
    status_var = tk.StringVar(value="Add zip files to begin.")

    # --- top: archives ---------------------------------------------------- #
    top = ttk.Frame(root, padding=8)
    top.pack(fill="x")
    ttk.Label(top, text="Archives").grid(row=0, column=0, sticky="w")
    arc_list = tk.Listbox(top, height=4, activestyle="none")
    arc_list.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(2, 6))
    top.columnconfigure(0, weight=1)

    def add_archives(paths):
        for p in paths:
            p = str(Path(p))
            if p not in archives and Path(p).is_file():
                archives.append(p)
                arc_list.insert("end", p)
        if archives and arc_list.curselection() == ():
            arc_list.selection_set(0)
        refresh_preview()

    def browse_archives():
        add_archives(filedialog.askopenfilenames(
            title="Choose zip files", filetypes=[("Zip archives", "*.zip"), ("All files", "*.*")]))

    def remove_selected():
        for i in reversed(arc_list.curselection()):
            arc_list.delete(i)
            archives.pop(i)
        refresh_preview()

    btns = ttk.Frame(top)
    btns.grid(row=2, column=0, columnspan=4, sticky="w")
    ttk.Button(btns, text="Add zip…", command=browse_archives).pack(side="left")
    ttk.Button(btns, text="Remove", command=remove_selected).pack(side="left", padx=4)

    # --- options ---------------------------------------------------------- #
    opts = ttk.Frame(root, padding=(8, 0))
    opts.pack(fill="x")
    ttk.Label(opts, text="Name encoding").grid(row=0, column=0, sticky="w")
    enc_box = ttk.Combobox(opts, textvariable=enc_var, values=list(ENCODINGS),
                           state="readonly", width=32)
    enc_box.grid(row=0, column=1, sticky="w", padx=6)
    detected = ttk.Label(opts, text="", foreground="#666")
    detected.grid(row=0, column=2, sticky="w")

    ttk.Label(opts, text="Extract to").grid(row=1, column=0, sticky="w", pady=6)
    out_entry = ttk.Entry(opts, textvariable=out_var)
    out_entry.grid(row=1, column=1, columnspan=2, sticky="ew", padx=6)
    opts.columnconfigure(2, weight=1)

    def browse_out():
        d = filedialog.askdirectory(title="Extract to")
        if d:
            out_var.set(d)

    ttk.Button(opts, text="Browse…", command=browse_out).grid(row=1, column=3)
    ttk.Label(opts, text="(empty = a folder named after each zip, next to it)",
              foreground="#666").grid(row=2, column=1, columnspan=3, sticky="w", padx=6)
    ttk.Checkbutton(opts, text="Overwrite existing files", variable=overwrite_var) \
        .grid(row=3, column=1, sticky="w", padx=6, pady=(4, 0))

    # --- preview ---------------------------------------------------------- #
    mid = ttk.Frame(root, padding=8)
    mid.pack(fill="both", expand=True)
    tree = ttk.Treeview(mid, columns=("size", "codec"), show="tree headings")
    tree.heading("#0", text="Name (as it will be extracted)")
    tree.heading("size", text="Size")
    tree.heading("codec", text="Decoded as")
    tree.column("#0", width=520)
    tree.column("size", width=100, anchor="e")
    tree.column("codec", width=120)
    sb = ttk.Scrollbar(mid, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    tree.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")

    def refresh_preview(*_):
        tree.delete(*tree.get_children())
        sel = arc_list.curselection()
        if not sel:
            detected.config(text="")
            return
        path = archives[sel[0]]
        enc = ENCODINGS[enc_var.get()]
        try:
            detected.config(text=f"detected: {detect_encoding(path)}")
            with zipfile.ZipFile(path) as zf:
                entries = read_entries(zf, enc)
        except (OSError, zipfile.BadZipFile) as ex:
            detected.config(text=f"cannot read: {ex}")
            return
        nodes: dict[str, str] = {"": ""}
        for e in entries:
            if e.path is None:
                continue
            parts = e.path.parts
            for depth in range(1, len(parts)):
                key = "/".join(parts[:depth])
                if key not in nodes:
                    nodes[key] = tree.insert(nodes["/".join(parts[:depth - 1])], "end",
                                             text=parts[depth - 1] + "/", open=depth == 1)
            key = "/".join(parts)
            parent = nodes["/".join(parts[:-1])]
            if e.is_dir:
                if key not in nodes:
                    nodes[key] = tree.insert(parent, "end", text=parts[-1] + "/", open=False)
            else:
                lock = " 🔒" if e.info.flag_bits & ENCRYPTED_FLAG else ""
                tree.insert(parent, "end", text=parts[-1] + lock,
                            values=(f"{e.info.file_size:,}", e.codec))
        status_var.set(f"{len(entries)} entries in {Path(path).name}")

    arc_list.bind("<<ListboxSelect>>", refresh_preview)
    enc_box.bind("<<ComboboxSelected>>", refresh_preview)

    # --- bottom ----------------------------------------------------------- #
    bot = ttk.Frame(root, padding=8)
    bot.pack(fill="x")
    bar = ttk.Progressbar(bot, mode="determinate")
    bar.pack(fill="x")
    row = ttk.Frame(bot)
    row.pack(fill="x", pady=(6, 0))
    ttk.Label(row, textvariable=status_var).pack(side="left", fill="x", expand=True)
    go = ttk.Button(row, text="Extract")
    go.pack(side="right")

    def run_all():
        if not archives:
            messagebox.showinfo(APP_NAME, "Add at least one zip file.")
            return
        enc = ENCODINGS[enc_var.get()]
        base_out = out_var.get().strip()
        jobs = []
        for a in archives:
            if not base_out:
                out = default_output_dir(a)
            elif len(archives) > 1:
                out = Path(base_out) / Path(a).stem
            else:
                out = Path(base_out)
            jobs.append((a, out))
        go.state(["disabled"])
        errors_log: list[str] = []

        def worker():
            total_w = total_e = 0
            for a, out in jobs:
                pw = None
                while True:
                    try:
                        w, e = extract(
                            a, out, enc, pw, overwrite=overwrite_var.get(),
                            progress=lambda d, t, n, a=a: root.after(
                                0, lambda: (bar.configure(maximum=t, value=d),
                                            status_var.set(f"{Path(a).name}: {n}"))),
                            log=errors_log.append)
                        total_w += w
                        total_e += e
                        break
                    except NeedPassword:
                        box = {}
                        ev = threading.Event()

                        def ask(a=a, msg="Password" if pw is None else "Wrong password, try again"):
                            box["pw"] = simpledialog.askstring(
                                APP_NAME, f"{msg} for\n{Path(a).name}:", show="*", parent=root)
                            ev.set()
                        root.after(0, ask)
                        ev.wait()
                        pw = box.get("pw")
                        if not pw:
                            errors_log.append(f"{a}: skipped (no password)")
                            total_e += 1
                            break
                    except (OSError, zipfile.BadZipFile) as ex:
                        errors_log.append(f"{a}: {ex}")
                        total_e += 1
                        break
            root.after(0, lambda: finish(total_w, total_e))

        def finish(w, e):
            go.state(["!disabled"])
            status_var.set(f"Done: {w} files extracted, {e} errors.")
            if errors_log:
                messagebox.showwarning(APP_NAME, "\n".join(errors_log[:30]) +
                                       ("\n…" if len(errors_log) > 30 else ""))
            if len(jobs) == 1 and os.name == "nt" and Path(jobs[0][1]).exists():
                os.startfile(jobs[0][1])

        threading.Thread(target=worker, daemon=True).start()

    go.configure(command=run_all)
    add_archives(initial)
    root.mainloop()


def resource(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / name


def set_icon(win) -> None:
    ico = resource("halgakos.ico")
    if ico.exists():
        try:
            win.iconbitmap(default=str(ico))
        except Exception:
            pass


def quick(paths: list[str], mode: str, encoding: str = "auto") -> int:
    """Explorer right-click: extract with a small progress window, no questions.

    mode "here"   -> into the zip's own folder (like 7-Zip "Extract Here")
    mode "folder" -> into a folder named after the zip (7-Zip "Extract to name\\")
    """
    import threading
    import tkinter as tk
    from tkinter import messagebox, simpledialog, ttk

    root = tk.Tk()
    set_icon(root)
    root.title(APP_NAME)
    root.geometry("460x110")
    root.resizable(False, False)
    root.attributes("-topmost", True)
    label = ttk.Label(root, text="Starting…", width=60)
    label.pack(padx=12, pady=(14, 6), anchor="w")
    bar = ttk.Progressbar(root, mode="determinate", length=436)
    bar.pack(padx=12)
    problems: list[str] = []
    done_dirs: list[Path] = []

    def ui(fn):
        root.after(0, fn)

    def ask_password(arc, again):
        box, ev = {}, threading.Event()

        def ask():
            box["pw"] = simpledialog.askstring(
                APP_NAME, ("Wrong password, try again" if again else "Password") +
                f" for\n{Path(arc).name}:", show="*", parent=root)
            ev.set()
        ui(ask)
        ev.wait()
        return box.get("pw")

    def worker():
        for arc in paths:
            out = Path(arc).parent if mode == "here" else default_output_dir(arc)
            pw = None
            while True:
                try:
                    extract(arc, out, encoding, pw,
                            progress=lambda d, t, n, a=arc: ui(lambda: (
                                bar.configure(maximum=t, value=d),
                                label.config(text=f"{Path(a).name}: {n}"[:90]))),
                            log=problems.append)
                    done_dirs.append(out)
                    break
                except NeedPassword:
                    pw = ask_password(arc, pw is not None)
                    if not pw:
                        problems.append(f"{Path(arc).name}: skipped (no password)")
                        break
                except (OSError, zipfile.BadZipFile) as ex:
                    problems.append(f"{Path(arc).name}: {ex}")
                    break
        ui(finish)

    def finish():
        root.withdraw()
        if problems:
            messagebox.showwarning(APP_NAME, "\n".join(problems[:30]) +
                                   ("\n…" if len(problems) > 30 else ""), parent=root)
        if mode == "folder" and len(done_dirs) == 1 and os.name == "nt":
            os.startfile(done_dirs[0])
        root.destroy()

    threading.Thread(target=worker, daemon=True).start()
    root.mainloop()
    return 1 if problems else 0


def main() -> int:
    argv = sys.argv[1:]
    if argv and argv[0] in ("--here", "--to-folder"):
        return quick(argv[1:], "here" if argv[0] == "--here" else "folder")
    if any(a.startswith("-") for a in argv):
        return cli([a for a in argv])
    gui(argv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
