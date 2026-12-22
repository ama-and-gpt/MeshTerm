"""Check actual displayed colours through a Linux curses pseudo-terminal."""
import os
import sys
import tempfile
import time
from pathlib import Path

import pexpect
import pyte
from pyte.graphics import FG_BG_256

PROG = str(Path(__file__).resolve().parents[1] / "meshterm.py")


def check(w, h, palette):
    with tempfile.TemporaryDirectory() as work:
        env = dict(os.environ, TERM=palette)
        proc = pexpect.spawn(
            sys.executable, [PROG, "--demo", "--columns", str(w), "--theme", "amber"],
            cwd=work, env=env, encoding="utf-8", dimensions=(h, w),
        )
        screen = pyte.Screen(w, h)
        stream = pyte.Stream(screen)

        def read(seconds=.55):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                try:
                    stream.feed(proc.read_nonblocking(4000, timeout=.1))
                except pexpect.TIMEOUT:
                    pass
                except pexpect.EOF:
                    break
            return "\n".join(screen.display)

        def expect_theme(color, text, duration=.55):
            view = read(duration)
            assert text in view, view
            assert "V1.1.0-a3" in view, view
            assert "F6 COR" in view, view
            count = 0
            for y, row in enumerate(screen.display):
                for x, ch in enumerate(row):
                    if ch.isspace():
                        continue
                    cell = screen.buffer[y][x]
                    # Terminal reverse-video can place the theme colour in
                    # the foreground or the background of highlighted text.
                    assert color in (cell.fg, cell.bg), (
                        f"{palette} {w}x{h}: {ch!r} at ({y},{x}) "
                        f"expected {color}, got {cell.fg}/{cell.bg}\n{view}"
                    )
                    count += 1
            assert count > 100, view

        amber = FG_BG_256[214] if palette == "xterm-256color" else "brown"
        f6 = "\x1b[17~"
        try:
            expect_theme(amber, "MENU PRINCIPAL", .8)
            proc.send("1")
            expect_theme(amber, "CANAIS")
            for color in ("green", "white", amber):
                proc.send(f6)
                expect_theme(color, "CANAIS")
            proc.send("\r")
            expect_theme(amber, "rede operacional!")
            proc.send(f6)
            expect_theme("green", "rede operacional!")
            proc.send("teste 101\r")
            expect_theme("green", "teste 101", 1.0)
            proc.send(f6)
            expect_theme("white", "teste 101")
            proc.send(f6)
            expect_theme(amber, "teste 101")
            proc.send("\x1b")
            read(1.3)
            proc.send("\x1b")
            read(1.3)
            proc.send("6")
            expect_theme("green", "MENU PRINCIPAL")
            print(f"{w}x{h} / {palette}: all visible text follows the theme")
        finally:
            if proc.isalive():
                proc.terminate(force=True)


if __name__ == "__main__":
    for size in ((40, 24), (80, 25)):
        check(*size, "xterm-256color")
    check(80, 25, "xterm")
