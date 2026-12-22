"""Actual curses key sequences and reverse-video selection, without RF."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import pexpect
import pyte

PROG = str(Path(__file__).resolve().parents[1] / "meshterm.py")
UP, DOWN, RIGHT = "\x1bOA", "\x1bOB", "\x1bOC"


def check(w,h):
    with tempfile.TemporaryDirectory() as work:
        proc=pexpect.spawn(sys.executable,[PROG,"--demo","--lang","pt-PT","--columns",str(w),
                           "--backup-dir",work],cwd=work,env=dict(os.environ,TERM="xterm-256color"),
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

        def step(key,expected,delay=.35):
            proc.send(key)
            view=read(delay)
            assert expected in view,(w,h,key,expected,view)
            return view

        def focus(label):
            mark="> "+label
            for y,row in enumerate(screen.display):
                if mark in row:
                    x=row.index(mark)
                    assert screen.buffer[y][x].reverse, (label,screen.display)
                    return
            raise AssertionError((label,screen.display))

        try:
            assert "MENU PRINCIPAL" in read(.7)
            focus("1 - Canais")
            step(DOWN,"Contactos / Privadas")
            focus("2 - Contactos")
            step("\r","CONTACTOS")
            step("\x1b","MENU PRINCIPAL",1.3)
            step("\r","CANAIS")
            step("\r","CANAL: Public")
            step("\x1b","CANAIS",1.3)
            step("\x1b","MENU PRINCIPAL",1.3)

            step(DOWN*6,"Criar / juntar canal")
            focus("7 - Criar")
            step("\r","CRIAR / JUNTAR CANAL")
            step(DOWN*4,"ESC - Voltar")
            focus("ESC - Voltar")
            step("\r","MENU PRINCIPAL")
            step(DOWN*7,"Nova conversa")
            step("\r","NOVA CONVERSA")
            step(DOWN,"Adicionar por chave publica")
            focus("2 - Adicionar")
            step("\r","ADICIONAR CONTACTO")
            step("\x1b","NOVA CONVERSA",1.3)
            step(DOWN*3,"ESC - Voltar")
            step("\r","MENU PRINCIPAL")

            # 11th menu item must be reachable on a 40x20 display.
            step(DOWN*10,"L - Idioma / Language")
            focus("L - Idioma")
            step("\r","IDIOMA / LANGUAGE")
            focus("1 - Português")
            step(DOWN,"English (en)")
            focus("2 - English")
            step("\r","MAIN MENU")
            step("l","LANGUAGE / IDIOMA")
            focus("2 - English")
            step(UP,"Português")
            step("\r","MENU PRINCIPAL")

            step(DOWN*8,"Backup / ferramentas")
            step("\r","BACKUP / FERRAMENTAS")
            focus("1 - Backup sem chave")
            step("\r","CONFIRMAR BACKUP")
            focus("N - Nao")
            step("\r","BACKUP / FERRAMENTAS")
            assert not (Path(work)/"demo").exists()
            step("\r","CONFIRMAR BACKUP")
            step(RIGHT,"S - Sim")
            focus("S - Sim")
            step("\r","Backup criado",.8)
            files=list((Path(work)/"demo").glob("*.json"))
            main=next(p for p in files if not p.name.endswith(".meshterm.json"))
            assert "private_key" not in json.loads(main.read_text(encoding="utf-8"))
            step("\x1b","BACKUP / FERRAMENTAS",1.3)
            step(DOWN*8,"ESC - Voltar")
            focus("ESC - Voltar")
            step("\r","MENU PRINCIPAL")

            step("0","Sair? S/N")
            focus("N - Nao")
            step("\r","MENU PRINCIPAL")
            assert proc.isalive()
            step("0","Sair? S/N")
            step(RIGHT,"S - Sim")
            proc.send("\r")
            proc.expect(pexpect.EOF,timeout=4)
            proc.close()
            assert proc.exitstatus==0
            print(f"{w}x{h}: setas, ENTER, menus, idioma e confirmacoes OK",flush=True)
        finally:
            if proc.isalive():
                proc.terminate(force=True)


if __name__=="__main__":
    for size in ((40,20),(40,24),(80,25)):
        check(*size)
