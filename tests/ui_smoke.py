import os,sys,time
import pexpect,pyte
from pathlib import Path
prog=str(Path(__file__).resolve().parents[1] / "meshterm.py")
for w,h in [(40,24),(80,25)]:
    env=dict(os.environ,TERM="xterm-256color")
    c=pexpect.spawn(sys.executable,[prog,"--demo","--columns",str(w)],env=env,encoding="utf-8",dimensions=(h,w))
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
        home=read(.6)
        assert "MENU PRINCIPAL" in home,home
        assert "DEMO" in home,home
        c.send("1"); ch=read()
        assert "Public" in ch,ch
        c.send("\r"); chat=read()
        assert "rede operacional!" in chat,chat
        c.send("teste 123\r"); sent=read(.8)
        assert "teste 123" in sent and "TX simulada" in sent,sent
        c.send("\x1b");read(1.3)
        c.send("\x1b");read(1.3)
        c.send("2");contacts=read()
        assert "QUINTA" in contacts,contacts
        c.send("\r");read()
        c.send("teste privado\r");dm=read(1.6)
        assert "ACK recebido" in dm,dm
        print(f"\n=== {w}x{h}: OK ===\n{home}\n\n=== CHAT ===\n{dm}")
        c.send("\x1b");read(1.3)
        c.send("\x1b");read(1.3)
        c.send("0");read()
        c.send("s")
        c.expect(pexpect.EOF,timeout=4)
        c.close()
        assert c.exitstatus==0
    finally:
        if c.isalive(): c.terminate(force=True)
