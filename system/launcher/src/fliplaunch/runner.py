"""Running an app the way M5's stock launcher does (cp0_external_app_runner.cpp):

- the launcher becomes a child subreaper, so anything the app leaves behind
  is reparented to it and reaped;
- the app runs as `sh -c "<Exec>"` in its own process group, with
  APPLAUNCH_LINUX_FBDEV_DEVICE / LV_LINUX_FBDEV_DEVICE (= /dev/fb_lcd) and
  APPLAUNCH_LINUX_KEYBOARD_DEVICE / LV_LINUX_KEYBOARD_DEVICE in its environment;
- while it runs the launcher draws nothing and acts on no keys: the app has
  the screen and keyboard (no EVIOCGRAB either way, the keyboard is shared);
- holding ESC for 3 s sends SIGTERM to the app's process group, and 3 s
  later SIGKILL: the way out of an app that hangs;
- it's over when the whole process group is gone, not just the first process.
"""

import ctypes
import errno
import logging
import os
import select
import signal
import time

FB_LINK = "/dev/fb_lcd"
KEYBOARD = "/dev/input/by-path/platform-3f804000.i2c-event"
ESC_TERM_AFTER = 3.0
KILL_GRACE = 3.0
PR_SET_CHILD_SUBREAPER = 36

log = logging.getLogger("fliplaunch.runner")


def child_env():
    env = dict(os.environ)
    fb = FB_LINK if os.path.exists(FB_LINK) else "/dev/fb0"
    env["APPLAUNCH_LINUX_FBDEV_DEVICE"] = env["LV_LINUX_FBDEV_DEVICE"] = fb
    kb = env.get("LV_LINUX_KEYBOARD_DEVICE") or KEYBOARD
    env["APPLAUNCH_LINUX_KEYBOARD_DEVICE"] = env["LV_LINUX_KEYBOARD_DEVICE"] = kb
    env.pop("PYTHONPATH", None)            # ours, not the app's
    return env


def become_subreaper():
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        return libc.prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) == 0
    except Exception:
        return False


def reap():
    """Collect any finished children (orphans of apps land here). -> {pid: status}"""
    done = {}
    while True:
        try:
            pid, status = os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:
            break
        if pid == 0:
            break
        done[pid] = status
    return done


def _group_alive(pgid):
    try:
        os.killpg(pgid, 0)
        return True
    except OSError as e:
        return e.errno == errno.EPERM


def _open_keyboards():
    try:
        import evdev
        from evdev import ecodes as e
    except ImportError:
        return []
    devs = []
    for path in evdev.list_devices():
        try:
            d = evdev.InputDevice(path)
            if e.EV_KEY in d.capabilities():
                devs.append(d)
            else:
                d.close()
        except OSError:
            pass
    return devs


def run(exec_line):
    """Run one app until its process group is gone. -> exit code (or -signal)."""
    from evdev import ecodes as e

    env = child_env()
    log.info("launch: %s", exec_line)
    pid = os.fork()
    if pid == 0:                                       # the app
        try:
            os.setpgid(0, 0)
            for s in (signal.SIGTERM, signal.SIGINT, signal.SIGCHLD, signal.SIGPIPE):
                signal.signal(s, signal.SIG_DFL)
            os.execve("/bin/sh", ["sh", "-c", exec_line], env)
        finally:
            os._exit(127)
    try:
        os.setpgid(pid, pid)
    except OSError:
        pass                                           # the child already did it
    t0 = time.monotonic()
    keyboards = _open_keyboards()
    esc_down_at = None
    term_at = None
    killed = False
    status = None
    try:
        while True:
            for p, st in reap().items():
                if p == pid:
                    status = st
            if status is not None and not _group_alive(pid):
                break
            if status is None and not _group_alive(pid):
                # Leader not reaped yet but the group is empty: wait for it.
                time.sleep(0.02)
                continue
            ready = select.select(keyboards, [], [], 0.1)[0] if keyboards else time.sleep(0.1) or []
            for d in ready:
                try:
                    for ev in d.read():
                        if ev.type == e.EV_KEY and ev.code == e.KEY_ESC:
                            if ev.value == 1 and esc_down_at is None:
                                esc_down_at = time.monotonic()
                            elif ev.value == 0:
                                esc_down_at = None
                except OSError:
                    pass
            now = time.monotonic()
            if term_at is None and esc_down_at is not None and now - esc_down_at >= ESC_TERM_AFTER:
                log.info("ESC held %.0f s: SIGTERM to group %d", ESC_TERM_AFTER, pid)
                term_at = now
                _killpg(pid, signal.SIGTERM)
            if term_at is not None and not killed and now - term_at >= KILL_GRACE:
                log.info("still running: SIGKILL to group %d", pid)
                killed = True
                _killpg(pid, signal.SIGKILL)
    finally:
        for d in keyboards:
            try:
                d.close()
            except OSError:
                pass
    rc = (os.WEXITSTATUS(status) if os.WIFEXITED(status)
          else -os.WTERMSIG(status) if os.WIFSIGNALED(status) else -1)
    log.info("app exited rc=%s after %.1f s", rc, time.monotonic() - t0)
    return rc


def _killpg(pgid, sig):
    try:
        os.killpg(pgid, sig)
    except OSError:
        pass
