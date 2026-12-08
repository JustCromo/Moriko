import copy
import json
import os
import random
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from moriko.errors import MorikoError
from moriko.stage import launch
from moriko.stage import sprites as sprites_mod
from moriko.stage.actor import FAREWELL_SECONDS, FIDGETS, Actor
from moriko.state import FORMS

REAL = sprites_mod.default_dir()


def status(phase="baby", form="mokko", animation="idle", events=(), poops=()):
    return {"schema": 1, "phase": phase, "form": form, "animation": animation,
            "events": list(events), "poops": list(poops), "notices": []}


def ev(i, kind, detail=""):
    return {"id": i, "type": kind, "at": 0, "detail": detail}


class Sprites(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "sprites"
        shutil.copytree(REAL, self.root)
        self.meta = json.loads((self.root / "sprites.json").read_text())

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, meta):
        (self.root / "sprites.json").write_text(json.dumps(meta))

    def assertBad(self, mutate, fragment=""):
        meta = copy.deepcopy(self.meta)
        mutate(meta)
        self.write(meta)
        with self.assertRaises(sprites_mod.SpriteError) as ctx:
            sprites_mod.load(self.root)
        self.assertIn(fragment, str(ctx.exception))

    def test_real_sprites_load(self):
        s = sprites_mod.load(REAL)
        self.assertEqual(s.frame_size, (32, 32))
        self.assertEqual(s.anchor, (16, 30))
        self.assertEqual(set(s.characters), set(FORMS))
        self.assertEqual(s.anim("mokko", "walk").frames, 4)
        self.assertEqual(s.anim("hotaruppi", "glow").frames, 2)
        self.assertEqual(s.anim("kinopon", "glow").path.name, "idle.png")  # ripiego
        self.assertEqual(s.objects["poop"].width, 16)
        self.assertIn("feed", s.icons)

    def test_frame_math(self):
        a = sprites_mod.Anim(Path("x"), frames=4, fps=8, loop=True, width=32, height=32)
        self.assertEqual([a.frame_at(t) for t in (0, 0.13, 0.26, 0.38, 0.5, -1)],
                         [0, 1, 2, 3, 0, 0])
        b = sprites_mod.Anim(Path("x"), frames=6, fps=4, loop=False, width=32, height=32)
        self.assertEqual(b.frame_at(100), 5)
        self.assertEqual(b.duration, 1.5)

    def test_tampered_metadata(self):
        hatch = lambda m: m["characters"]["ghiandino"]["animations"]["hatch"]  # noqa: E731
        walk = lambda m: m["characters"]["mokko"]["animations"]["walk"]  # noqa: E731
        self.assertBad(lambda m: walk(m).update(file="../../../etc/passwd"), "outside")
        self.assertBad(lambda m: walk(m).update(file="/etc/passwd"), "outside")
        self.assertBad(lambda m: walk(m).update(file="characters/mokko/nope.png"), "missing")
        self.assertBad(lambda m: walk(m).update(frames=5), "expected")
        self.assertBad(lambda m: walk(m).update(frames=0), "frames")
        self.assertBad(lambda m: walk(m).update(frames=True), "frames")
        self.assertBad(lambda m: walk(m).update(fps=0), "fps")
        self.assertBad(lambda m: walk(m).update(fps=1e9), "fps")
        self.assertBad(lambda m: walk(m).update(loop="yes"), "loop")
        self.assertBad(lambda m: hatch(m).clear(), "hatch")
        self.assertBad(lambda m: m["characters"]["ghiandino"]["animations"].pop("hatch"), "hatch")
        self.assertBad(lambda m: m["characters"].pop("karepachi"), "karepachi")
        self.assertBad(lambda m: m["characters"]["mokko"]["animations"].pop("idle"), "idle")
        self.assertBad(lambda m: m["objects"].pop("poop"), "poop")
        self.assertBad(lambda m: m.update(version=2), "version")
        self.assertBad(lambda m: m.update(anchor=[99, 30]), "anchor")
        self.assertBad(lambda m: m.update(facing="left"), "facing")
        self.assertBad(lambda m: m["characters"]["mokko"]["animations"].update(
            {"../x": walk(m)}), "name")

    def test_not_json_or_nan(self):
        (self.root / "sprites.json").write_text('{"version": NaN}')
        with self.assertRaises(sprites_mod.SpriteError):
            sprites_mod.load(self.root)

    def test_symlinks_refused(self):
        target = self.root / "characters" / "mokko" / "walk.png"
        link = self.root / "characters" / "mokko" / "walk2.png"
        link.symlink_to(target)
        self.assertBad(lambda m: m["characters"]["mokko"]["animations"]["walk"].update(
            file="characters/mokko/walk2.png"), "symbolic")
        (self.root / "sprites.json").rename(self.root / "real.json")
        (self.root / "sprites.json").symlink_to(self.root / "real.json")
        with self.assertRaises(sprites_mod.SpriteError):
            sprites_mod.load(self.root)

    def test_fake_png_refused(self):
        (self.root / "characters" / "mokko" / "walk.png").write_bytes(b"GIF89a" + b"\0" * 40)
        with self.assertRaises(sprites_mod.SpriteError) as ctx:
            sprites_mod.load(self.root)
        self.assertIn("PNG", str(ctx.exception))

    def test_replacement_sprites_with_other_frame_counts_work(self):
        # Sostituire uno sprite con più fotogrammi richiede solo di aggiornare il JSON.
        src = self.root / "characters" / "mokko" / "idle.png"     # 4 fotogrammi
        shutil.copy(src, self.root / "characters" / "mokko" / "sleep.png")
        self.meta["characters"]["mokko"]["animations"]["sleep"]["frames"] = 4
        self.write(self.meta)
        self.assertEqual(sprites_mod.load(self.root).anim("mokko", "sleep").frames, 4)


