import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
os.environ["FLIPTIMER_NO_HELPER"] = "1"

from fliptimer import store  # noqa: E402


class Durations(unittest.TestCase):
    def test_parse(self):
        p = store.parse_duration
        self.assertEqual(p("5"), 300)
        self.assertEqual(p("4:30"), 270)
        self.assertEqual(p("1:20:00"), 4800)
        self.assertEqual(p("1h20m"), 4800)
        self.assertEqual(p("90s"), 90)
        self.assertEqual(p("2m30s"), 150)
        self.assertEqual(p("1.5h"), 5400)
        self.assertEqual(p("10 min"), 600)
        for bad in ("", "soon", "4:75", "0", "25h", "h"):
            self.assertIsNone(p(bad), bad)

    def test_fmt(self):
        self.assertEqual(store.fmt(59), "0:59")
        self.assertEqual(store.fmt(3725), "1:02:05")
        self.assertEqual(store.fmt(83.46, tenths=True), "1:23.4")
        self.assertEqual(store.short_name(90), "1M 30S")
        self.assertEqual(store.short_name(3600), "1 HOUR")
        self.assertEqual(store.short_name(300), "5 MIN")


class Rules(unittest.TestCase):
    def test_countdown_fires_once(self):
        st = store.empty()
        t = store.add_timer(st, 100.0, "tea", 60)
        self.assertEqual(store.next_due(st), 160.0)
        self.assertEqual(store.tick(st, 159.0), [])
        ev = store.tick(st, 160.5)
        self.assertEqual([e["detail"] for e in ev], ["TEA"])
        self.assertEqual(t["state"], "done")
        self.assertEqual(store.tick(st, 200.0), [])
        self.assertIsNone(store.next_due(st))

    def test_pause_resume_nudge(self):
        st = store.empty()
        t = store.add_timer(st, 0.0, "x", 120)
        store.pause_timer(t, 30.0)
        self.assertEqual(store.remaining(t, 999.0), 90.0)
        store.nudge_timer(t, 40.0, 60)
        self.assertEqual(store.remaining(t, 40.0), 150.0)
        store.start_timer(t, 50.0)
        self.assertEqual(t["end"], 200.0)
        store.nudge_timer(t, 60.0, -600)
        self.assertEqual(store.remaining(t, 60.0), 1.0)

    def test_pomodoro_cycle(self):
        st = store.empty()
        p = st["pomo"]
        p.update(work=10, short=2, long=5, every=2, left=10.0)
        store.pomo_toggle(p, 0.0)
        kinds = []
        t = 0.0
        for _ in range(4):
            t = p["end"]
            kinds += [(e["title"], p["phase"]) for e in store.tick(st, t)]
        self.assertEqual([k[1] for k in kinds], ["short", "work", "long", "work"])
        self.assertEqual(p["count"], 0)
        self.assertEqual(p["today"], 2)

    def test_stopwatch_laps(self):
        w = store.empty()["watch"]
        store.watch_toggle(w, 10.0)
        store.watch_lap(w, 15.0)
        store.watch_lap(w, 22.0)
        store.watch_toggle(w, 30.0)
        self.assertEqual(store.watch_elapsed(w, 99.0), 20.0)
        self.assertEqual(store.lap_times(w), [5.0, 7.0])


class File(unittest.TestCase):
    def test_roundtrip(self):
        s = store.Store(tempfile.mkdtemp())
        with s.edit() as st:
            store.add_timer(st, 0.0, "a", 5)
        self.assertEqual(s.load()["timers"][0]["name"], "A")
        self.assertIsNone(store.helper_pid(s.dir))


if __name__ == "__main__":
    unittest.main()
