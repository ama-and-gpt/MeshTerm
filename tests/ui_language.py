"""Linux curses end-to-end: language selection, persistence, English actions."""
import json, os, sys, tempfile, time
from pathlib import Path
import pexpect, pyte

prog=str(Path(__file__).resolve().parents[1]/"meshterm.py")
for w,h in [(40,24),(80,25)]:
    with tempfile.TemporaryDirectory() as d:
        settings=Path(d)/"meshterm.demo.settings.json"
        settings.write_text(json.dumps({"theme":"green","columns":w}))
        def start(extra=()):
            proc=pexpect.spawn(sys.executable,[prog,"--demo","--columns",str(w),"--backup-dir",d,*extra],
                   cwd=d,env=dict(os.environ,TERM="xterm-256color"),encoding="utf-8",dimensions=(h,w))
            screen=pyte.Screen(w,h)
            stream=pyte.Stream(screen)
            def read(seconds=.3):
                end=time.monotonic()+seconds
                while time.monotonic()<end:
                    try: stream.feed(proc.read_nonblocking(4000,timeout=.1))
                    except pexpect.TIMEOUT: pass
                    except pexpect.EOF: break
                return "\n".join(screen.display)
            def send(key,expected,delay=.3):
                proc.send(key); result=read(delay)
                assert expected in result,result
                return result
            return proc,read,send

        c,read,send=start()
        try:
            assert "MENU PRINCIPAL" in read(.6)
            send("l","IDIOMA / LANGUAGE")
            home=send("2","MAIN MENU")
            assert "Language saved." in home,home
            saved=json.loads(settings.read_text())
            assert saved=={"theme":"green","columns":w,"language":"en"},saved

            send("1","CHANNELS")
            send("\r","CHANNEL: Public")
            sent=send("ACK recebido\r","Simulated TX",.8)
            assert "ACK recebido" in sent,sent # untouched message
            send("\x1b","CHANNELS",1.3)
            send("\x1b","MAIN MENU",1.3)
            send("2","CONTACTS")
            send("\r","PRIVATE:")
            dm=send("hello\r","ACK received",1.6)
            assert "ME" in dm,dm
            send("\x1b","CONTACTS",1.3)
            send("\x1b","MAIN MENU",1.3)
            send("7","CREATE / JOIN CHANNEL")
            send("1","HASHTAG CHANNEL")
            send("#meshtermtest\r","CONFIRM CHANGE")
            send("y","CHANNEL: #meshtermtest",.7)
            send("\x1b","CHANNELS",1.3)
            send("\x1b","MAIN MENU",1.3)
            send("9","BACKUP / TOOLS")
            send("1","CONFIRM BACKUP")
            send("n","BACKUP / TOOLS")
            send("1","CONFIRM BACKUP")
            send("y","Backup created:",.7)
            main=next(p for p in (Path(d)/"demo").glob("*.json") if not p.name.endswith(".meshterm.json"))
            doc=json.loads(main.read_text()); doc["name"]="RESTORED-DEMO"; main.write_text(json.dumps(doc))
            send("\x1b","BACKUP / TOOLS",1.3)
            send("6","SELECTIVE RESTORE")
            send("\r","CHOOSE WHAT TO RESTORE")
            send("2","[x] Node name")
            send("\r","CONFIRM RESTORE")
            send("y","Confirmed changes: 1",.7)
            send("\x1b","BACKUP / TOOLS",1.3)
            send("7","RF CONFIGURATION")
            send("\r\r\r\r\r","CONFIRM RF CONFIGURATION")
            send("y","Confirmed changes: 0",.7)
            send("\x1b","BACKUP / TOOLS",1.3)
            send("\x1b","MAIN MENU",1.3)
            send("0","Exit? Y/N")
            c.send("y"); c.expect(pexpect.EOF,timeout=4); c.close()
            assert c.exitstatus==0
        finally:
            if c.isalive(): c.terminate(force=True)
        c,read,send=start()
        try:
            assert "MAIN MENU" in read(.6)
            send("9","BACKUP / TOOLS")
            send("8","LANGUAGE / IDIOMA")
            send("1","BACKUP / FERRAMENTAS")
            assert json.loads(settings.read_text())["language"]=="pt-PT"
            send("\x1b","MENU PRINCIPAL",1.3)
            send("0","Sair? S/N")
            c.send("s"); c.expect(pexpect.EOF,timeout=4); c.close()
            assert c.exitstatus==0
        finally:
            if c.isalive(): c.terminate(force=True)
        c,read,send=start(("--lang","en"))
        try:
            assert "MAIN MENU" in read(.6)
            send("0","Exit? Y/N")
            c.send("y"); c.expect(pexpect.EOF,timeout=4); c.close()
            assert c.exitstatus==0
            assert json.loads(settings.read_text())["language"]=="pt-PT"
        finally:
            if c.isalive(): c.terminate(force=True)
        print(f"{w}x{h}: live PT/EN, ACK, channel, backup, restore, RF, saved language and CLI override OK",flush=True)
