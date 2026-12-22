"""Exercise Windows rendering logic under ncurses, not a real PDCurses host."""
import os
import sys
import tempfile
import time
from pathlib import Path

import pexpect
import pyte
from pyte.graphics import FG_BG_256

ROOT = Path(__file__).resolve().parents[1]
UP, DOWN, F7, ESC, F6 = "\x1bOA", "\x1bOB", "\x1b[18~", "\x1b", "\x1b[17~"
AMBER = FG_BG_256[214]

# Force only BBS rendering mode, leaving the OS/dependency detection intact.
LAUNCH = """
import meshterm
class ConsoleBBS(meshterm.BBS):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs,windows_console=True)
meshterm.BBS=ConsoleBBS
meshterm.main()
"""


def check(w,h,columns):
    with tempfile.TemporaryDirectory() as work:
        env = dict(os.environ,TERM="xterm-256color")
        env["PYTHONPATH"] = str(ROOT)+os.pathsep+env.get("PYTHONPATH","")
        proc = pexpect.spawn(sys.executable,["-c",LAUNCH,"--demo","--columns",str(columns),
                             "--theme","amber","--lang","pt-PT"],cwd=work,env=env,
                             encoding="utf-8",dimensions=(h,w))
        screen = pyte.Screen(w,h)
        stream = pyte.Stream(screen)

        def read(seconds=.3):
            end = time.monotonic()+seconds
            while time.monotonic()<end:
                try:
                    stream.feed(proc.read_nonblocking(4000,timeout=.1))
                except pexpect.TIMEOUT:
                    pass
                except pexpect.EOF:
                    break
            return "\n".join(screen.display)

        def check_guard():
            if h>20:
                assert not screen.display[-1].strip(),screen.display
                for x in range(w):
                    cell = screen.buffer[h-1][x]
                    assert cell.bg in ("default","black") and not cell.reverse,(x,cell,screen.display)
                assert "F10 SAIR" in screen.display[-2],screen.display
            else:
                assert "F10 SAIR" in screen.display[-1],screen.display

        def step(key,label,delay=.35):
            proc.send(key)
            view = read(delay)
            assert label in view,(w,h,key,label,view)
            check_guard()
            return view

        def focus(label,color):
            for y,row in enumerate(screen.display):
                if label in row:
                    x = row.index(label)
                    cell = screen.buffer[y][x]
                    assert cell.bg==color and not cell.reverse,(label,color,cell,screen.display)
                    return
            raise AssertionError((label,screen.display))

        try:
            assert "MENU PRINCIPAL" in read(.8)
            check_guard()
            focus("> 1 - Canais",AMBER)
            step(DOWN*5,"Fosforo: AMBER")
            focus("> 6 - Fosforo",AMBER)
            step("\r","Fosforo: GREEN")
            focus("> 6 - Fosforo","green")
            step(F6,"Fosforo: WHITE")
            focus("> 6 - Fosforo","white")
            step(F6,"Fosforo: AMBER")
            step(UP*5,"> 1 - Canais")
            step("\r","CANAIS")
            step("\r","CANAL: Public")
            step(F7,"SELECCAO 1/1")
            # Header of the selected message, rather than a menu item.
            row = next(y for y,r in enumerate(screen.display) if "ESTACAO-BASE" in r)
            cell = screen.buffer[row][screen.display[row].index("ESTACAO-BASE")]
            assert cell.bg == AMBER and not cell.reverse,(cell,screen.display)
            step("\r","> @[ESTACAO-BASE]")
            step(ESC,"CANAIS",1.3)
            step(ESC,"MENU PRINCIPAL",1.3)
            proc.send("0")
            assert "Sair? S/N" in read(.35)
            proc.send("s")
            proc.expect(pexpect.EOF,timeout=4)
            proc.close()
            assert proc.exitstatus==0
            print(f"{w}x{h} / {columns} columns: inverted pairs, menu, F7 and bottom guard OK",flush=True)
        finally:
            if proc.isalive():
                proc.terminate(force=True)


if __name__ == "__main__":
    for size in ((120,37,40),(80,25,80),(40,20,40)):
        check(*size)
