import re
import tempfile
import unittest
from pathlib import Path

from moriko import config as config_mod
from moriko.errors import EXIT_CODES, MorikoError
from moriko.i18n import load
from moriko.state import ADULT_FORMS, FORMS, LEAVE_REASONS, NEEDS, PHASES


class Config(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "config.toml"

    def tearDown(self):
        self._tmp.cleanup()

    def load(self, text: str):
        self.path.write_text(text)
        return config_mod.load(self.path)

    def assertCode(self, text: str, code: str, key: str | None = None):
        with self.assertRaises(MorikoError) as ctx:
            self.load(text)
        self.assertEqual(ctx.exception.code, code, text)
        if key:
            self.assertEqual(ctx.exception.values.get("key"), key)

    def test_defaults_are_valid_and_missing_file_is_fine(self):
        cfg = config_mod.load(self.path)
        self.assertEqual(cfg["time"]["baby_days"], 2)
        total = sum(cfg["time"][f"{p}_days"] for p in ("baby", "teen", "adult", "mature"))
        self.assertEqual(total, 24)

    def test_user_override_merges(self):
        cfg = self.load("[time]\nbaby_days = 1.5\n[needs]\nsatiety = 6\n")
        self.assertEqual(cfg["time"]["baby_days"], 1.5)
        self.assertEqual(cfg["time"]["teen_days"], 5)
        self.assertEqual(cfg["needs"]["satiety"], 6)

    def test_bad_configs(self):
        self.assertCode("[time]\nmoko_days = 1\n", "config_unknown_key", "time.moko_days")
        self.assertCode("[bogus]\nx = 1\n", "config_unknown_key", "bogus")
        self.assertCode("time = 3\n", "config_bad_value", "time")
        self.assertCode("[time]\nbaby_days = \"2\"\n", "config_bad_value", "time.baby_days")
        self.assertCode("[time]\nbaby_days = true\n", "config_bad_value", "time.baby_days")
        self.assertCode("[time]\nbaby_days = nan\n", "config_bad_value", "time.baby_days")
        self.assertCode("[time]\nbaby_days = inf\n", "config_bad_value", "time.baby_days")
        self.assertCode("[time]\nbaby_days = -1\n", "config_bad_value", "time.baby_days")
        self.assertCode("[time]\nbaby_days = 0\n", "config_bad_value", "time.baby_days")
        self.assertCode("[time]\ntick_seconds = 0\n", "config_bad_value")
        self.assertCode("[needs]\nlow = 101\n", "config_bad_value", "needs.low")
        self.assertCode("[poop]\nmax = 2.5\n", "config_bad_value", "poop.max")
        self.assertCode("[sleep]\nstart = \"25:00\"\n", "config_bad_value", "sleep.start")
        self.assertCode("[sleep]\nstart = \"7:30\"\n", "config_bad_value", "sleep.start")
        self.assertCode("[sleep]\nstart = \"07:30\"\n", "config_bad_value", "sleep.end")
        self.assertCode("[poop]\nmin_hours_after_meal = 9\n", "config_bad_value")
        self.assertCode("[care]\ngreat_max = 20\n", "config_bad_value")
        self.assertCode("[needs]\ncritical = 50\n", "config_bad_value")
        self.assertCode("[evolution.good]\ngreat = 0\nnormal = 0\nneglected = 0\n",
                        "config_bad_value", "evolution.good")
        self.assertCode("[evolution.good]\ngreat = -1\n", "config_bad_value")
        self.assertCode("[evolution.good]\nhotaruppi = 1\ngreat = 2\n", "config_bad_value")
        self.assertCode("[time]\nmokko_days = 1\nbaby_days = 2\n", "config_bad_value")

    def test_old_key_names_still_work(self):
        # file scritti prima delle linee evolutive: i vecchi nomi valgono ancora
        cfg = self.load("[time]\nmokko_days = 1.5\nmokkun_days = 3\n[weight]\nmokko = 6\n"
                        "[care]\nhotaruppi_max = 2\nkinopon_max = 8\n"
                        "[evolution.poor]\nhotaruppi = 1\nkinopon = 2\nkarepachi = 3\n")
        self.assertEqual((cfg["time"]["baby_days"], cfg["time"]["teen_days"]), (1.5, 3))
        self.assertEqual((cfg["weight"]["baby"], cfg["care"]["great_max"],
                          cfg["care"]["good_max"]), (6, 2, 8))
        self.assertEqual(cfg["evolution"]["poor"], {"great": 1, "normal": 2, "neglected": 3})
        self.assertNotIn("mokko_days", cfg["time"])
        self.assertCode("[evolution.good]\nunicorno = 5\n", "config_unknown_key")
        self.assertCode("language = \"pt\"\n", "config_bad_value", "language")
        self.assertCode("pace = \"turbo\"\n", "config_bad_value", "pace")
        self.assertCode("[app]\ntheme = \"pink\"\n", "config_bad_value", "app.theme")
        self.assertCode("[notify]\nquiet_start = \"9\"\n", "config_bad_value",
                        "notify.quiet_start")
        self.assertCode("[notify]\nrepeat_hours = 0\n", "config_bad_value")
        self.assertCode("[stage]\nmode = \"window\"\n", "config_bad_value", "stage.mode")
        self.assertCode("[time\n", "config_invalid")
        self.assertCode("[stage]\nmode = \"float\"\n", "config_bad_value", "stage.mode")
        self.assertCode("[stage]\nscale = 0\n", "config_bad_value", "stage.scale")
        self.assertCode("[stage]\nlayer = \"overlay\"\n", "config_bad_value", "stage.layer")
        self.assertCode("[stage]\nscale = 2.5\n", "config_bad_value", "stage.scale")
        self.assertCode("[stage]\nbottom_margin = -4\n", "config_bad_value")
        self.assertCode("[stage]\nmonitor = \"" + "x" * 100 + "\"\n", "config_bad_value")
        self.assertCode("[sleep]\ndusk = \"7pm\"\n", "config_bad_value", "sleep.dusk")
        self.assertCode("[reactions]\nmusic = 1\n", "config_bad_value", "reactions.music")
        self.assertCode("[reactions]\nfullscreen = \"no\"\n", "config_bad_value",
                        "reactions.fullscreen")
        self.assertCode("[reactions]\nlasers = true\n", "config_unknown_key")

    def test_reactions_switches(self):
        cfg = self.load("[reactions]\nmusic = false\n")
        self.assertIs(cfg["reactions"]["music"], False)
        self.assertIs(cfg["reactions"]["fullscreen"], True)

    def test_not_a_file_and_too_large(self):
        self.path.mkdir()
        with self.assertRaises(MorikoError) as ctx:
            config_mod.load(self.path)
        self.assertEqual(ctx.exception.code, "config_invalid")
        self.path.rmdir()
        self.path.write_text("# " + "x" * 100_000)
        with self.assertRaises(MorikoError) as ctx:
            config_mod.load(self.path)
        self.assertEqual(ctx.exception.code, "config_invalid")


class Texts(unittest.TestCase):
    LANGS = config_mod.LANGUAGES

    def test_same_keys_in_every_language(self):
        it = load("it")
        for lang in self.LANGS:
            self.assertEqual(set(load(lang)), set(it), lang)

    def test_same_placeholders(self):
        it = load("it")
        for lang in self.LANGS:
            other = load(lang)
            for key in it:
                self.assertEqual(set(re.findall(r"{(\w+)}", it[key])),
                                 set(re.findall(r"{(\w+)}", other[key])), (lang, key))

    def test_commands_stay_untranslated(self):
        it = load("it")
        for lang in self.LANGS:
            other = load(lang)
            for key in it:
                self.assertEqual(re.findall(r"`[^`]+`", it[key]),
                                 re.findall(r"`[^`]+`", other[key]), (lang, key))

    def test_everything_shown_has_a_text(self):
        from moriko.engine import Engine  # noqa: F401 - per ricordare da dove vengono
        needed = (
            [f"error.{c}" for c in EXIT_CODES]
            + [f"phase.{p}" for p in PHASES + ("none",)]
            + [f"form.{f}" for f in FORMS + ADULT_FORMS]
            + [f"need.{n}" for n in NEEDS]
            + [f"reason.{r}" for r in LEAVE_REASONS]
            + [f"food.{f}" for f in config_mod.FOODS]
            + [f"mood.{m}" for m in ("egg", "asleep", "sick", "sad", "happy", "calm", "bored",
                                      "waiting", "gone")]
            + [f"alert.{a}" for a in ("sick", "hungry", "poop", "dirty", "sad", "tired",
                                      "light", "goodbye")]
            + [f"notice.{n}" for n in ("recovered_backup", "album_recovered", "album_reset")]
            + [f"ok.pet_{r}" for r in ("happy", "calm", "angry")]
        )
        for lang in self.LANGS:
            texts = load(lang)
            for key in needed:
                self.assertIn(key, texts, f"{lang}: {key}")
                self.assertTrue(texts[key].strip(), f"{lang}: {key}")

    def test_errors_are_one_sentence_with_a_hint(self):
        for lang in self.LANGS:
            for key, text in load(lang).items():
                if key.startswith("error."):
                    self.assertNotIn("\n", text, key)
                    self.assertIn(":", text, f"{lang} {key}: manca il suggerimento")


class Language(unittest.TestCase):
    def test_system_language(self):
        f = config_mod.system_language
        self.assertEqual(f({"LANG": "it_IT.UTF-8"}), "it")
        self.assertEqual(f({"LANG": "en_US.UTF-8"}), "en")
        self.assertEqual(f({"LANG": "de_DE.UTF-8"}), "de")
        self.assertEqual(f({"LANG": "es_MX.UTF-8"}), "es")
        self.assertEqual(f({"LANG": "fr_CA.UTF-8"}), "fr")
        self.assertEqual(f({"LANG": "ja_JP.UTF-8"}), "en")     # non tradotto: inglese
        self.assertEqual(f({}), "en")
        self.assertEqual(f({"LANG": "C"}), "en")
        self.assertEqual(f({"LANGUAGE": "pt:it", "LANG": "pt_BR"}), "it")
        self.assertEqual(f({"LC_ALL": "it_CH.UTF-8", "LANG": "en_US"}), "it")
        self.assertEqual(f({"LC_MESSAGES": "en_GB", "LANG": "it_IT"}), "en")


if __name__ == "__main__":
    unittest.main()


class SetValues(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "config.toml"

    def tearDown(self):
        self._tmp.cleanup()

    def test_new_file(self):
        cfg = config_mod.set_values({"language": "de", "stage.scale": 4,
                                     "reactions.music": False}, self.path)
        self.assertEqual((cfg["language"], cfg["stage"]["scale"]), ("de", 4))
        loaded = config_mod.load(self.path)
        self.assertIs(loaded["reactions"]["music"], False)
        text = self.path.read_text()
        self.assertLess(text.index("language"), text.index("[stage]"))   # in cima, fuori sezione

    def test_keeps_comments_and_order(self):
        self.path.write_text('# mio\nlanguage = "it"  # resta italiano\n\n'
                             '[stage]\nbottom_margin = 90         # sopra la dock\n')
        config_mod.set_values({"stage.bottom_margin": 40, "language": "fr",
                               "stage.scale": 2, "pace": "relaxed"}, self.path)
        self.assertEqual(self.path.read_text(),
                         '# mio\nlanguage = "fr"  # resta italiano\npace = "relaxed"\n\n'
                         '[stage]\nbottom_margin = 40         # sopra la dock\nscale = 2\n')

    def test_string_with_hash_and_quotes(self):
        config_mod.set_values({"stage.monitor": 'HDMI#1 "x"'}, self.path)
        self.assertEqual(config_mod.load(self.path)["stage"]["monitor"], 'HDMI#1 "x"')
        config_mod.set_values({"stage.monitor": "eDP-1"}, self.path)
        self.assertEqual(config_mod.load(self.path)["stage"]["monitor"], "eDP-1")

    def test_invalid_values_leave_the_file_alone(self):
        self.path.write_text("[stage]\nscale = 3\n")
        for values, code in (({"stage.scale": 99}, "config_bad_value"),
                             ({"language": "xx"}, "config_bad_value"),
                             ({"sleep.start": "07:30"}, "config_bad_value"),   # = fine
                             ({"stage.nope": 1}, "config_unknown_key"),
                             ({"stage": 1}, "config_bad_value"),
                             ({"stage.scale": float("nan")}, "config_bad_value"),
                             ({"reactions.music": "yes"}, "config_bad_value")):
            with self.assertRaises(MorikoError) as ctx:
                config_mod.set_values(values, self.path)
            self.assertEqual(ctx.exception.code, code, values)
        self.assertEqual(self.path.read_text(), "[stage]\nscale = 3\n")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])   # niente file temporanei

    def test_refuses_symlink(self):
        target = Path(self._tmp.name) / "elsewhere.toml"
        target.write_text("")
        self.path.symlink_to(target)
        with self.assertRaises(MorikoError) as ctx:
            config_mod.set_values({"pace": "relaxed"}, self.path)
        self.assertEqual(ctx.exception.code, "unsafe_path")
        self.assertEqual(target.read_text(), "")
