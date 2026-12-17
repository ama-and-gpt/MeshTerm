"""Optional curses smoke test (Linux): pip install pexpect pyte."""
import json, os, sys, tempfile, time
from pathlib import Path
import pexpect, pyte

prog=str(Path(__file__).resolve().parents[1]/"meshterm.py")
for w,h in [(40,24),(80,25)]:
    with tempfile.TemporaryDirectory() as d:
        # Keep demo settings/backups out of repo and real local user files.
        c=pexpect.spawn(sys.executable,[prog,"--demo","--columns",str(w),
                         "--backup-dir",d],cwd=d,env=dict(os.environ,TERM="xterm-256color"),
                         encoding="utf-8",dimensions=(h,w))
        screen=pyte.Screen(w,h)
        stream=pyte.Stream(screen)
        def read(seconds=.4):
            end=time.monotonic()+seconds
            while time.monotonic()<end:
                try: stream.feed(c.read_nonblocking(4000,timeout=.1))
                except pexpect.TIMEOUT: pass
                except pexpect.EOF: break
            return "\n".join(screen.display)
        try:
            assert "MENU PRINCIPAL" in read(.6)
            c.send("9"); assert "BACKUP / FERRAMENTAS" in read()
            c.send("1"); assert "CONFIRMAR BACKUP" in read()
            c.send("s"); result=read(.8)
            assert "Backup criado:" in result,result
            files=list((Path(d)/"demo").glob("*.json"))
            assert len(files)==2,files
            main=[p for p in files if not p.name.endswith(".meshterm.json")][0]
            assert "private_key" not in json.loads(main.read_text())
            c.send("\x1b");read(1.3)
            c.send("3");read()
            c.send("\r");result=read()
            assert "Estrutura MeshCore reconhecida." in result,result
            c.send("\x1b");read(1.3)
            c.send("2"); result=read()
            assert "INCLUI CHAVE PRIVADA" in result,result
            c.send("s");result=read(.8)
            assert "Backup criado:" in result,result
            files=[p for p in (Path(d)/"demo").glob("*.json") if not p.name.endswith(".meshterm.json")]
            assert len(files)==2 and sum("private_key" in json.loads(p.read_text()) for p in files)==1
            c.send("\x1b");read(1.3)
            c.send("4"); assert "Preferencias guardadas." in read()
            assert (Path(d)/"meshterm.demo.settings.json").exists()
            c.send("5");read();c.send("s")
            assert "Anuncio simulado." in read(.7)
            c.send("\x1b");read(1.3)
            c.send("0");read();c.send("s")
            c.expect(pexpect.EOF,timeout=4)
            c.close()
            assert c.exitstatus==0
            print(f"{w}x{h}: backup normal/completo, inspeccao, prefs e anuncio OK",flush=True)
        finally:
            if c.isalive(): c.terminate(force=True)