class ActorCase(unittest.TestCase):
    def setUp(self):
        self.sprites = sprites_mod.load(REAL)
        self.actor = Actor(self.sprites, scale=3, side_margin=24, walk_speed=14,
                           rng=random.Random(1))
        self.actor.resize(1920)
        self.actor.next_butterfly = float("inf")    # farfalle solo nei test dedicati
        self.now = 1000.0

    def run_for(self, seconds, dt=0.05):
        end = self.now + seconds
        while self.now < end:
            self.now += dt
            self.actor.tick(self.now)


class Geometry(ActorCase):
    def test_strip_and_line(self):
        a = self.actor
        self.assertEqual(a.strip_height, (32 + 16) * 3)
        self.assertEqual(a.line_y, a.strip_height - 2 * 3)
        lo, hi = a.bounds()
        self.assertEqual((lo, hi), (24 + 48, 1920 - 24 - 48))

    def test_starts_in_the_middle_and_stays_inside_when_resized(self):
        self.assertEqual(self.actor.x, 960)
        self.actor.resize(300)
        lo, hi = self.actor.bounds()
        self.assertTrue(lo <= self.actor.x <= hi)
        self.actor.resize(50)  # più stretto dello sprite: resta al centro, niente crash
        self.assertEqual(self.actor.x, 25)


class Behaviour(ActorCase):
    def test_wanders_only_inside_margins_and_faces_direction(self):
        self.actor.sync(status(), self.now)
        xs, flips = [], set()
        for _ in range(4000):
            self.now += 0.05
            self.actor.tick(self.now)
            xs.append(self.actor.x)
            if self.actor.walking:
                flips.add(self.actor.facing)
                self.assertEqual(self.actor.current()[1], "walk")
        lo, hi = self.actor.bounds()
        self.assertGreaterEqual(min(xs), lo)
        self.assertLessEqual(max(xs), hi)
        self.assertEqual(flips, {1, -1})
        self.assertGreater(max(xs) - min(xs), 200)

    def test_walking_speed(self):
        self.actor.sync(status(), self.now)
        self.actor.tick(self.now)
        self.actor.pause_until = 0
        self.now += 0.05
        self.actor.tick(self.now)        # sceglie la meta
        self.actor.target = self.actor.x + 1000
        self.actor.facing = 1
        x0 = self.actor.x
        self.run_for(1.0)
        self.assertAlmostEqual(self.actor.x - x0, 14 * 3, delta=3)

    def test_mature_walks_slower(self):
        self.actor.sync(status(phase="mature", form="kinopon"), self.now)
        self.actor.tick(self.now)
        self.actor.walking, self.actor.target, self.actor.facing = True, 1e6, 1
        x0 = self.actor.x
        self.run_for(1.0)
        self.assertAlmostEqual(self.actor.x - x0, 14 * 3 * 0.6, delta=3)

    def test_does_not_walk_when_asleep_sick_sad_egg_or_waiting(self):
        cases = [status(animation="sleep"), status(animation="sick"), status(animation="sad"),
                 status(phase="egg", form="ghiandino", animation="wobble"),
                 status(phase="farewell_ready", form="kinopon", animation="wave")]
        for st in cases:
            with self.subTest(st["animation"]):
                self.actor.sync(st, self.now)
                x0 = self.actor.x
                self.run_for(20)
                self.assertEqual(self.actor.x, x0)
                self.assertEqual(self.actor.current(), (st["form"], st["animation"]))

    def test_sleep_shows_zzz_above_head(self):
        self.actor.head_top = {("mokko", "sleep"): 14}
        self.actor.sync(status(animation="sleep"), self.now)
        scene = self.actor.scene(self.now)
        keys = [sp.anim_key for sp in scene.sprites]
        self.assertEqual(keys, [("char", "mokko/sleep"), ("obj", "zzz")])
        char, zzz = scene.sprites
        self.assertEqual(zzz.y, char.y + (14 - 16 + 2) * 3)
        self.assertGreaterEqual(zzz.y, 0)

    def test_hotaruppi_glow_is_kept_while_idle(self):
        self.actor.sync(status(phase="adult", form="hotaruppi", animation="glow"), self.now)
        self.assertEqual(self.actor.current(), ("hotaruppi", "glow"))
        self.assertTrue(self.actor.can_wander())


class Events(ActorCase):
    def test_old_events_are_not_replayed_on_start(self):
        self.actor.sync(status(events=[ev(1, "egg_laid"), ev(2, "hatched"), ev(3, "ate")]),
                        self.now)
        self.assertIsNone(self.actor.override)

    def test_new_events_trigger_reactions(self):
        self.actor.sync(status(events=[ev(1, "hatched")]), self.now)
        for kind, anim, overlay in (("ate", "eat", None), ("bathed", "bathe", None),
                                    ("petted", "happy", "heart"), ("angry", "angry", None)):
            with self.subTest(kind):
                nid = self.actor.last_event + 1
                self.actor.sync(status(events=[ev(nid, kind)]), self.now)
                self.assertEqual(self.actor.current()[1], anim)
                self.assertFalse(self.actor.can_wander())
                if overlay:
                    keys = [sp.anim_key for sp in self.actor.scene(self.now).sprites]
                    self.assertIn(("obj", overlay), keys)
                self.run_for(5)
                self.assertIsNone(self.actor.override)
                self.assertIn(self.actor.current()[1], ("idle", "walk"))

    def test_hatch_plays_egg_animation_then_mokko(self):
        self.actor.sync(status(phase="egg", form="ghiandino", events=[ev(1, "egg_laid")]),
                        self.now)
        self.actor.sync(status(events=[ev(1, "egg_laid"), ev(2, "hatched")]), self.now)
        self.assertEqual(self.actor.current(), ("ghiandino", "hatch"))
        frames = set()
        for _ in range(40):
            self.now += 0.05
            self.actor.tick(self.now)
            sp = self.actor.scene(self.now).sprites
            if sp and sp[-1].anim_key == ("char", "ghiandino/hatch"):
                frames.add(sp[-1].frame)
        self.assertEqual(frames, set(range(6)))
        self.assertIsNone(self.actor.override)
        self.assertEqual(self.actor.current()[0], "mokko")

    def test_departure_animates_then_hides(self):
        self.actor.sync(status(form="kinopon", phase="farewell_ready", animation="wave",
                               events=[ev(5, "farewell_ready")]), self.now)
        self.actor.sync(status(phase="gone", form="kinopon",
                               events=[ev(5, "farewell_ready"), ev(6, "left", "farewell")]),
                        self.now)
        self.assertEqual(self.actor.current(), ("kinopon", "wave"))
        self.assertTrue(self.actor.visible(self.now))
        self.run_for(FAREWELL_SECONDS + 0.2)
        self.assertFalse(self.actor.visible(self.now))
        self.assertEqual(self.actor.scene(self.now).hits, ())

    def test_sad_departure(self):
        self.actor.sync(status(events=[ev(1, "hatched")]), self.now)
        self.actor.sync(status(phase="gone", events=[ev(2, "left", "neglect")]), self.now)
        self.assertEqual(self.actor.current(), ("mokko", "sad"))

    def test_already_gone_at_start_is_hidden(self):
        self.actor.sync(status(phase="gone", events=[ev(9, "left", "neglect")]), self.now)
        self.assertFalse(self.actor.visible(self.now))

    def test_new_egg_after_departure_is_shown_again(self):
        self.actor.sync(status(phase="gone", events=[ev(9, "left", "neglect")]), self.now)
        self.actor.sync(status(phase="egg", form="ghiandino", events=[ev(1, "egg_laid")]),
                        self.now)
        self.assertTrue(self.actor.visible(self.now))
        self.assertEqual(self.actor.current(), ("ghiandino", "idle"))

    def test_nothing_shown_without_spirit(self):
        self.actor.sync({"schema": 1, "phase": "none", "notices": []}, self.now)
        self.assertEqual(self.actor.scene(self.now).sprites, ())


