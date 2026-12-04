import unittest

from flipterm.keys import ctrl_of, with_modifier
from flipterm.term import Stream, TermScreen


def screen(cols=10, rows=3):
    s = TermScreen(cols, rows)
    return s, Stream(s)


class TestScreen(unittest.TestCase):
    def test_scrollback(self):
        s, st = screen()
        st.feed(b"a\r\nb\r\nc\r\nd\r\ne")
        self.assertEqual(["a", "b"], ["".join(l[x].data for x in sorted(l)) for l in s.history])
        self.assertEqual("c", s.display[0].strip())

    def test_alt_screen_restores(self):
        s, st = screen()
        st.feed(b"$ htop")
        st.feed(b"\x1b[?1049h\x1b[2Jtop stuff\r\n\r\n\r\nmore")
        self.assertIn("more", "".join(s.display))
        self.assertEqual(0, len(s.history))          # full-screen apps don't fill the scrollback
        st.feed(b"\x1b[?1049l")
        self.assertEqual("$ htop", s.display[0].strip())
        self.assertEqual(6, s.cursor.x)

    def test_resize_keeps_cursor_line(self):
        s, st = screen(10, 5)
        st.feed(b"1\r\n2\r\n3\r\n4\r\n$ ")
        s.resize(3, 6)
        self.assertEqual("$", s.display[2].strip())
        self.assertEqual(2, len(s.history))
        self.assertEqual(2, s.cursor.y)


class TestSequences(unittest.TestCase):
    def test_xterm_private_dropped(self):
        s, st = screen()
        st.feed(b"\x1b[>4;2mab\x1b[?4mc")      # vim: modifyOtherKeys; a private SGR
        self.assertEqual("abc", s.display[0].strip())
        self.assertFalse(s.buffer[0][0].underscore)

    def test_split_sequence(self):
        s, st = screen()
        st.feed(b"x\x1b[>4")
        st.feed(b";2my\x1b[")
        st.feed(b"31mz")
        self.assertEqual("xyz", s.display[0].strip())
        self.assertFalse(s.buffer[0][1].underscore)
        self.assertEqual("red", s.buffer[0][2].fg)


class TestKeys(unittest.TestCase):
    def test_ctrl(self):
        self.assertEqual("\x03", ctrl_of("c"))
        self.assertEqual("\x04", ctrl_of("D"))
        self.assertEqual("\x1a", ctrl_of("z"))
        self.assertEqual("\x0c", ctrl_of("l"))
        self.assertEqual("\x1b", ctrl_of("["))
        self.assertEqual("\x1b[1;5A", ctrl_of("\x1b[A"))
        self.assertEqual("\x1b[5;3~", with_modifier("\x1b[5~", 3))


if __name__ == "__main__":
    unittest.main()
