"""install.sh e uninstall.sh in una home finta: mai la home vera."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = shutil.which("python3")


class Install(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name) / "my home"      # spazi nel percorso
        self.home.mkdir()
        self.env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin", "LANG": "C",
                    "MORIKO_NO_DISPLAY": "1", "PYTHON": PY}
        self.bin = self.home / ".local/bin/moriko"
        self.app = self.home / ".local/lib/moriko"
        self.menu = self.home / ".local/share/applications/io.moriko.Panel.desktop"
        self.auto = self.home / ".config/autostart/io.moriko.Stage.desktop"

    def tearDown(self):
        self._tmp.cleanup()

    def sh(self, script, *args, env=None):
        return subprocess.run(["sh", str(ROOT / script), *args], env=env or self.env,
                              capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              timeout=60)

    def moriko(self, *args):
        return subprocess.run([str(self.bin), *args], env=self.env, capture_output=True,
                              text=True, cwd="/", timeout=30)

    def test_install_run_uninstall(self):
        r = self.sh("install.sh", "--no-autostart")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("warning", r.stderr)
        self.assertTrue((self.app / "moriko/cli.py").is_file())
        self.assertTrue((self.app / "assets/sprites/sprites.json").is_file())
        self.assertFalse(list(self.app.rglob("__pycache__")))
        self.assertTrue(self.menu.is_file())
        self.assertFalse(self.auto.exists())        # niente stdin: non si avvia da solo
        self.assertTrue((self.home / ".local/share/icons/hicolor/96x96/apps/"
                         "io.moriko.Panel.png").is_file())
        self.assertIn(f'Exec="{self.bin}" panel', self.menu.read_text())
        # il comando installato funziona da solo, senza la cartella del progetto
        self.assertEqual(self.moriko("--version").stdout.strip(), "moriko 0.1.0")
        self.assertEqual(self.moriko("egg").returncode, 0)
        out = self.moriko("status").stdout                              # LANG=C: inglese
        self.assertTrue(any(f"{n} (egg)" in out for n in ("Ghiandino", "Gocciolo", "Geodino")), out)
        if shutil.which("desktop-file-validate"):
            v = subprocess.run(["desktop-file-validate", str(self.menu)], capture_output=True,
                               text=True)
            self.assertEqual(v.returncode, 0, v.stdout)
        # reinstallare va bene
        self.assertEqual(self.sh("install.sh", "--autostart").returncode, 0)
        self.assertTrue(self.auto.is_file())
        self.assertEqual(self.sh("install.sh", "--no-autostart").returncode, 0)
        self.assertFalse(self.auto.exists())
        # disinstallare lascia lo spiritello
        r = self.sh("uninstall.sh")
        self.assertEqual(r.returncode, 0)
        for p in (self.bin, self.app, self.menu):
            self.assertFalse(p.exists(), p)
        self.assertTrue((self.home / ".local/share/moriko/state.json").is_file())
        self.assertIn("kept your spirit", r.stdout)
        r = self.sh("uninstall.sh", "--purge")
        self.assertFalse((self.home / ".local/share/moriko").exists())
        self.assertIn("nothing to remove", self.sh("uninstall.sh").stdout)

    def test_never_touches_foreign_files(self):
        self.bin.parent.mkdir(parents=True)
        self.bin.write_text("#!/bin/sh\necho mine\n")
        r = self.sh("install.sh", "--no-autostart")
        self.assertEqual(r.returncode, 1)
        self.assertIn("not made by this installer", r.stderr)
        self.assertEqual(self.bin.read_text(), "#!/bin/sh\necho mine\n")
        self.bin.unlink()
        (self.app / "precious").mkdir(parents=True)
        self.assertEqual(self.sh("install.sh", "--no-autostart").returncode, 1)
        self.assertTrue((self.app / "precious").is_dir())
        self.sh("uninstall.sh")
        self.assertTrue((self.app / "precious").is_dir())

    def test_without_gtk_explains_and_still_installs_the_command(self):
        fake = Path(self._tmp.name) / "fake"
        (fake / "gi").mkdir(parents=True)
        (fake / "gi/__init__.py").write_text("raise ImportError('No module named gi')\n")
        py = Path(self._tmp.name) / "python-nogi"
        py.write_text(f"#!/bin/sh\nPYTHONPATH=\"${{PYTHONPATH:+$PYTHONPATH:}}{fake}\" "
                      f"exec '{PY}' \"$@\"\n")
        py.chmod(0o755)
        env = dict(self.env, PYTHON=str(py))
        r = self.sh("install.sh", "--check", env=env)
        self.assertEqual(r.returncode, 1)
        self.assertIn("GTK 4:       missing", r.stdout)
        self.assertIn("run it yourself", r.stdout)
        r = self.sh("install.sh", "--no-autostart", env=env)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.moriko("--version").returncode, 0)

    def test_bad_option(self):
        self.assertEqual(self.sh("install.sh", "--bogus").returncode, 2)
        self.assertEqual(self.sh("uninstall.sh", "--bogus").returncode, 2)