class Hits(ActorCase):
    def test_click_zones_only_on_spirit_and_poops(self):
        poops = [{"id": 3, "x": 0.0}, {"id": 4, "x": 1.0}]
        self.actor.sync(status(poops=poops), self.now)
        scene = self.actor.scene(self.now)
        self.assertEqual([(h.kind, h.ident) for h in scene.hits],
                         [("poop", 3), ("poop", 4), ("spirit", None)])
        lo, hi = self.actor.bounds()
        self.assertEqual(scene.hit(lo, self.actor.line_y - 5).ident, 3)
        self.assertEqual(scene.hit(hi, self.actor.line_y - 5).ident, 4)
        self.assertEqual(scene.hit(960, self.actor.line_y - 30).kind, "spirit")
        self.assertIsNone(scene.hit(500, self.actor.line_y - 5))    # striscia vuota
        self.assertIsNone(scene.hit(960, 2))                          # sopra la testa
        for h in scene.hits:  # dentro la striscia
            self.assertTrue(0 <= h.x and h.x + h.w <= 1920)
            self.assertTrue(0 <= h.y and h.y + h.h <= self.actor.strip_height)

    def test_sprites_are_on_the_pixel_grid(self):
        self.actor.sync(status(), self.now)
        for _ in range(300):
            self.now += 0.05
            self.actor.tick(self.now)
            for sp in self.actor.scene(self.now).sprites:
                if sp.anim_key[0] == "char":
                    self.assertEqual((sp.x + 16 * 3) % 3, 0)

    def test_mirrored_when_walking_left(self):
        self.actor.sync(status(), self.now)
        self.actor.tick(self.now)
        self.actor.walking, self.actor.target, self.actor.facing = True, 100, -1
        sp = self.actor.scene(self.now).sprites[-1]
        self.assertTrue(sp.mirror)


class Launch(unittest.TestCase):
    ENV = {"WAYLAND_DISPLAY": "wayland-1", "LD_PRELOAD": ""}
    LIB = "libgtk4-layer-shell.so.0"

    def test_preload_needed_once(self):
        env = launch.preload_env(dict(self.ENV), self.LIB)
        self.assertEqual(env["LD_PRELOAD"], self.LIB)
        self.assertEqual(env["MORIKO_PRELOADED"], "1")
        self.assertIsNone(launch.preload_env(env, self.LIB))
        self.assertIsNone(launch.preload_env(dict(self.ENV), None))

    def test_existing_preload_is_kept(self):
        env = launch.preload_env(dict(self.ENV, LD_PRELOAD="libfoo.so"), "libx.so")
        self.assertEqual(env["LD_PRELOAD"], "libx.so libfoo.so")
        env = dict(self.ENV, LD_PRELOAD="/usr/lib/libgtk4-layer-shell.so")
        self.assertIsNone(launch.preload_env(env, self.LIB))

    def test_backend_choice(self):
        c = launch.choose_backend
        both = {"WAYLAND_DISPLAY": "wayland-1", "DISPLAY": ":0"}
        # Wayland con layer-shell: la striscia
        self.assertEqual(c(dict(both, XDG_CURRENT_DESKTOP="Hyprland"), "auto", self.LIB), "layer")
        self.assertEqual(c(dict(both, XDG_CURRENT_DESKTOP="KDE"), "auto", self.LIB), "layer")
        # GNOME (Mutter) non ha layer-shell: X11 tramite XWayland
        self.assertEqual(c(dict(both, XDG_CURRENT_DESKTOP="ubuntu:GNOME"), "auto", self.LIB), "x11")
        self.assertEqual(c(dict(both, XDG_CURRENT_DESKTOP="Pantheon"), "auto", self.LIB), "x11")
        # libreria mancante su Wayland: X11
        self.assertEqual(c(dict(both), "auto", None), "x11")
        # sessione X11 pura (XFCE, Cinnamon, MATE, i3)
        self.assertEqual(c({"DISPLAY": ":0", "XDG_CURRENT_DESKTOP": "XFCE"}, "auto", self.LIB), "x11")
        # niente di niente
        self.assertIsNone(c({}, "auto", self.LIB))
        self.assertIsNone(c({"WAYLAND_DISPLAY": "w"}, "auto", None))
        # scelte forzate
        self.assertIsNone(c({"WAYLAND_DISPLAY": "w"}, "x11", self.LIB))
        self.assertIsNone(c({"DISPLAY": ":0"}, "layer", self.LIB))
        self.assertEqual(c(dict(both), "layer", self.LIB), "layer")
        # ripiego dopo un layer-shell non supportato davvero: niente giri infiniti
        self.assertEqual(c(dict(both, MORIKO_STAGE_X11="1"), "auto", self.LIB), "x11")

    def test_no_desktop_is_a_clear_error(self):
        with mock.patch.dict(os.environ, {"WAYLAND_DISPLAY": "", "DISPLAY": ""}):
            for mode, code in (("auto", "no_desktop"), ("layer", "no_layer_shell")):
                with self.assertRaises(MorikoError) as ctx:
                    launch.run({"stage": {"mode": mode}})
                self.assertEqual(ctx.exception.code, code)

    def test_missing_gtk_is_a_clear_error(self):
        cfg = {"stage": {"mode": "x11"}}
        with mock.patch.dict("sys.modules", {"moriko.stage.gtk_stage": None}), \
                mock.patch.dict(os.environ, {"DISPLAY": ":0"}):
            os.environ.pop("GSK_RENDERER", None)
            with self.assertRaises(MorikoError) as ctx:
                launch.run(cfg)
        self.assertEqual(ctx.exception.code, "no_gui")
        self.assertNotIn("GSK_RENDERER", os.environ)  # ripristinato da mock.patch.dict
        self.assertEqual(ctx.exception.exit_code, 2)


