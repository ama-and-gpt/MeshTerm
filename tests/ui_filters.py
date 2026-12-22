"""Actual curses filter shortcuts, confirmations, persistence and demo isolation."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import pexpect
import pyte

PROG=str(Path(__file__).resolve().parents[1]/"meshterm.py")
F7,F8,ESC,DOWN="\x1b[18~","\x1b[19~","\x1b","\x1bOB"


def check(w,h):
    with tempfile.TemporaryDirectory() as work:
        path=Path(work)/"meshterm.demo.filters.json"

        def run(second=False):
            proc=pexpect.spawn(sys.executable,[PROG,"--demo","--columns",str(w),"--lang","pt-PT"],
                               cwd=work,env=dict(os.environ,TERM="xterm-256color"),
                               encoding="utf-8",dimensions=(h,w))
            screen=pyte.Screen(w,h)
            stream=pyte.Stream(screen)

            def read(seconds=.3):
                end=time.monotonic()+seconds
                while time.monotonic()<end:
                    try:
                        stream.feed(proc.read_nonblocking(4000,timeout=.1))
                    except pexpect.TIMEOUT:
                        pass
                    except pexpect.EOF:
                        break
                return "\n".join(screen.display)

            def step(key,label,delay=.35):
                proc.send(key)
                view=read(delay)
                assert label in view,(w,h,key,label,view)
                return view

            try:
                assert "MENU PRINCIPAL" in read(.8)
                step("1","CANAIS")
                view=step("\r","CANAL: Public")
                if not second:
                    assert "rede operacional!" in view,view
                    step("rascunho","> rascunho")
                    step(F7,"SELECCAO 1/1")
                    step("b","FILTRO LOCAL")
                    assert "ESTACAO-BASE" in "\n".join(screen.display)
                    step("\r","CONFIRMAR FILTRO")
                    step("\r","FILTRO LOCAL")  # default No
                    assert not path.exists()
                    step("\r","CONFIRMAR FILTRO")
                    view=step("s","> rascunho")
                    assert "rede operacional!" not in view,view
                    assert "Filtradas: 0" in view,view
                    step(F8,"FILTROS")
                    step("p","PAUSADOS")
                    view=step(ESC,"CANAL: Public",1.3)
                    assert "rede operacional!" in view,view
                    step(F7,"SELECCAO 1/1")
                    step("c","FILTRO LOCAL")
                    step("\x15rede operacional","rede operacional")
                    step("\r","CONFIRMAR FILTRO")
                    step("s","> rascunho")
                    step(F8,"FILTROS")
                    step("p","ACTIVOS")
                    step("b","FILTRO LOCAL")
                    step("AVISO","AVISO")
                    step("\r","CONFIRMAR FILTRO")
                    step("s","FILTROS")
                    # The manager preserves rule order; third is new.
                    step(DOWN*2,"AVISO")
                    step("d","Apagar filtro?")
                    step("\r","FILTROS")
                    assert len(json.loads(path.read_text(encoding="utf-8"))["rules"])==3
                    step("d","Apagar filtro?")
                    step("s","FILTROS")
                    assert len(json.loads(path.read_text(encoding="utf-8"))["rules"])==2
                    step(ESC,"CANAL: Public",1.3)
                    assert "rede operacional!" not in "\n".join(screen.display)
                else:
                    assert "rede operacional!" not in view and "Filtradas: 1" in view,view
                    step(F8,"Filtradas: 1")
                    assert "[1] ESTACAO-BASE" in "\n".join(screen.display),screen.display
                    assert "[0] rede operacional" in "\n".join(screen.display),screen.display
                    step(" ","-E [1] ESTACAO-BASE")
                    step("p","PAUSADOS")
                    view=step(ESC,"CANAL: Public",1.3)
                    # Received while active: never stored, even after pause.
                    assert "rede operacional!" not in view,view
                step(ESC,"CANAIS",1.3)
                step(ESC,"MENU PRINCIPAL",1.3)
                step("0","Sair? S/N")
                proc.send("s")
                proc.expect(pexpect.EOF,timeout=4)
                proc.close()
                assert proc.exitstatus==0
            finally:
                if proc.isalive():
                    proc.terminate(force=True)
        run()
        assert path.exists()
        assert not (Path(work)/"meshterm.filters.json").exists()
        run(True)
        data=json.loads(path.read_text(encoding="utf-8"))
        assert data["total"]==1 and [r["hits"] for r in data["rules"]]==[1,0],data
        print(f"{w}x{h}: F7 B/C, F8, pause, edit, confirmation, restart and counter OK",flush=True)


if __name__=="__main__":
    for size in ((40,20),(40,24),(80,25)):
        check(*size)
