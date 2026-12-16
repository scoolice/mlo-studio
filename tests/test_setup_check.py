"""Setup check: installing CodeWalker from its zip, and finding GTA V."""
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mlo_studio import setup_check as S  # noqa: E402

USER_CONFIG = """<?xml version="1.0" encoding="utf-8"?>
<configuration><userSettings><CodeWalker.Properties.Settings>
<setting name="GTAFolder" serializeAs="String"><value>{}</value></setting>
</CodeWalker.Properties.Settings></userSettings></configuration>
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name

    def zip(self, name, files):
        path = os.path.join(self.dir, name)
        with zipfile.ZipFile(path, "w") as z:
            for n in files:
                z.writestr(n, "x")
        return path


class InstallZip(Base):
    def test_files_inside_a_folder(self):
        z = self.zip("CodeWalker30_dev48.zip", ["CodeWalker30_dev48/CodeWalker.Core.dll",
                                                "CodeWalker30_dev48/Shaders/BasicPS.cso"])
        parent = os.path.join(self.dir, "out")
        folder = S.install_codewalker_zip(z, parent)
        self.assertEqual(folder, os.path.join(parent, "CodeWalker30_dev48"))
        self.assertTrue(os.path.isfile(os.path.join(folder, "Shaders", "BasicPS.cso")))
        # It's where the build's search (and tools/cwenv.ps1) looks: one level down.
        self.assertEqual(S.cwconvert.find_codewalker([parent], depth=1), folder)

    def test_files_at_the_top(self):
        z = self.zip("cw (1).zip", ["CodeWalker.Core.dll", "CodeWalker.exe"])
        parent = os.path.join(self.dir, "out")
        self.assertEqual(S.install_codewalker_zip(z, parent), os.path.join(parent, "CodeWalker"))

    def test_not_codewalker(self):
        z = self.zip("CodeWalker.zip", ["readme.txt"])
        with self.assertRaisesRegex(S.InstallError, "isn't CodeWalker"):
            S.install_codewalker_zip(z, self.dir)

    def test_unsafe_path(self):
        z = self.zip("CodeWalker.zip", ["CodeWalker.Core.dll", "../evil.txt"])
        with self.assertRaisesRegex(S.InstallError, "unsafe"):
            S.install_codewalker_zip(z, os.path.join(self.dir, "out"))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "evil.txt")))

    def test_existing_folder_kept(self):
        os.makedirs(os.path.join(self.dir, "CodeWalker"))
        open(os.path.join(self.dir, "CodeWalker", "mine.txt"), "w").close()
        z = self.zip("CodeWalker.zip", ["CodeWalker.Core.dll"])
        with self.assertRaisesRegex(S.InstallError, "already exists"):
            S.install_codewalker_zip(z, self.dir)

    def test_not_a_zip(self):
        path = os.path.join(self.dir, "CodeWalker.zip")
        with open(path, "w") as fh:
            fh.write("not a zip")
        with self.assertRaises(S.InstallError):
            S.install_codewalker_zip(path, self.dir)


class Gta(Base):
    def write_config(self, gta):
        d = os.path.join(self.dir, "dexyfex_software", "CodeWalker.exe_Url_abc", "1.0.0.0")
        os.makedirs(d)
        with open(os.path.join(d, "user.config"), "w", encoding="utf-8") as fh:
            fh.write(USER_CONFIG.format(gta))

    def make_gta(self, name="gta"):
        d = os.path.join(self.dir, name)
        os.makedirs(d)
        open(os.path.join(d, "GTA5.exe"), "w").close()
        return d

    def test_from_codewalker_config(self):
        gta = self.make_gta()
        self.write_config(gta)
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": self.dir, "GTA5_DIR": ""}):
            self.assertEqual(S.find_gta(), (os.path.normpath(gta), True))

    def test_env_but_codewalker_not_set_up(self):
        gta = self.make_gta()
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": self.dir, "GTA5_DIR": gta}):
            self.assertEqual(S.find_gta(), (os.path.normpath(gta), False))

    def test_codewalker_default_folder(self):
        # Picked the default (Steam) folder: .NET writes no GTAFolder to
        # user.config, and the default lives in CodeWalker.exe.config.
        gta = self.make_gta()
        d = os.path.join(self.dir, "dexyfex_software", "CodeWalker.exe_Url_abc", "1.0.0.0")
        os.makedirs(d)
        with open(os.path.join(d, "user.config"), "w", encoding="utf-8") as fh:
            fh.write(USER_CONFIG.replace('name="GTAFolder"', 'name="Key"').format("k"))
        cw = os.path.join(self.dir, "cw")
        os.makedirs(cw)
        with open(os.path.join(cw, "CodeWalker.exe.config"), "w", encoding="utf-8") as fh:
            fh.write(USER_CONFIG.format(gta))
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": self.dir, "GTA5_DIR": ""}):
            self.assertEqual(S.find_gta(cw), (os.path.normpath(gta), True))
            self.assertEqual(S.find_gta(), (None, False))  # no CodeWalker folder to ask

    def test_codewalker_never_opened(self):
        # No user.config at all: CodeWalker uses its default folder, which
        # counts if the game really is there.
        gta = self.make_gta()
        cw = os.path.join(self.dir, "cw")
        os.makedirs(cw)
        with open(os.path.join(cw, "CodeWalker.exe.config"), "w", encoding="utf-8") as fh:
            fh.write(USER_CONFIG.format(gta))
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": self.dir, "GTA5_DIR": ""}):
            self.assertEqual(S.find_gta(cw), (os.path.normpath(gta), True))
        with open(os.path.join(cw, "CodeWalker.exe.config"), "w", encoding="utf-8") as fh:
            fh.write(USER_CONFIG.format(os.path.join(self.dir, "nowhere")))
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": self.dir, "GTA5_DIR": ""}):
            self.assertEqual(S.find_gta(cw), (None, False))

    def test_missing(self):
        self.write_config(os.path.join(self.dir, "nowhere"))
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": self.dir, "GTA5_DIR": ""}):
            self.assertEqual(S.find_gta(), (None, False))


class Checks(Base):
    def test_codewalker_setting_wins(self):
        cw = os.path.join(self.dir, "cw")
        os.makedirs(cw)
        open(os.path.join(cw, "CodeWalker.Core.dll"), "w").close()
        checks = {c.name: c for c in S.run_checks({"codewalker_folder": cw})}
        self.assertTrue(checks["CodeWalker"].ok)
        self.assertEqual(checks["CodeWalker"].detail, os.path.normpath(cw))
        self.assertFalse(checks["GTA V (Legacy)"].required)


if __name__ == "__main__":
    unittest.main()
