"""Build zips the way Japanese Windows does (CP932 names, no UTF-8 flag) and extract them."""
import sys, tempfile, zipfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import locale_extractor as le


class SjisInfo(zipfile.ZipInfo):
    def _encodeFilenameFlags(self):
        return self.filename.encode("cp437"), self.flag_bits


def make_sjis_zip(path, names):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in names.items():
            info = SjisInfo("x")
            info.filename = name.encode("cp932").decode("cp437")  # raw bytes, 0x5C kept
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)


NAMES = {
    "表示/ソフト説明.txt": b"hello",
    "日本語フォルダ/能力値.csv": b"1,2",
    "readme.txt": b"ascii",
    "../escape.txt": b"nope",
    "曲名: 何?.mp3": b"x",
}


class T(unittest.TestCase):
    def test_extract(self):
        with tempfile.TemporaryDirectory() as d:
            z = Path(d) / "jp.zip"
            make_sjis_zip(z, NAMES)
            self.assertEqual(le.detect_encoding(z), "cp932")
            out = Path(d) / "out"
            w, e = le.extract(z, out, "auto", log=lambda *_: None)
            self.assertEqual((w, e), (5, 0))
            self.assertEqual((out / "表示" / "ソフト説明.txt").read_bytes(), b"hello")
            self.assertTrue((out / "日本語フォルダ" / "能力値.csv").exists())
            self.assertTrue((out / "escape.txt").exists())          # traversal stripped
            self.assertFalse((Path(d) / "escape.txt").exists())
            self.assertTrue((out / "曲名： 何？.mp3").exists())     # forbidden chars -> full width

    def test_utf8_flagged_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            z = Path(d) / "u.zip"
            with zipfile.ZipFile(z, "w") as zf:
                zf.writestr("한국어/中文.txt", b"x")   # Python sets the UTF-8 flag
            le.extract(z, Path(d) / "o", "cp932", log=lambda *_: None)
            self.assertTrue((Path(d) / "o" / "한국어" / "中文.txt").exists())

    def test_cli_list(self):
        with tempfile.TemporaryDirectory() as d:
            z = Path(d) / "jp.zip"
            make_sjis_zip(z, NAMES)
            self.assertEqual(le.cli(["--list", str(z)]), 0)


if __name__ == "__main__":
    unittest.main()
