import unittest

from moriko.errors import MorikoError
from moriko.ui import viewmodel as vm
from moriko.i18n import Texts
from moriko.state import from_dict

from tests.test_engine import EngineCase


class Nap(EngineCase):
    def tired(self, energy=40):
        s = self.hatch()
        s.needs["energy"] = float(energy)
        return s

    def test_nap_recovers_energy_and_wakes_up(self):
        s = self.tired(40)
        self.assertEqual(self.engine.nap(s), 30)
        self.assertTrue(s.asleep)
        self.assertEqual(s.events[-1]["type"], "napped")
        self.assertEqual(self.engine.status(s)["animation"], "sleep")
        self.clock.advance(minutes=31)
        self.engine.advance(s)
        self.assertFalse(s.asleep)
        self.assertIsNone(s.nap_until)
        self.assertEqual(s.events[-1]["type"], "woke_up")
        # 25 recuperati in 30 minuti (il pisolino non consuma energia)
        self.assertAlmostEqual(s.needs["energy"], 65, delta=1)

    def test_light_does_not_matter_and_no_light_alert(self):
        s = self.tired(40)
        self.engine.nap(s)
        self.assertNotIn("light", self.engine.alerts(s))
        self.engine.set_light(s, False)
        self.clock.advance(minutes=31)
        self.engine.advance(s)
        self.assertAlmostEqual(s.needs["energy"], 65, delta=1)

    def test_not_when_rested(self):
        s = self.tired(80)
        with self.assertRaises(MorikoError) as ctx:
            self.engine.nap(s)
        self.assertEqual(ctx.exception.code, "not_tired")
        self.assertFalse(s.asleep)

    def test_actions_while_napping_say_minutes_left(self):
        s = self.tired(30)
        self.engine.nap(s)
        self.clock.advance(minutes=10)
        for fn in (lambda: self.engine.feed(s, "berry"), lambda: self.engine.nap(s)):
            with self.assertRaises(MorikoError) as ctx:
                fn()
            self.assertEqual((ctx.exception.code, ctx.exception.values["minutes"]),
                             ("napping", 20))
        self.engine.set_light(s, False)          # luce e pulizia si possono fare

    def test_nap_into_the_night_keeps_sleeping(self):
        import datetime as dt
        s = self.hatch()
        local = self.clock.local(self.clock.now())
        target = local.replace(hour=22, minute=15, second=0, microsecond=0)   # sonno alle 22:30
        if target <= local:
            target += dt.timedelta(days=1)
        self.clock.advance((target - local).total_seconds())
        self.engine.advance(s)
        self.assertFalse(s.asleep)
        s.needs["energy"] = 30.0
        self.engine.nap(s)
        self.clock.advance(minutes=31)
        self.engine.advance(s)
        self.assertTrue(s.asleep)                 # finito il pisolino è notte: continua a dormire
        self.assertIsNone(s.nap_until)
        self.assertIn("light", self.engine.alerts(s))

    def test_state_roundtrip_and_tampering(self):
        s = self.tired(30)
        self.engine.nap(s)
        d = s.to_dict()
        self.assertEqual(from_dict(d).nap_until, s.nap_until)
        for bad in ({"asleep": False}, {"nap_until": s.last_tick + 10 * 3600},
                    {"nap_until": "soon"}, {"nap_until": float("nan")}):
            with self.assertRaises(Exception):
                from_dict({**d, **bad})
        old = dict(d)
        old.pop("nap_until")                      # stato salvato prima del pisolino
        self.assertIsNone(from_dict(old).nap_until)

    def test_view_offers_nap_by_day_and_light_by_night(self):
        t = Texts("it")
        s = self.tired(40)
        v = vm.build(self.engine.status(s), t, self.cfg, self.clock.now())
        nap = next(a for a in v.actions if a.id == "nap")
        self.assertTrue(nap.enabled)
        self.engine.nap(s)
        v = vm.build(self.engine.status(s), t, self.cfg, self.clock.now())
        nap = next(a for a in v.actions if a.id == "nap")
        self.assertFalse(nap.enabled)
        self.assertIn("30 min", v.message)
        self.assertEqual(v.sky, vm.sky(self.cfg, self.clock.now()))   # di giorno resta giorno
        self.assertEqual(vm.result_message(("nap",), 30, t),
                         "Si accoccola per un pisolino di 30 minuti.")
