"""Tests for optional CodeWalker conversion. The real conversion test runs only
when a CodeWalker install is found (or MLO_STUDIO_CODEWALKER points at one)."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mlo_studio import cwconvert  # noqa: E402
from mlo_studio.model import example_project  # noqa: E402
from mlo_studio.packager import build_resource, CONVERTED_PREFIX  # noqa: E402
from mlo_studio.validate import scan_resource, ERROR  # noqa: E402


def fake_codewalker(parent, name="CodeWalker30_dev48"):
    folder = os.path.join(parent, name)
    os.makedirs(folder)
    open(os.path.join(folder, cwconvert.DLL), "wb").close()
    return folder


class Settings(unittest.TestCase):
    def test_roundtrip_and_defaults(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"APPDATA": d}):
            self.assertEqual(cwconvert.load_settings(), {})
            cwconvert.save_settings({"codewalker_folder": "x", "auto_convert": False})
            self.assertEqual(cwconvert.load_settings(),
                             {"codewalker_folder": "x", "auto_convert": False})
            with open(cwconvert.settings_path(), "w") as fh:
                fh.write("not json")
            self.assertEqual(cwconvert.load_settings(), {})

    def test_configured_folder(self):
        with tempfile.TemporaryDirectory() as d:
            cw = fake_codewalker(d)
            self.assertEqual(cwconvert.configured_folder({"codewalker_folder": cw}), cw)
            self.assertIsNone(cwconvert.configured_folder(
                {"codewalker_folder": cw, "auto_convert": False}))
            self.assertIsNone(cwconvert.configured_folder({"codewalker_folder": d}))
            self.assertIsNone(cwconvert.configured_folder({}))


class Discovery(unittest.TestCase):
    def test_finds_nested_codewalker(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "Other", "CodeWalker_old"))  # no dll: ignored
            cw = fake_codewalker(os.path.join(d, "Tools"))
            self.assertEqual(cwconvert.find_codewalker([d]), cw)

    def test_not_found(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(cwconvert.find_codewalker([d]))


class BuildFallback(unittest.TestCase):
    def test_failed_conversion_leaves_manual_steps(self):
        with tempfile.TemporaryDirectory() as d:
            root, log = build_resource(example_project(), d, os.path.join(d, "nowhere"))
            self.assertTrue(any("CONVERSION FAILED" in l for l in log), log)
            with open(os.path.join(root, "NEXT_STEPS.txt")) as fh:
                self.assertIn("Import XML", fh.read())

    def test_stale_binary_warning(self):
        with tempfile.TemporaryDirectory() as d:
            p = example_project()
            os.makedirs(os.path.join(d, p.resource_name, "stream"))
            open(os.path.join(d, p.resource_name, "stream", f"{p.name}.ytyp"), "wb").close()
            _, log = build_resource(p, d)
            self.assertTrue(any("earlier build" in l for l in log), log)


REAL_CW = os.environ.get("MLO_STUDIO_CODEWALKER") or (
    cwconvert.find_codewalker() if cwconvert.supported() else None)


@unittest.skipUnless(REAL_CW and cwconvert.is_codewalker_folder(REAL_CW),
                     "CodeWalker not installed")
class RealConversion(unittest.TestCase):
    def test_build_converts_and_passes_scan(self):
        with tempfile.TemporaryDirectory(prefix="mlo studio, ") as d:
            root, log = build_resource(example_project(), d, REAL_CW)
            self.assertTrue(any(l.startswith(CONVERTED_PREFIX) for l in log), log)
            for fn in ("example_shop.ytyp", "example_shop_milo_.ymap"):
                self.assertGreater(os.path.getsize(os.path.join(root, "stream", fn)), 0)
            self.assertEqual([i.message for i in scan_resource(root) if i.severity == ERROR], [])
            with open(os.path.join(root, "NEXT_STEPS.txt")) as fh:
                self.assertIn("Done for you", fh.read())

    def test_bad_xml_raises(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "broken.ytyp.xml")
            with open(path, "w") as fh:
                fh.write("<CMapTypes><broken")
            with self.assertRaises(cwconvert.ConvertError):
                cwconvert.convert([path], d, REAL_CW)


if __name__ == "__main__":
    unittest.main()
