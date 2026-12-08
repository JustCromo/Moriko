import json
import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

from moriko.stage import system

MONS = [{"name": "eDP-1", "focused": True, "activeWorkspace": {"id": 1},
         "specialWorkspace": {"id": 0}},
        {"name": "HDMI-A-1", "focused": False, "activeWorkspace": {"id": 4},
         "specialWorkspace": {"id": -98}}]


def wss(*full):
    return [{"id": i, "hasfullscreen": i in full} for i in (1, 2, 4, -98)]


class Fullscreen(unittest.TestCase):
    def test_own_monitor(self):
        self.assertTrue(system.fullscreen_on(MONS, wss(1), "eDP-1"))
        self.assertFalse(system.fullscreen_on(MONS, wss(4), "eDP-1"))
        self.assertTrue(system.fullscreen_on(MONS, wss(4), "HDMI-A-1"))

    def test_hidden_workspace_does_not_count(self):
        self.assertFalse(system.fullscreen_on(MONS, wss(2), "eDP-1"))

    def test_special_workspace_counts(self):
        self.assertTrue(system.fullscreen_on(MONS, wss(-98), "HDMI-A-1"))

    def test_unknown_or_empty_monitor_uses_focused(self):
        self.assertTrue(system.fullscreen_on(MONS, wss(1), ""))
        self.assertTrue(system.fullscreen_on(MONS, wss(1), "DP-9"))

    def test_garbage_is_not_fullscreen(self):
        for mons, ws in ((None, []), ({}, {}), ([1, "x"], wss(1)), (MONS, [None, 3]),
                         ([{"name": "eDP-1", "activeWorkspace": "1"}], wss(1)),
                         (MONS, [{"id": 1, "hasfullscreen": "yes"}])):
            self.assertFalse(system.fullscreen_on(mons, ws, "eDP-1"))

    def test_any_playing(self):
        self.assertTrue(system.any_playing(["Paused", "Playing"]))
        self.assertFalse(system.any_playing(["Paused", "Stopped", "playing"]))
        self.assertFalse(system.any_playing([]))


class HyprSocket(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_socket_path(self):
        env = {"HYPRLAND_INSTANCE_SIGNATURE": "abc_1", "XDG_RUNTIME_DIR": "/run/user/7"}
        self.assertEqual(system.hypr_socket(env), Path("/run/user/7/hypr/abc_1/.socket.sock"))
        for bad in ("", "../x", "a/b", ".hidden", "x" * 300):
            self.assertIsNone(system.hypr_socket({"HYPRLAND_INSTANCE_SIGNATURE": bad}))
        self.assertIsNone(system.hypr_socket({}))

    def serve(self, replies, delay=0.0):
        path = self.dir / "s.sock"
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(str(path))
        srv.listen(4)
        self.addCleanup(srv.close)

        def loop():
            for _ in range(len(replies)):
                try:
                    conn, _ = srv.accept()
                except OSError:
                    return
                with conn:
                    cmd = conn.recv(100).decode()
                    time.sleep(delay)
                    try:
                        conn.sendall(replies[cmd])
                    except OSError:
                        pass
        threading.Thread(target=loop, daemon=True).start()
        return path

    def test_query_real_socket(self):
        path = self.serve({"j/monitors": json.dumps(MONS).encode(),
                           "j/workspaces": json.dumps(wss(1)).encode()})
        self.assertTrue(system.hypr_fullscreen(path, "eDP-1"))

    def test_broken_json_is_unknown(self):
        path = self.serve({"j/monitors": b"{nope", "j/workspaces": b"\xff\xfe"})
        self.assertIsNone(system.hypr_fullscreen(path, "eDP-1"))

    def test_missing_or_slow_socket_is_unknown(self):
        self.assertIsNone(system.hypr_fullscreen(self.dir / "none.sock"))
        path = self.serve({"j/monitors": b"[]"}, delay=1.0)
        t = time.monotonic()
        self.assertIsNone(system.hypr_query(path, "j/monitors", timeout=0.1))
        self.assertLess(time.monotonic() - t, 0.8)

    def test_huge_reply_is_ignored(self):
        path = self.serve({"j/monitors": b"[" + b" " * (system.MAX_REPLY + 10) + b"]"})
        self.assertIsNone(system.hypr_query(path, "j/monitors", timeout=2))
