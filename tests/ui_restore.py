"""Optional end-to-end curses test: pip install pexpect pyte."""
import json, os, sys, tempfile, time
from pathlib import Path
import pexpect, pyte

prog=str(Path(__file__).resolve().parents[1]/"meshterm.py")
for w,h in [(40,24),(80,25)]:
    with tempfile.TemporaryDirectory() as d:
        c=pexpect.spawn(sys.executable,[prog,"--demo","--columns",str(w),"--backup-dir",d],
                         cwd=d,env=dict(os.environ,TERM="xterm-256color"),encoding="utf-8",dimensions=(h,w))
        screen=pyte.Screen(w,h)
        stream=pyte.Stream(screen)
        def read(seconds=.3):
            end=time.monotonic()+seconds
            while time.monotonic()<end:
                try: stream.feed(c.read_nonblocking(4000,timeout=.1))
                except pexpect.TIMEOUT: pass
                except pexpect.EOF: break
            return "\n".join(screen.display)
        def send(key,expected,delay=.3):
            c.send(key)
            result=read(delay)
            assert expected in result,result
        try:
            assert "MENU PRINCIPAL" in read(.5)
            send("9","BACKUP / FERRAMENTAS")
            send("1","CONFIRMAR BACKUP")
            send("s","Backup criado",.6)
            main=next(p for p in (Path(d)/"demo").glob("*.json") if not p.name.endswith(".meshterm.json"))
            doc=json.loads(main.read_text())
            doc["name"]="RESTORED-DEMO"
            main.write_text(json.dumps(doc))
            send("\x1b","BACKUP / FERRAMENTAS",1.3)
            send("6","RESTAURO SELECTIVO")
            send("\r","ESCOLHER O QUE RESTAURAR")
            send("2","[x] Nome do no")
            send("\r","CONFIRMAR RESTAURO")
            send("s","Alteracoes confirmadas: 1",.6)
            assert "RESTORED-DEMO" in read()
            send("\x1b","BACKUP / FERRAMENTAS",1.3)
            send("7","CONFIGURACAO RF")
            send("\x15869.600","869.600")
            c.send("\r\r\r\r\r")
            assert "CONFIRMAR CONFIGURACAO RF" in read(.6)
            send("s","Alteracoes confirmadas: 1",.6)
            send("\x1b","BACKUP / FERRAMENTAS",1.3)
            send("\x1b","MENU PRINCIPAL",1.3)
            send("0","Sair? S/N")
            c.send("s")
            c.expect(pexpect.EOF,timeout=4)
            c.close()
            assert c.exitstatus==0
            print(f"{w}x{h}: restore name and RF via curses OK",flush=True)
        finally:
            if c.isalive(): c.terminate(force=True)
