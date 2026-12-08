import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from moriko import autostart
from moriko import config as config_mod
from moriko.errors import MorikoError
from moriko.i18n import Texts, load
from moriko.stage import notify, x11
from moriko.ui import settings as st


class SettingsChoices(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "config.toml"
        self.t = Texts("it")

    def tearDown(self):
        self._tmp.cleanup()

    def test_every_choice_is_a_valid_setting(self):
        cfg = config_mod.load_defaults()
        for _title, fields in st.SECTIONS:
            for f in fields:
                if f.key in st.NOT_CONFIG or f.kind == "switch":
                    continue
                for value, label in st.choices(f.key, st.get(cfg, f.key), self.t, ("eDP-1",)):
                    self.assertTrue(label, f.key)
                    other = {"sleep.start": "sleep.end", "sleep.end": "sleep.start"}.get(f.key)
                    if other and value == st.get(cfg, other):
                        continue                  # inizio = fine: rifiutato, già testato
                    config_mod.set_values({f.key: value}, self.path)
                self.path.unlink()                # ogni voce parte dai predefiniti
        for f in (f for _t, fs in st.SECTIONS for f in fs if f.kind == "switch"
                  and f.key not in st.NOT_CONFIG):
            config_mod.set_values({f.key: False}, self.path)
        self.assertIs(config_mod.load(self.path)["notify"]["enabled"], False)

    def test_current_value_always_listed(self):
        opts = st.choices("stage.bottom_margin", 33, self.t)
        self.assertIn((33, "33 px"), opts)
        self.assertEqual(st.choices("sleep.start", "22:15", self.t)[-1], ("22:15", "22:15"))
        self.assertEqual(len(st.choices("stage.scale", 3, self.t)), len(st.SCALES))

    def test_languages_named_in_their_own_language(self):
        names = dict(st.choices("language", "auto", Texts("de")))
        self.assertEqual(names["it"], "🇮🇹  Italiano")
        self.assertEqual(names["fr"], "🇫🇷  Français")
        self.assertEqual(names["en"], "🇺🇸  English (US)")
        self.assertEqual(names["auto"], "🌐  " + load("de")["settings.language_auto"])

    def test_every_label_has_a_text_everywhere(self):
        keys = {k for title, fields in st.SECTIONS for f in fields
                for k in (title, f.label, f.hint) if k}
        keys |= {f"settings.pace_{p}" for p in config_mod.PACES}
        keys |= {f"settings.theme_{t}" for t in config_mod.THEMES}
        keys |= {label for _v, label in st.SPEEDS}
        for lang in config_mod.LANGUAGES:
            missing = keys - set(load(lang))
            self.assertFalse(missing, (lang, missing))

    def test_theme_sky(self):
        self.assertEqual(st.theme_sky("auto", "dusk"), "dusk")
        self.assertEqual(st.theme_sky("light", "dark"), "day")
        self.assertEqual(st.theme_sky("dark", "day"), "night")
        self.assertEqual(st.theme_sky("dark", "dark"), "dark")
        self.assertTrue(st.dark_app("auto", "night"))
        self.assertFalse(st.dark_app("auto", "dusk"))
        self.assertTrue(st.dark_app("dark", "day"))
        self.assertFalse(st.dark_app("light", "dark"))
        self.assertTrue(st.needs_rebuild("language"))
        self.assertFalse(st.needs_rebuild("stage.scale"))

    def test_auto_language_follows_the_system(self):
        with mock.patch.dict(os.environ, {"LANG": "fr_FR.UTF-8", "LANGUAGE": ""}):
            self.assertEqual(Texts("auto").lang, "fr")


class Autostart(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.env = {"XDG_CONFIG_HOME": self._tmp.name}
        self.file = Path(self._tmp.name) / "autostart" / autostart.FILE_NAME

    def tearDown(self):
        self._tmp.cleanup()

    def test_on_and_off(self):
        self.assertFalse(autostart.is_enabled(self.env))
        autostart.set_enabled(True, self.env)
        self.assertTrue(autostart.is_enabled(self.env))
        text = self.file.read_text()
        self.assertIn("Exec=", text)
        self.assertIn(" stage", text)
        autostart.set_enabled(False, self.env)
        self.assertFalse(self.file.exists())
        autostart.set_enabled(False, self.env)       # già spento: nessun errore

    def test_never_touches_a_foreign_file(self):
        self.file.parent.mkdir(parents=True)
        self.file.write_text("[Desktop Entry]\nExec=something-else\n")
        for on in (True, False):
            with self.assertRaises(MorikoError):
                autostart.set_enabled(on, self.env)
        self.assertEqual(self.file.read_text(), "[Desktop Entry]\nExec=something-else\n")

    def test_symlink_refused(self):
        self.file.parent.mkdir(parents=True)
        target = Path(self._tmp.name) / "t"
        target.write_text("x")
        self.file.symlink_to(target)
        with self.assertRaises(MorikoError):
            autostart.set_enabled(True, self.env)
        self.assertEqual(target.read_text(), "x")

    def test_compositors_without_xdg_autostart(self):
        f = autostart.compositor_needs_manual_setup
        self.assertTrue(f({"XDG_CURRENT_DESKTOP": "Hyprland"}))
        self.assertTrue(f({"XDG_CURRENT_DESKTOP": "sway"}))
        self.assertFalse(f({"XDG_CURRENT_DESKTOP": "ubuntu:GNOME"}))
        self.assertFalse(f({"XDG_CURRENT_DESKTOP": "KDE"}))
        self.assertFalse(f({}))


def status(alerts=(), events=(), asleep=False, form="mokko"):
    return {"alerts": list(alerts), "events": list(events), "asleep": asleep, "form": form}


def ev(i, kind, detail=""):
    return {"id": i, "type": kind, "detail": detail, "at": 0}


class Notifications(unittest.TestCase):
    def test_quiet_hours(self):
        q = notify.in_quiet_hours
        self.assertTrue(q(23 * 60, "22:00", "08:00"))
        self.assertTrue(q(7 * 60 + 59, "22:00", "08:00"))
        self.assertFalse(q(8 * 60, "22:00", "08:00"))
        self.assertTrue(q(13 * 60, "12:00", "14:00"))
        self.assertFalse(q(14 * 60, "12:00", "14:00"))
        self.assertFalse(q(3 * 60, "10:00", "10:00"))

    def test_new_alerts_once_then_repeat_after_hours(self):
        p = notify.Planner(3 * 3600)
        self.assertEqual(p.update(status(), 0, False), [])
        self.assertEqual(p.update(status(["hungry"]), 10, False), [("alert", "hungry")])
        self.assertEqual(p.update(status(["hungry"]), 20, False), [])     # ancora lo stesso
        self.assertEqual(p.update(status([]), 30, False), [])             # risolto
        self.assertEqual(p.update(status(["hungry"]), 40, False), [])     # troppo presto
        self.assertEqual(p.update(status(["hungry"]), 3 * 3600 + 20, False),
                         [("alert", "hungry")])

    def test_quiet_and_sleep_hold_alerts_until_later(self):
        p = notify.Planner(3600)
        p.update(status(), 0, False)
        self.assertEqual(p.update(status(["sick"]), 10, True), [])
        self.assertEqual(p.update(status(["sick"], asleep=True), 20, False), [])
        self.assertEqual(p.update(status(["sick"]), 30, False), [("alert", "sick")])

    def test_events_without_backlog(self):
        p = notify.Planner(3600)
        p.update(status(events=[ev(1, "hatched"), ev(2, "evolved", "mokko_mokkun")]), 0, False)
        out = p.update(status(events=[ev(2, "evolved", "mokko_mokkun"),
                                      ev(3, "evolved", "mokkun_kinopon"), ev(4, "ate")]), 1, False)
        self.assertEqual(out, [("event", "evolved:mokkun_kinopon")])
        # spiritello nuovo (id ripartono): niente arretrati
        self.assertEqual(p.update(status(events=[ev(1, "hatched")]), 2, False), [])

    def test_messages(self):
        t = Texts("it")
        self.assertEqual(notify.message("alert", "hungry", status(), t), "Mokko ha fame")
        self.assertEqual(notify.message("event", "evolved:mokkun_kinopon", status(), t),
                         "Mokkun è diventato Kinopon!")
        self.assertIn("Kinopon", notify.message("event", "evolved:mature",
                                                 status(form="kinopon"), t))
        for lang in config_mod.LANGUAGES:
            tl = Texts(lang)
            for d in ("hatched:", "left:neglect", "evolved:mature"):
                self.assertNotIn("notify.", notify.message("event", d, status(), tl))


class X11Placement(unittest.TestCase):
    def test_strip_at_the_bottom_of_the_monitor(self):
        self.assertEqual(x11.strip_geometry((0, 0, 1920, 1080), 144, 8), (0, 928, 1920, 144))
        self.assertEqual(x11.strip_geometry((1920, 0, 2560, 1440), 144, 0),
                         (1920, 1296, 2560, 144))

    def test_never_outside_the_monitor(self):
        self.assertEqual(x11.strip_geometry((0, 0, 800, 600), 900, 50), (0, 0, 800, 600))
        self.assertEqual(x11.strip_geometry((0, 0, 800, 600), 144, 5000), (0, 0, 800, 144))
        self.assertEqual(x11.strip_geometry((0, 0, 800, 600), 144, -5), (0, 456, 800, 144))

    def test_props_follow_the_layer(self):
        below = x11.window_props("bottom")
        self.assertEqual(below["_NET_WM_WINDOW_TYPE"], ["_NET_WM_WINDOW_TYPE_DESKTOP"])
        self.assertIn("_NET_WM_STATE_BELOW", below["_NET_WM_STATE"])
        above = x11.window_props("top")
        self.assertEqual(above["_NET_WM_WINDOW_TYPE"], ["_NET_WM_WINDOW_TYPE_DOCK"])
        for props in (below, above):
            for s in ("_NET_WM_STATE_STICKY", "_NET_WM_STATE_SKIP_TASKBAR",
                      "_NET_WM_STATE_SKIP_PAGER"):
                self.assertIn(s, props["_NET_WM_STATE"])
