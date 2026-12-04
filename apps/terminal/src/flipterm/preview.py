"""Preview PNGs of the terminal, fed with canned output (no shell needed)."""

import os

from flipkit import anim
from flipkit.keys import Key

from .app import TermApp

E = "\x1b["
PROMPT = E + "01;32mdog@cardputer" + E + "00m:" + E + "01;34m~" + E + "00m$ "

LS = (PROMPT + "ls -la --color\r\n"
      "total 48\r\n"
      "drwx------ 9 dog dog 4096 Nov 30 11:42 " + E + "01;34m.\x1b[0m\r\n"
      "drwxr-xr-x 3 root root 4096 Nov  2 09:10 " + E + "01;34m..\x1b[0m\r\n"
      "-rw------- 1 dog dog 1934 Nov 30 11:40 .bash_history\r\n"
      "-rw-r--r-- 1 dog dog 3526 Nov  2 09:10 .bashrc\r\n"
      "drwxr-xr-x 6 dog dog 4096 Nov 29 18:02 " + E + "01;34m.cache\x1b[0m\r\n"
      "drwxr-xr-x 8 dog dog 4096 Nov 29 18:02 " + E + "01;34m.config\x1b[0m\r\n"
      "drwxr-xr-x 7 dog dog 4096 Nov 30 10:12 " + E + "01;34mdev\x1b[0m\r\n"
      "-rwxr-xr-x 1 dog dog  220 Nov 30 10:15 " + E + "01;32mflash.sh\x1b[0m\r\n"
      "lrwxrwxrwx 1 dog dog   12 Nov 30 10:16 " + E + "01;36mlogs\x1b[0m -> /var/log/app\r\n"
      "-rw-r--r-- 1 dog dog  807 Nov  2 09:10 .profile\r\n"
      "-rw-r--r-- 1 dog dog 5120 Nov 30 11:01 " + E + "01;31mbackup.tar.gz\x1b[0m\r\n" +
      PROMPT + "echo 'Symbols: ~!@#$%^&*()_+{}|:\"<>?`-=[]\\;,./'\r\n"
      "Symbols: ~!@#$%^&*()_+{}|:\"<>?`-=[]\\;,./\r\n" +
      PROMPT + "uname -a\r\n"
      "Linux cardputer 6.12.47+rpt-rpi-v8 #1 SMP PREEMPT Debian 1:6.12.47-1+rpt1 aarch64 GNU/Linux\r\n" +
      PROMPT)


def htop_like():
    s = E + "?1049h" + E + "H" + E + "2J"
    bar = lambda lbl, n, tot, pct: (E + "1;36m" + lbl + E + "0m" + E + "1m[" + E + "0m" + E + "32m" +
                                    "|" * n + E + "31m" + "|" * (tot - n) + E + "0m" +
                                    " " * (30 - tot) + E + "90m" + pct + E + "0m" + E + "1m]" + E + "0m")
    s += "  " + bar("0", 14, 20, " 61.2%") + "   Tasks: " + E + "1m47" + E + "0m, " + E + "32m91 thr\r\n" + E + "0m"
    s += "  " + bar("Mem", 10, 12, "182M/352M") + "   Load average: " + E + "1m1.02 0.88 0.71\r\n" + E + "0m"
    s += "  " + bar("Swp", 1, 1, "14M/4.4G") + "   Uptime: " + E + "1m00:18:32\r\n\r\n" + E + "0m"
    s += E + "30;42m    PID USER       PRI  NI  VIRT   RES   SHR S CPU% MEM%   TIME+  Command" + " " * 8 + E + "0m\r\n"
    rows = [("946", "dog", "20", "0", "118M", "29M", "12M", "S", "2.9", "8.3", "0:12.40", "python3 -B -m fliplaunch"),
            ("1203", "dog", "20", "0", "7744", "4096", "3200", "R", "1.3", "1.1", "0:00.51", "htop"),
            ("931", "dog", "9", "-11", "636M", "25M", "18M", "S", "0.5", "7.2", "0:02.11", "/usr/bin/wireplumber"),
            ("767", "root", "20", "0", "334M", "16M", "13M", "S", "0.3", "4.6", "0:01.32", "/usr/sbin/NetworkManager"),
            ("1", "root", "20", "0", "24M", "12M", "9M", "S", "0.0", "3.6", "0:05.02", "/sbin/init")]
    for i, r in enumerate(rows):
        line = "%7s %-9s %4s %3s %5s %5s %5s %s %4s %4s %9s  %s" % r
        if i == 1:
            s += E + "30;46m" + line.ljust(79) + E + "0m\r\n"
        else:
            s += line + "\r\n"
    s += E + "24;1H"
    for k, v in (("F1", "Help  "), ("F2", "Setup "), ("F3", "Search"), ("F4", "Filter"),
                 ("F5", "Tree  "), ("F6", "SortBy"), ("F9", "Kill  "), ("F10", "Quit")):
        s += k + E + "30;46m" + v + E + "0m"
    return s


