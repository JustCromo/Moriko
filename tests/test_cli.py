import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from moriko import cli
from moriko.lines import ADULT_FORMS, LINES

from .helpers import START


class Cli(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="moriko-cli-")
        root = Path(self._tmp.name)
        self.env = mock.patch.dict(os.environ, {
            "XDG_DATA_HOME": str(root / "data"), "XDG_CONFIG_HOME": str(root / "config"),
            "MORIKO_DEV": "1", "TZ": "Europe/Rome"})
        self.env.start()
        os.environ.pop("MORIKO_LANG", None)
        self.config_file = root / "config" / "moriko" / "config.toml"
        self.now = START

    def tearDown(self):
        self.env.stop()
        self._tmp.cleanup()

    def run_cli(self, *args, now=True):
        argv = list(args) + (["--now", str(self.now)] if now else [])
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def json_cli(self, *args):
        code, out, _ = self.run_cli(*args, "--json")
        data = json.loads(out)
        self.assertEqual(data["schema"], 1)
        return code, data

    def test_first_run_and_egg(self):
        code, out, _ = self.run_cli("status")
        self.assertEqual(code, 0)
        self.assertIn("moriko egg", out)
        self.assertEqual(self.run_cli()[0], 0)  # senza comando = status
        code, out, _ = self.run_cli("egg")
        self.assertEqual(code, 0)
        self.assertIn("10", out)
        code, _, err = self.run_cli("egg")
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("moriko: "))
        self.assertEqual(err.count("\n"), 1)

    def test_full_flow_with_json(self):
        self.run_cli("egg")
        code, data = self.json_cli("feed", "berry")
        self.assertEqual((code, data["ok"], data["error"]["code"]), (1, False, "is_egg"))
        self.now += 11 * 60 + 6 * 3600
        code, data = self.json_cli("feed", "berry")
        self.assertEqual((code, data["command"]), (0, "feed"))
        self.assertEqual(data["status"]["phase"], "baby")
        code, data = self.json_cli("pet")
        self.assertEqual(data["result"], "happy")
        code, data = self.json_cli("clean")
        self.assertEqual((code, data["error"]["code"]), (1, "nothing_to_clean"))
        code, data = self.json_cli("status")
        self.assertEqual(code, 0)
        self.assertEqual(data["status"]["form"], LINES[data["status"]["line"]].baby)
        code, out, _ = self.run_cli("status")
        baby = LINES[data["status"]["line"]].baby.capitalize()
        self.assertTrue(out.startswith(f"{baby} (cucciolo)"), out)
        self.assertIn("Sazietà", out)

    def test_usage_errors_exit_2(self):
        for args in (["fly"], ["feed", "pizza"], ["feed"], ["light", "maybe"],
                     ["clean", "abc"], ["clean", "-3"], ["--bogus"]):
            with self.subTest(args):
                code, _, err = self.run_cli(*args)
                self.assertEqual(code, 2)
                self.assertIn("moriko --help", err)

    def test_usage_error_in_json(self):
        code, data = self.json_cli("fly")
        self.assertEqual((code, data["ok"], data["error"]["code"]), (2, False, "usage"))

    def test_there_is_no_name_command(self):
        self.run_cli("egg")
        code, _, err = self.run_cli("name", "Pino")
        self.assertEqual(code, 2)
        self.assertIn("moriko --help", err)

    def test_now_needs_dev_mode_and_valid_value(self):
        with mock.patch.dict(os.environ, {"MORIKO_DEV": "0"}):
            self.assertEqual(self.run_cli("status")[0], 2)
        for bad in ("abc", "nan", "inf", "-5", "1e30"):
            with self.subTest(bad):
                code, out, err = self.run_cli("status", "--now", bad, now=False)
                self.assertEqual(code, 2)

    def test_help_exits_0(self):
        code, out, _ = self.run_cli("--help", now=False)
        self.assertEqual(code, 0)
        self.assertIn("feed", out)

    def test_english(self):
        with mock.patch.dict(os.environ, {"MORIKO_LANG": "en"}):
            code, out, _ = self.run_cli("status")
        self.assertIn("Hatch an egg", out)

    def test_bad_user_config_exit_2(self):
        self.config_file.parent.mkdir(parents=True)
        self.config_file.write_text("[time]\nbaby_days = -1\n")
        code, _, err = self.run_cli("status")
        self.assertEqual(code, 2)
        self.assertIn("time.baby_days", err)
        code, data = self.json_cli("status")
        self.assertEqual(data["error"]["code"], "config_bad_value")

    def test_config_command(self):
        self.assertEqual(self.run_cli("config", now=False)[0], 0)
        code, out, _ = self.run_cli("config", "path", now=False)
        self.assertTrue(out.strip().endswith("moriko/config.toml"))
        code, data = self.json_cli("config", "show")
        self.assertEqual(data["config"]["time"]["mature_days"], 7)

    def test_album_and_goodbye_flow_via_config(self):
        # Vita brevissima da configurazione: tutto in pochi minuti finti
        self.config_file.parent.mkdir(parents=True)
        self.config_file.write_text(
            "[time]\negg_minutes = 1\negg_wobble_minutes = 0\nbaby_days = 0.01\n"
            "teen_days = 0.01\nadult_days = 0.01\nmature_days = 0.01\n")
        self.assertEqual(self.run_cli("egg")[0], 0)
        self.assertEqual(self.run_cli("goodbye")[0], 1)
        self.now += 2 * 3600
        code, data = self.json_cli("status")
        self.assertEqual(data["status"]["phase"], "farewell_ready")
        self.assertEqual(data["status"]["alerts"], ["goodbye"])
        self.assertEqual(self.json_cli("feed", "berry")[1]["error"]["code"], "waiting_goodbye")
        code, out, _ = self.run_cli("goodbye")
        self.assertEqual(code, 0)
        code, data = self.json_cli("album")
        self.assertEqual(len(data["album"]), 1)
        self.assertIn(data["album"][0]["form"], ADULT_FORMS)              # linea e adulto a sorte
        self.assertEqual(data["album"][0]["reason"], "farewell")
        code, out, _ = self.run_cli("album")
        self.assertIn(data["album"][0]["form"].capitalize(), out)
        code, out, _ = self.run_cli("status")
        self.assertIn("moriko egg", out)
        self.assertEqual(self.run_cli("egg")[0], 0)

    def test_play_commands(self):
        self.run_cli("egg")
        self.now += 11 * 60 + 3600
        code, data = self.json_cli("play", "guess", "left")
        self.assertEqual(code, 0)
        self.assertIn(data["result"]["looked"], ("left", "right"))
        code, out, err = self.run_cli("play", "ball")
        self.assertEqual(code, 1)
        self.assertIn("moriko stage", err)            # spiega come fare
        code, _, _ = self.run_cli("play", "ball", "left")
        self.assertEqual(code, 2)
        code, _, _ = self.run_cli("play", "chess")
        self.assertEqual(code, 2)

    def test_unexpected_error_is_one_line_and_saved(self):
        from unittest import mock
        import os
        with mock.patch("moriko.app.App.status", side_effect=RuntimeError("boom")):
            code, out, err = self.run_cli("status")
        self.assertEqual(code, 2)
        self.assertEqual(len(err.strip().splitlines()), 1)
        self.assertTrue(err.startswith("moriko: "))
        self.assertNotIn("Traceback", err)
        path = err.strip().rsplit(" ", 1)[1].rstrip(".")
        self.assertTrue(path.startswith(os.environ["HOME"]))    # mai fuori dalla sandbox
        with open(path) as f:
            self.assertIn("boom", f.read())
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        with mock.patch("moriko.app.App.status", side_effect=RuntimeError("boom")):
            code, data = self.json_cli("status")
        self.assertEqual((code, data["error"]["code"]), (2, "internal"))

    def test_shower_without_stage_bathes(self):
        self.run_cli("egg")
        self.now += 11 * 60 + 3600
        code, data = self.json_cli("shower")
        self.assertEqual((code, data["result"]), (0, "bathed"))
        code, out, _ = self.run_cli("shower")
        self.assertIn("Doccia fatta", out)

    def test_view_json(self):
        code, data = self.json_cli("view")
        self.assertEqual((code, data["view"]["kind"]), (0, "none"))
        self.run_cli("egg")
        self.now += 11 * 60
        code, data = self.json_cli("view")
        self.assertEqual(data["view"]["kind"], "living")
        self.assertIn(data["view"]["title"], [line.baby.capitalize() for line in LINES.values()])
        code, out, _ = self.run_cli("view")
        self.assertTrue(out.startswith(data["view"]["title"]))

    def test_corrupt_state_message(self):
        self.run_cli("egg")
        state = Path(os.environ["XDG_DATA_HOME"]) / "moriko" / "state.json"
        state.write_text("{")
        code, _, err = self.run_cli("status")
        self.assertEqual(code, 2)
        self.assertIn("corrupt", err)

    def test_json_output_is_single_line_valid_json(self):
        self.run_cli("egg")
        code, out, err = self.run_cli("status", "--json")
        self.assertEqual(out.count("\n"), 1)
        json.loads(out)
        self.assertEqual(err, "")