class NoWindowsInTests(unittest.TestCase):
    def test_gtk_stage_refuses_to_open_during_tests(self):
        try:
            from moriko.stage import gtk_stage
        except (ImportError, ValueError) as exc:
            self.skipTest(f"GTK non disponibile: {exc}")
        with self.assertRaises(RuntimeError):
            gtk_stage.run({}, "x11")


class HeadRows(unittest.TestCase):
    def test_head_rows_from_real_sprites(self):
        try:
            from moriko.stage import gtk_stage
        except (ImportError, ValueError) as exc:
            self.skipTest(f"GTK non disponibile: {exc}")
        rows = gtk_stage.head_rows(sprites_mod.load(REAL))
        self.assertEqual(len(rows), sum(len(a) for a in sprites_mod.load(REAL).characters.values()))
        self.assertTrue(all(0 <= r < 32 for r in rows.values()))
        # Mokko è piccolo: la testa sta più in basso di quella di un adulto
        self.assertGreater(rows[("mokko", "idle")], rows[("kinopon", "idle")])


if __name__ == "__main__":
    unittest.main()


class Care(ActorCase):
    def start(self, **kw):
        self.actor.sync(status(events=[ev(1, "hatched")], **kw), self.now)
        self.actor.tick(self.now)

    def push(self, kind, detail="", **kw):
        nid = self.actor.last_event + 1
        self.actor.sync(status(events=[ev(nid, kind, detail)], **kw), self.now)

    def keys(self):
        return [sp.anim_key for sp in self.actor.scene(self.now).sprites]

    def test_food_appears_in_front_while_eating(self):
        self.start()
        self.actor.facing = 1
        for food in ("berry", "acorn", "dew"):
            with self.subTest(food):
                self.push("ate", food)
                self.assertEqual(self.actor.current()[1], "eat")
                scene = self.actor.scene(self.now)
                obj = [sp for sp in scene.sprites if sp.anim_key == ("obj", f"food_{food}")]
                self.assertEqual(len(obj), 1)
                char = next(sp for sp in scene.sprites if sp.anim_key[0] == "char")
                self.assertGreater(obj[0].x + 8 * 3, char.x + 16 * 3)   # davanti (guarda a destra)
                self.assertEqual(obj[0].y + 16 * 3, self.actor.line_y - 3)  # appoggiato a terra
                self.run_for(3)
                self.assertNotIn(("obj", f"food_{food}"), self.keys())

    def test_food_in_front_follows_facing(self):
        self.start()
        self.actor.facing = -1
        self.push("ate", "berry")
        scene = self.actor.scene(self.now)
        char = next(sp for sp in scene.sprites if sp.anim_key[0] == "char")
        food = next(sp for sp in scene.sprites if sp.anim_key == ("obj", "food_berry"))
        self.assertLess(food.x, char.x + 16 * 3 - 8 * 3)

    def test_refused_food_is_shown_with_sad_face(self):
        self.start()
        self.push("refused", "acorn")
        self.assertEqual(self.actor.current()[1], "sad")
        self.assertIn(("obj", "food_acorn"), self.keys())

    def test_unknown_food_detail_shows_nothing_extra(self):
        self.start()
        self.push("ate", "pizza")
        self.assertEqual(len(self.keys()), 1)

    def test_medicine_then_cured(self):
        self.start(animation="sick")
        self.push("medicine", animation="sick")
        self.assertIn(("obj", "medicine"), self.keys())
        self.push("cured")
        self.assertEqual(self.actor.current()[1], "happy")
        self.assertIn(("obj", "heart"), self.keys())

    def test_cleaning_makes_it_happy(self):
        self.start()
        self.push("cleaned", "all")
        self.assertEqual(self.actor.current()[1], "happy")