def nano_like(cols, rows):
    s = E + "?1049h" + E + "H" + E + "2J"
    s += E + "7m" + "  GNU nano 8.4".ljust(cols // 2 - 4) + "notes.txt".ljust(cols - cols // 2 + 4) + E + "0m\r\n"
    for line in ("# todo", "- terminal app for the cardputer", "- 80x24 in the small font",
                 "- vim, htop, nano all work", "", "Ünïcödé: café ☺ ─┼─ ░▒▓█"):
        s += line + "\r\n"
    s += E + "%d;1H" % (rows - 1)
    s += E + "7m^G" + E + "0m Help  " + E + "7m^O" + E + "0m Write Out " + E + "7m^W" + E + "0m Where Is\r\n"
    s += E + "7m^X" + E + "0m Exit  " + E + "7m^R" + E + "0m Read File " + E + "7m^\\" + E + "0m Replace"
    s += E + "3;11H"
    return s


def save(app, path):
    frame = app.render()
    app.picture(frame).resize((640, 340), 0).save(path)


def previews(out):
    os.makedirs(out, exist_ok=True)
    t = 1000.0
    anim.freeze(t)

    def fresh(font=0):
        app = TermApp(font=font)
        app.save_setting = lambda k, v: None
        return app

    for i in (2, 1):
        b = fresh(i)
        b.feed(LS.encode())
        save(b, os.path.join(out, "2-shell-size%d.png" % (i + 1)))
    a = fresh()
    a.feed(LS.encode())
    save(a, os.path.join(out, "1-shell-size1.png"))

    a.press(Key("s0", None))                       # sticky CTRL
    save(a, os.path.join(out, "3-ctrl-armed.png"))
    a.press(Key("ch:c", "c"))

    h = fresh()
    h.feed(LS.encode() + b"htop\r\n" + htop_like().encode())
    save(h, os.path.join(out, "4-htop.png"))
    h.feed((E + "?1049l").encode())                # htop quits: the shell's screen comes back
    save(h, os.path.join(out, "5-after-htop.png"))

    n = fresh()
    n.feed(nano_like(n.screen.columns, n.screen.lines).encode())
    save(n, os.path.join(out, "6-nano.png"))

    s = fresh()
    for i in range(60):
        s.feed(("line %d of a long listing " % i + E + "33mwarn" + E + "0m\r\n").encode())
    s.feed(PROMPT.encode())
    s.press(Key("s2", None))                       # scroll back
    save(s, os.path.join(out, "7-scrollback.png"))
    s.press(Key("back", "\x1b"))

    p = fresh()
    p.feed(LS.encode())
    p.press(Key("help", None))
    save(p, os.path.join(out, "8-help.png"))
    p.press(Key("help", None))
    p.press(Key("s4", None))
    anim.freeze(t + 1)
    save(p, os.path.join(out, "9-exit.png"))
    p.press(Key("back", "\x1b"))

    f = fresh()
    f.feed(LS.encode())
    f.press(Key("s3", None))                       # FONT: to the big one
    anim.freeze(t + 1.5)
    save(f, os.path.join(out, "10-font-toast.png"))

    c = fresh()
    c.feed(PROMPT.encode() + b"for i in $(seq 0 255) ...\r\n")
    line = ""
    for i in range(256):
        line += E + "48;5;%dm  " % i
        if i % 40 == 39:
            c.feed((line + E + "0m\r\n").encode())
            line = ""
    c.feed((line + E + "0m\r\n").encode())
    for i in range(8):
        c.feed((E + "3%dm color%d " % (i, i) + E + "1;3%dm bold%d " % (i, i) + E + "0m").encode())
    c.feed(b"\r\n" + (E + "4munderline" + E + "0m " + E + "7mreverse" + E + "0m").encode() + b"\r\n")
    c.feed(PROMPT.encode())
    save(c, os.path.join(out, "11-colours.png"))
    anim.freeze(None)
    print("wrote previews to", out)
