"""Curses reply selection in 40- and 80-column emulated terminals."""
import os
import sys
import tempfile
import time
from pathlib import Path

import pexpect
import pyte

PROG = str(Path(__file__).resolve().parents[1] / "meshterm.py")
F7, DOWN, ESC = "\x1b[18~", "\x1bOB", "\x1b"


def check(w,h):
    with tempfile.TemporaryDirectory() as work:
        proc = pexpect.spawn(sys.executable,[PROG,"--demo","--lang","pt-PT",
                             "--columns",str(w)],cwd=work,
                             env=dict(os.environ,TERM="xterm-256color"),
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

        def step(key,expected,delay=.35):
            proc.send(key)
            view = read(delay)
            assert expected in view,(w,h,key,expected,view)
            return view

        def focus(sender):
            for y,row in enumerate(screen.display):
                if row.lstrip().startswith("> ") and sender in row and y < h-6:
                    x = row.index(">")
                    assert screen.buffer[y][x].reverse,screen.display
                    return
            raise AssertionError((sender,screen.display))

        try:
            assert "MENU PRINCIPAL" in read(.8)
            step("1","CANAIS")
            step("\r","CANAL: Public")
            step("teste"," > teste".strip())
            step(F7,"SELECCAO 1/1")
            focus("ESTACAO-BASE")
            step(F7,"> teste")
            step(F7,"SELECCAO 1/1")
            step(ESC,"> teste",1.3)
            step(F7,"SELECCAO 1/1")
            view = step("\r","> @[ESTACAO-BASE] teste",.8)
            assert "TX simulada" not in view,view
            assert "Mensagem [21/140 B]" in view,view
            step(" r","> @[ESTACAO-BASE] teste r")
            step("\r","TX simulada",.8)
            step(F7,"SELECCAO 1/1")
            focus("ESTACAO-BASE")  # outgoing message cannot be selected
            step("R","> @[ESTACAO-BASE]")
            step("\x15","Mensagem [0/140 B]")
            step(ESC,"CANAIS",1.3)
            step(ESC,"MENU PRINCIPAL",1.3)
            step("2","CONTACTOS")
            step(DOWN*2,"QUINTA")
            step("\r","PRIVADA: QUINTA")
            step(F7,"SELECCAO 1/1")
            focus("QUINTA")
            view = step("r","> @[QUINTA]")
            assert "ACK recebido" not in view,view
            step("olá\r","ACK recebido",1.5)
            step(ESC,"CONTACTOS",1.3)
            step(ESC,"MENU PRINCIPAL",1.3)
            step("0","Sair? S/N")
            proc.send("s")
            proc.expect(pexpect.EOF,timeout=4)
            proc.close()
            assert proc.exitstatus==0
            print(f"{w}x{h}: F7, realce, cancelamento e mencoes sem auto-envio OK",flush=True)
        finally:
            if proc.isalive():
                proc.terminate(force=True)


if __name__ == "__main__":
    for size in ((40,20),(40,24),(80,25)):
        check(*size)