class ShowerDrag(ActorCase):
    def setUp(self):
        super().setUp()
        self.actor.sync(status(events=[ev(1, "hatched")]), self.now)
        self.actor.tick(self.now)
        self.actor.sync(status(events=[ev(2, "shower_offered")]), self.now)

    def drag_to_spirit(self):
        sh = self.actor.shower_hit()
        self.assertTrue(self.actor.begin_shower_drag(sh.x + 5, sh.y + 5))
        target = self.actor.char_hit()
        self.actor.drag_shower(target.x + 5, target.y - 20)

    def test_shower_appears_is_clickable_and_stops_walking(self):
        sh = self.actor.shower_hit()
        self.assertIsNotNone(sh)
        self.assertEqual(sh.y, 0)
        scene = self.actor.scene(self.now)
        self.assertIn("shower", [h.kind for h in scene.hits])
        self.assertIn(("obj", "shower"), [sp.anim_key for sp in scene.sprites])
        x0 = self.actor.x
        self.run_for(20)
        self.assertEqual(self.actor.x, x0)          # resta fermo: facile da raggiungere
        self.assertFalse(self.actor.shower_over_spirit())

    def test_dragging_over_him_asks_for_a_bath_once(self):
        self.drag_to_spirit()
        self.assertTrue(self.actor.shower_over_spirit())
        self.run_for(0.5)
        self.assertFalse(self.actor.take_bathe_request())
        self.run_for(0.7)
        self.assertTrue(self.actor.take_bathe_request())
        self.assertFalse(self.actor.take_bathe_request())   # una volta sola
        self.actor.sync(status(events=[ev(3, "bathed")]), self.now)
        self.assertIsNone(self.actor.shower)
        self.assertEqual(self.actor.current()[1], "bathe")

    def test_drag_is_clamped_inside_the_strip(self):
        sh = self.actor.shower_hit()
        self.actor.begin_shower_drag(sh.x + 1, sh.y + 1)
        self.actor.drag_shower(-500, -500)
        self.assertEqual((self.actor.shower.x, self.actor.shower.y), (0, 0))
        self.actor.drag_shower(99999, 99999)
        sh = self.actor.shower_hit()
        self.assertEqual(sh.x + sh.w, 1920)
        self.assertEqual(sh.y + sh.h, self.actor.strip_height)

    def test_press_outside_shower_does_not_grab_it(self):
        self.assertFalse(self.actor.begin_shower_drag(5, self.actor.strip_height - 1))

    def test_unused_shower_disappears(self):
        self.run_for(61)
        self.assertIsNone(self.actor.shower)

    def test_not_expired_while_held(self):
        sh = self.actor.shower_hit()
        self.actor.begin_shower_drag(sh.x + 1, sh.y + 1)
        self.run_for(65)
        self.assertIsNotNone(self.actor.shower)
        self.actor.end_shower_drag(self.now)
        self.run_for(11)
        self.assertIsNone(self.actor.shower)

    def test_falling_asleep_or_leaving_removes_it(self):
        self.actor.sync(status(animation="sleep", events=[ev(2, "shower_offered")]) | {"asleep": True},
                        self.now)
        self.assertIsNone(self.actor.shower)


class GuessOnStage(ActorCase):
    def setUp(self):
        super().setUp()
        self.actor.guess_rounds = 3
        self.actor.sync(status(events=[ev(1, "hatched")]), self.now)
        self.run_for(3)
        self.push("game_offered", "guess")

    def push(self, kind, detail="", **kw):
        nid = self.actor.last_event + 1
        self.actor.sync(status(events=[ev(nid, kind, detail)], **kw), self.now)

    def char(self):
        return next(sp for sp in self.actor.scene(self.now).sprites if sp.anim_key[0] == "char")

    def click(self, side):
        hit = self.actor.char_hit()
        x = hit.x + 2 if side == "left" else hit.x + hit.w - 2
        return self.actor.guess_click(x)

    def play_round(self, side, looked):
        self.assertTrue(self.click(side))
        self.assertEqual(self.actor.take_guess_request(), side)
        self.assertIsNone(self.actor.take_guess_request())
        self.push("guessed", f"{looked}_{'win' if side == looked else 'lose'}")
        sp = self.char()
        self.assertEqual((sp.anim_key, sp.frame, sp.mirror),
                         (("char", "mokko/look"), 0 if looked == "left" else 2, False))
        self.run_for(1.3)
        self.assertEqual(self.actor.current()[1], "happy" if side == looked else "sad")
        self.run_for(1.1)

    def test_waits_facing_you_and_does_not_wander(self):
        sp = self.char()
        self.assertEqual((sp.anim_key, sp.frame), (("char", "mokko/look"), 1))
        x = self.actor.x
        self.run_for(20)
        self.assertEqual(self.actor.x, x)

    def test_full_game_good_ends_with_heart(self):
        self.play_round("left", "left")
        self.play_round("right", "left")
        self.play_round("right", "right")
        self.assertIsNone(self.actor.guess)
        self.assertEqual(self.actor.current()[1], "happy")
        self.assertIn(("obj", "heart"), [s.anim_key for s in self.actor.scene(self.now).sprites])

    def test_bad_game_ends_sad(self):
        for _ in range(3):
            self.play_round("left", "right")
        self.assertIsNone(self.actor.guess)
        self.assertEqual(self.actor.current()[1], "sad")

    def test_clicks_while_busy_are_swallowed_not_pets(self):
        self.click("left")
        self.assertTrue(self.click("right"))           # in attesa: niente secondo turno
        self.assertEqual(self.actor.take_guess_request(), "left")
        self.assertIsNone(self.actor.take_guess_request())

    def test_no_click_ends_the_game(self):
        self.run_for(31)
        self.assertIsNone(self.actor.guess)
        self.assertFalse(self.click("left"))           # di nuovo: il clic è una carezza

    def test_sleep_or_sickness_cancels(self):
        self.actor.sync(status(events=[]) | {"sick": True}, self.now)
        self.assertIsNone(self.actor.guess)

    def test_round_from_cli_just_turns(self):
        self.actor.cancel_guess()
        self.push("guessed", "right_lose")
        sp = self.char()
        self.assertEqual((sp.anim_key, sp.frame), (("char", "mokko/look"), 2))
        self.run_for(1.5)
        self.assertNotEqual(self.actor.current()[1], "look")

    def test_garbage_detail_is_ignored(self):
        self.push("guessed", "up_win")
        self.assertEqual(self.actor.guess.phase, "ask")