if __name__ == "__main__":
    unittest.main()

    def test_vacation_backup_restore_commands(self):
        self.run_cli("egg")
        self.now += 11 * 60
        code, data = self.json_cli("vacation", "on")
        self.assertEqual((code, data["status"]["away"]), (0, True))
        self.assertEqual(self.json_cli("feed", "berry")[1]["error"]["code"], "away")
        code, out, _ = self.run_cli("status")
        self.assertEqual(code, 0)
        self.assertIn("baby-sitter", out)
        self.now += 10 * 86400
        self.assertEqual(self.run_cli("vacation", "off")[0], 0)
        self.assertEqual(self.run_cli("vacation", "off")[0], 1)
        path = os.path.join(self._tmp.name, "copia.json")
        code, data = self.json_cli("backup", path)
        self.assertEqual((code, data["result"]), (0, path))
        self.assertEqual(self.run_cli("backup", path)[0], 2)       # mai sopra un file
        self.assertEqual(self.run_cli("restore", path)[0], 1)      # serve --replace
        self.assertEqual(self.run_cli("restore", path, "--replace")[0], 0)
        with open(os.path.join(self._tmp.name, "rotta.json"), "w") as f:
            f.write("{")
        self.assertEqual(self.run_cli("restore", f.name, "--replace")[0], 2)