class BallGame(ActorCase):
    def setUp(self):
        super().setUp()
        self.actor.tall_height = 540
        self.actor.sync(status(events=[ev(1, "hatched")]), self.now)
        self.run_for(3)
        self.actor.sync(status(events=[ev(2, "game_offered", "ball")]), self.now)

    def test_ball_starts_inside_the_tall_strip(self):
        b = self.actor.ball
        self.assertGreater(b.y, 0)
        self.assertLess(b.y, self.actor.line_y)

    def test_strip_grows_only_while_playing(self):
        self.assertEqual(self.actor.strip_height, 540)
        self.assertEqual(self.actor.line_y, 540 - 2 * 3)
        self.actor.cancel_games()
        self.assertEqual(self.actor.strip_height, self.actor.base_height)

    def test_ball_falls_bounces_and_rests_on_the_ground(self):
        r = self.actor._ball_r()
        self.actor.x = 300                       # lontano: non la ribatte
        self.actor.ball.x = 1500
        self.actor.walk_speed = 0.001
        self.run_for(6)
        b = self.actor.ball
        self.assertAlmostEqual(b.y, self.actor.line_y - r)
        self.assertEqual((b.vx, b.vy), (0.0, 0.0))

    def test_he_chases_and_kicks_it(self):
        self.run_for(8)
        b = self.actor.ball
        self.assertGreater(b.hits, 0)
        self.assertGreaterEqual(b.y, 0)          # mai fuori dalla striscia
        self.assertLessEqual(b.x, 1920)

    def test_throw_uses_mouse_speed_but_is_capped(self):
        b = self.actor.ball
        self.assertTrue(self.actor.begin_ball_drag(b.x, b.y, self.now))
        self.actor.drag_ball(b.x + 1000, b.y - 1000, self.now + 0.01)   # lancio assurdo
        self.actor.release_ball(self.now + 0.01)
        import math
        self.assertLessEqual(math.hypot(b.vx, b.vy), 400 * 3 + 1e-6)
        self.assertGreater(b.vx, 0)
        self.assertLess(b.vy, 0)

    def test_drag_is_clamped_to_the_strip(self):
        b = self.actor.ball
        self.actor.begin_ball_drag(b.x, b.y, self.now)
        self.actor.drag_ball(-999, 99999, self.now + 0.05)
        r = self.actor._ball_r()
        self.assertEqual((b.x, b.y), (r, self.actor.line_y - r))

    def test_press_away_from_ball_does_not_grab(self):
        self.assertFalse(self.actor.begin_ball_drag(0, 0, self.now))

    def test_game_ends_and_reports_hits_once(self):
        self.run_for(61)
        self.assertIsNone(self.actor.ball)
        game, hits = self.actor.take_play_result()
        self.assertEqual(game, "ball")
        self.assertGreaterEqual(hits, 0)
        self.assertIsNone(self.actor.take_play_result())
        self.assertEqual(self.actor.strip_height, self.actor.base_height)

    def test_idle_ball_ends_early(self):
        self.actor.x, self.actor.ball.x = 300, 1500
        self.actor.walk_speed = 0.001
        for _ in range(400):
            self.run_for(0.05)
            if self.actor.ball is None:
                break
        self.assertIsNone(self.actor.ball)
        self.assertEqual(self.actor.take_play_result(), ("ball", 0))
        self.assertEqual(self.actor.current()[1], "sad")

    def test_falling_asleep_cancels_without_score(self):
        self.actor.sync(status(animation="sleep", events=[]) | {"asleep": True}, self.now)
        self.assertIsNone(self.actor.ball)
        self.assertIsNone(self.actor.take_play_result())

    def test_ball_is_drawn_and_clickable(self):
        scene = self.actor.scene(self.now)
        self.assertIn(("obj", "ball"), [s.anim_key for s in scene.sprites])
        self.assertIn("ball", [h.kind for h in scene.hits])
        for sp in scene.sprites:
            self.assertEqual(sp.angle % 90, 0)


class CatchGame(ActorCase):
    def setUp(self):
        super().setUp()
        self.actor.tall_height = 540
        self.actor.sync(status(events=[ev(1, "hatched")]), self.now)
        self.run_for(3)
        self.actor.sync(status(events=[ev(2, "game_offered", "catch")]), self.now)

    def test_band_lets_the_mouse_steer_him(self):
        band = self.actor.band_hit()
        self.assertEqual((band.x, band.w), (0, 1920))
        self.assertIn("band", [h.kind for h in self.actor.scene(self.now).hits])
        self.actor.steer(200)
        self.run_for(5)
        lo, _ = self.actor.bounds()
        self.assertAlmostEqual(self.actor.x, max(lo, 200), delta=7)

    def test_items_fall_and_only_caught_ones_score(self):
        from moriko.stage.actor import Falling
        c = self.actor.catch
        c.next_spawn = 1e18                       # niente cadute casuali
        c.items = [Falling("acorn", self.actor.x, 10, 200, self.now),
                   Falling("leaf", 100, 10, 200, self.now)]
        self.actor.x = 900
        c.items[0].x = 900
        self.run_for(4)
        self.assertEqual(c.points, 3)            # la ghianda presa vale 3, la foglia è caduta
        self.assertEqual(c.items, [])

    def test_game_ends_reports_points_and_shrinks(self):
        self.actor.steer(960)
        self.run_for(40)
        self.assertIsNone(self.actor.catch)
        game, points = self.actor.take_play_result()
        self.assertEqual(game, "catch")
        self.assertGreaterEqual(points, 0)
        self.assertEqual(self.actor.strip_height, self.actor.base_height)

    def test_offering_another_game_replaces_this_one(self):
        self.actor.sync(status(events=[ev(3, "game_offered", "ball")]), self.now)
        self.assertIsNone(self.actor.catch)
        self.assertIsNotNone(self.actor.ball)
        self.assertIsNone(self.actor.take_play_result())   # interrotta: niente punteggio


class EvolutionCeremony(ActorCase):
    def setUp(self):
        super().setUp()
        self.actor.sync(status(events=[ev(1, "hatched")]), self.now)
        self.run_for(3)
        self.actor.sync(status(phase="adult", form="hotaruppi",
                               events=[ev(2, "evolved", "mokkun_hotaruppi")]), self.now)

    def char(self):
        return next(sp for sp in self.actor.scene(self.now).sprites if sp.anim_key[0] == "char")

    def test_old_form_spins_then_flash_then_new_form_with_hearts(self):
        self.assertEqual(self.char().anim_key, ("char", "mokkun/idle"))
        mirrors = set()
        x = self.actor.x
        for _ in range(40):
            self.run_for(0.05)
            mirrors.add(self.char().mirror)
        self.assertEqual(mirrors, {True, False})            # gira
        self.assertEqual(self.actor.x, x)                    # resta fermo
        self.run_for(2.4 - 2.0 + 0.25)
        glow = self.actor.scene(self.now).glow
        self.assertIsNotNone(glow)
        self.assertGreater(glow[3], 0.5)                      # il lampo
        self.run_for(0.6)
        self.assertEqual(self.char().anim_key, ("char", "hotaruppi/happy"))
        hearts = [s for s in self.actor.scene(self.now).sprites if s.anim_key == ("obj", "heart")]
        self.assertEqual(len(hearts), 5)
        self.assertIsNone(self.actor.scene(self.now).glow)
        self.run_for(3)
        self.assertIsNone(self.actor.evolution)

    def test_mature_and_garbage_are_just_a_happy_reaction(self):
        for i, detail in enumerate(("mature", "mokkun_unicorno", "kinopon_kinopon"), start=3):
            self.actor.evolution = None
            self.actor.sync(status(events=[ev(i, "evolved", detail)]), self.now)
            self.assertIsNone(self.actor.evolution)
            self.assertEqual(self.actor.current()[1], "happy")

    def test_ceremony_interrupts_games(self):
        self.run_for(6)
        self.actor.tall_height = 540
        self.actor.sync(status(events=[ev(3, "game_offered", "ball")]), self.now)
        self.actor.sync(status(events=[ev(4, "evolved", "mokko_mokkun")]), self.now)
        self.assertIsNone(self.actor.ball)
        self.assertIsNone(self.actor.take_play_result())


class SystemReactions(ActorCase):
    def setUp(self):
        super().setUp()
        self.actor.sync(status(events=[ev(1, "hatched")]), self.now)
        self.run_for(1)

    def char(self):
        return next(sp for sp in self.actor.scene(self.now).sprites if sp.anim_key[0] == "char")

    def objs(self):
        return [sp.anim_key[1] for sp in self.actor.scene(self.now).sprites
                if sp.anim_key[0] == "obj"]

    def test_music_makes_it_happy_with_hearts(self):
        self.actor.music = True
        self.actor.walking = False
        self.actor.pause_until = self.now + 100
        self.now = 3000.5                        # dentro la finestra del cuoricino
        self.assertEqual(self.char().anim_key, ("char", "mokko/dance"))
        self.assertIn("heart", self.objs())
        self.now = 3002.0                        # fuori: niente cuore
        self.assertNotIn("heart", self.objs())

    def test_no_dance_when_asleep_sick_or_busy(self):
        self.actor.music = True
        self.actor.pause_until = self.now + 100
        for kw in ({"animation": "sleep"}, {"animation": "sick"}):
            st = status(**kw)
            st["asleep"] = kw["animation"] == "sleep"
            st["sick"] = kw["animation"] == "sick"
            self.actor.sync(st, self.now)
            self.assertFalse(self.actor.dancing())
            self.assertNotEqual(self.char().anim_key[1], "happy")
        self.actor.sync(status(), self.now)
        self.actor.music = False
        self.assertFalse(self.actor.dancing())

    def test_reactions_change_no_needs(self):
        # solo scena: il palco non riceve nulla da mandare al motore
        self.actor.music = True
        self.run_for(10)
        self.assertIsNone(self.actor.take_play_result())
        self.assertFalse(self.actor.take_bathe_request())

    def test_fullscreen_hides_and_stops_games(self):
        nid = self.actor.last_event + 1
        self.actor.sync(status(events=[ev(nid, "game_offered", "guess")]), self.now)
        self.assertIsNotNone(self.actor.guess)
        self.actor.set_hidden(True)
        self.assertIsNone(self.actor.guess)
        scene = self.actor.scene(self.now)
        self.assertEqual(scene.sprites, ())
        self.assertEqual(scene.hits, ())         # nessun clic catturato sopra il gioco
        self.actor.set_hidden(False)
        self.assertTrue(self.actor.scene(self.now).sprites)

    def test_music_keeps_it_in_place(self):
        self.actor.walking = False
        self.actor.music = True
        x = self.actor.x
        self.run_for(30)
        self.assertEqual(self.actor.x, x)
        self.actor.music = False
        self.run_for(30)
        self.assertNotEqual(self.actor.x, x)


class TallerWindow(ActorCase):
    def test_feet_stay_at_the_bottom_of_a_taller_window(self):
        self.actor.sync(status(events=[ev(1, "hatched")]), self.now)
        base = self.actor.line_y
        hit = self.actor.char_hit()
        self.actor.extra_height = 500
        self.assertEqual(self.actor.line_y, base + 500)
        self.assertEqual(self.actor.char_hit().y, hit.y + 500)   # clic e disegno insieme


def needs(**kw):
    base = {"satiety": 80, "happiness": 80, "hygiene": 80, "energy": 80, "health": 100}
    base.update(kw)
    return base


class IdleGestures(ActorCase):
    """Tra una passeggiata e l'altra fa piccoli gesti: si guarda intorno, saluta..."""

    def live(self, st, seconds=600):
        self.actor.sync(st, self.now)
        seen = {}
        end = self.now + seconds
        while self.now < end:
            self.now += 0.05
            self.actor.tick(self.now)
            if self.actor.fidget:
                seen[self.actor.fidget] = seen.get(self.actor.fidget, 0) + 1
                self.assertFalse(self.actor.walking)          # mai mentre cammina
        return seen

    def test_gestures_happen_and_use_real_animations(self):
        st = dict(status(), needs=needs())
        seen = self.live(st)
        self.assertTrue({"look", "wave", "turn", "hop"} <= set(seen), seen)
        self.assertNotIn("doze", seen)                    # non è stanco
        self.assertNotIn("huff", seen)

    def test_shows_the_gesture_animation_then_walks_again(self):
        self.actor.sync(dict(status(), needs=needs()), self.now)
        self.actor.tick(self.now)
        self.actor.walking = False
        self.actor.fidget_at = self.now
        self.actor.rng = random.Random(3)
        self.actor.tick(self.now + 0.01)
        name = self.actor.fidget
        self.assertIsNotNone(name)
        if name != "turn":
            self.assertEqual(self.actor.current()[1], FIDGETS[name][0])
        walked = False
        for _ in range(int(15 / 0.05)):                  # il gesto finisce e riparte a camminare
            self.now += 0.05
            self.actor.tick(self.now)
            walked = walked or self.actor.walking
        self.assertTrue(walked)

    def test_weights_follow_needs_and_character(self):
        a = self.actor
        a.sync(dict(status(), needs=needs(energy=20, happiness=30)), self.now)
        w = a.fidget_weights()
        self.assertIn("doze", w)
        self.assertNotIn("hop", w)
        a.sync(dict(status(phase="adult", form="karepachi"), needs=needs()), self.now)
        w = a.fidget_weights()
        self.assertGreater(w["huff"], 0)
        self.assertLess(w["wave"], 1.0)

    def test_tired_spirit_dozes_with_zzz(self):
        a = self.actor
        a.sync(dict(status(), needs=needs(energy=10)), self.now)
        a.tick(self.now)
        a.rng = random.Random(0)
        for _ in range(50):                              # finché non sonnecchia
            a.override, a.fidget_at, a.walking = None, self.now, False
            a.tick(self.now)
            if a.fidget == "doze":
                break
        self.assertEqual(a.fidget, "doze")
        names = [s.anim_key[1] for s in a.scene(self.now).sprites]
        self.assertIn("zzz", names)

    def test_no_gestures_while_busy_hidden_or_with_music(self):
        a = self.actor
        for setup in (lambda: setattr(a, "music", True),
                      lambda: a.set_hidden(True)):
            a.music, a.hidden = False, False
            a.override = None
            setup()
            seen = self.live(dict(status(), needs=needs()), seconds=120)
            self.assertEqual(seen, {})
        a.music, a.hidden = False, False
        seen = self.live(dict(status(animation="sad"), needs=needs()), seconds=120)
        self.assertEqual(seen, {})                       # triste: resta fermo, niente gesti

    def test_away_spirit_is_not_on_the_desktop(self):
        a = self.actor
        a.sync(dict(status(), needs=needs(), away=True), self.now)
        self.assertFalse(a.visible(self.now))
        self.assertEqual(a.scene(self.now).sprites, ())


class NewGestures(ActorCase):
    """Sbadiglio, stiracchiata, seduto, starnuto, grattatina, ballo (seconda serie di sprite)."""

    def test_every_form_has_the_new_animations(self):
        for form in ("mokko", "mokkun", "hotaruppi", "kinopon", "karepachi"):
            for anim in ("yawn", "stretch", "sit", "sneeze", "scratch", "dance"):
                self.assertTrue(self.sprites.has(form, anim), (form, anim))
                a = self.sprites.anim(form, anim)
                self.assertEqual((a.width, a.height), (32, 32))

    def test_gestures_follow_needs(self):
        a = self.actor
        a.sync(dict(status(), needs=needs()), self.now)
        w = a.fidget_weights()
        self.assertIn("stretch", w)
        self.assertIn("sit", w)
        for g in ("yawn", "sneeze", "scratch"):
            self.assertNotIn(g, w)                # sta benone: niente di questo
        a.sync(dict(status(), needs=needs(energy=50, hygiene=30, happiness=40)), self.now)
        w = a.fidget_weights()
        for g in ("yawn", "sneeze", "scratch"):
            self.assertIn(g, w)
        self.assertNotIn("hop", w)

    def test_new_gestures_show_their_animation(self):
        seen = set()
        a = self.actor
        a.sync(dict(status(), needs=needs(energy=50, hygiene=30, happiness=40)), self.now)
        a.tick(self.now)
        for seed in range(200):
            a.rng = random.Random(seed)
            a.override, a.walking, a.fidget_at = None, False, self.now
            a.tick(self.now)
            if a.fidget and FIDGETS[a.fidget][0]:
                self.assertEqual(a.current()[1], FIDGETS[a.fidget][0])
                seen.add(a.fidget)
        self.assertTrue({"yawn", "stretch", "sit", "sneeze", "scratch"} <= seen, seen)

    def test_falls_asleep_yawning_and_wakes_up_stretching(self):
        a = self.actor
        a.sync(status(), self.now)
        a.sync(status(animation="sleep", events=[ev(1, "fell_asleep")]), self.now)
        self.assertEqual(a.current()[1], "yawn")
        self.now += 2
        a.tick(self.now)
        self.assertEqual(a.current()[1], "sleep")
        a.sync(status(events=[ev(1, "fell_asleep"), ev(2, "woke_up")]), self.now)
        self.assertEqual(a.current()[1], "stretch")

    def test_old_sprite_sets_without_new_animations_still_work(self):
        meta = json.loads((REAL / "sprites.json").read_text())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "sprites"
            shutil.copytree(REAL, root)
            for form in meta["characters"]:
                for anim in ("yawn", "stretch", "sit", "sneeze", "scratch", "dance"):
                    meta["characters"][form]["animations"].pop(anim, None)
            (root / "sprites.json").write_text(json.dumps(meta))
            old = sprites_mod.load(root)
            a = Actor(old, scale=3, rng=random.Random(1))
            a.resize(1920)
            a.sync(dict(status(), needs=needs(energy=30, hygiene=20, happiness=30)), self.now)
            self.assertFalse({"yawn", "stretch", "sit", "sneeze", "scratch"} & set(a.fidget_weights()))
            a.music = True
            a.tick(self.now)
            self.assertEqual(a.current()[1], "happy")     # balla col vecchio saltello
            a.music = False
            a.sync(dict(status(), events=[ev(1, "woke_up")]), self.now)
            self.assertEqual(a.current()[1], "happy")     # stiracchiata -> saltello
            a.scene(self.now)
