"""Testes de estado e do adaptador USB, atraves de pseudo-terminal Linux."""
import asyncio
import os
import struct
import sys
import time
import unittest
from pathlib import Path
from collections import deque
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from meshterm import State, Radio, Demo, Message, valid_text, clean, wrap, cells

class StateTests(unittest.TestCase):
    def test_receive_and_unread(self):
        s=State()
        s.receive("ch",{"channel_idx":0,"text":"BASE: Ola","SNR":5,"path_len":1})
        self.assertEqual(s.history[("ch",0)][0].sender,"BASE")
        self.assertEqual(s.unread[("ch",0)],1)
        s.current=("ch",0)
        s.receive("ch",{"channel_idx":0,"text":"BASE: Outra"})
        self.assertEqual(s.unread[("ch",0)],1)
        self.assertFalse(s.can_send(("ch",0))) # canal recebido nao e canal configurado
    def test_text_safety(self):
        self.assertNotIn("\x1b",clean("x\x1b[2J"))
        self.assertTrue(valid_text("é"*70))
        self.assertFalse(valid_text("é"*71))
        self.assertFalse(valid_text("   "))
        self.assertTrue(all(cells(l)<=8 for l in wrap("界"*12,8)))
    def test_ack_and_timeout(self):
        s=State()
        m=Message("00:00","EU","Teste")
        s.ack("ab")
        s.wait_ack(m,"ab",5)
        self.assertEqual(m.status,"ACK recebido")
        s.wait_ack(m,"cd",5)
        m.deadline=time.monotonic()-1
        s.tick()
        self.assertIn("Sem ACK",m.status)
    def test_contact_and_identity(self):
        s=State()
        s.identify({"public_key":"old"})
        s.connected=True
        prefix="aabbccddeeff"
        s.contacts={prefix+"11"*26:{"type":1,"adv_name":"A"}}
        self.assertTrue(s.can_send(("dm",prefix)))
        s.contacts[prefix+"22"*26]={"type":1,"adv_name":"B"}
        self.assertFalse(s.can_send(("dm",prefix)))
        s.add(("dm",prefix),Message("00:00","A","teste"))
        s.identify({"public_key":"new"})
        self.assertFalse(s.history)
        self.assertFalse(s.contacts)

class DemoTests(unittest.IsolatedAsyncioTestCase):
    async def test_demo(self):
        s=State()
        r=Demo(s)
        await r.connect()
        self.assertTrue(s.connected)
        status,code,timeout=await r.send(("dm","b2c3d4e5f6a1"),"Teste")
        m=Message("00:00","EU","Teste",status=status)
        s.wait_ack(m,code,timeout)
        await asyncio.sleep(.8)
        self.assertEqual(m.status,"ACK recebido")
        await r.close()

@unittest.skipUnless(sys.platform.startswith("linux"),"PTY Linux")
class SerialTests(unittest.IsolatedAsyncioTestCase):
    async def test_usb_protocol(self):
        import pty
        try:
            import meshcore
        except ImportError:
            self.skipTest("Instala meshcore para executar este teste")
        master,slave=pty.openpty()
        path=os.ttyname(slave)
        os.set_blocking(master,False)
        buf=bytearray()
        frames=[]
        prefix=bytes.fromhex("aabbccddeeff")
        key=prefix+bytes(26)
        pending=deque([
            bytes([17,32,0,0,0,1,0])+struct.pack("<I",int(time.time()))+b"BASE: teste canal",
            bytes([16,40,0,0])+prefix+bytes([0,0])+struct.pack("<I",int(time.time()))+b"teste privado",
        ])
        def send(payload):
            os.write(master,b">"+struct.pack("<H",len(payload))+payload)
        def emu():
            try:
                buf.extend(os.read(master,65536))
            except (BlockingIOError,OSError):
                return
            while len(buf)>=3:
                if buf[0]!=60:
                    del buf[0]
                    continue
                size=int.from_bytes(buf[1:3],"little")
                if len(buf)<size+3:
                    break
                data=bytes(buf[3:3+size])
                del buf[:size+3]
                frames.append(data)
                op=data[0]
                if op==1:
                    send(bytes([5,1,20,22])+bytes(32)+bytes(8)+bytes(4)+
                         struct.pack("<IIBB",869525,62500,8,8)+b"TEST-RADIO")
                elif op==22:
                    send(bytes([13,10,10,2])+bytes(4)+b"2026-12-17".ljust(12,b"\0")+
                         b"Heltec V3 emulada".ljust(40,b"\0")+b"1.0".ljust(20,b"\0")+bytes(2))
                elif op==4:
                    send(b"\x02"+struct.pack("<I",1))
                    send(b"\x03"+key+bytes([1,0,255])+bytes(64)+b"BASE".ljust(32,b"\0")+
                         struct.pack("<IiiI",int(time.time()),0,0,int(time.time())))
                    send(b"\x04"+struct.pack("<I",int(time.time())))
                elif op==20:
                    send(b"\x0c"+struct.pack("<HII",3980,1,100))
                elif op==31:
                    name=b"Public" if data[1]==0 else b""
                    send(bytes([18,data[1]])+name.ljust(32,b"\0")+bytes(16))
                elif op==10:
                    send(pending.popleft() if pending else b"\x0a")
                elif op==3:
                    send(b"\x00")
                elif op==2:
                    send(b"\x06\x00"+bytes.fromhex("11223344")+struct.pack("<I",3000))
                    send(b"\x82"+bytes.fromhex("11223344")+struct.pack("<I",100))
                else:
                    send(b"\x01")
        loop=asyncio.get_running_loop()
        loop.add_reader(master,emu)
        s=State()
        r=Radio(s,path,115200)
        poll=None
        try:
            await asyncio.wait_for(r.connect(),12)
            self.assertTrue(s.connected)
            self.assertEqual(s.info["name"],"TEST-RADIO")
            self.assertEqual(s.channels,{0:"Public"})
            self.assertEqual(s.battery,3980)
            self.assertEqual(s.contact_name(prefix.hex()),"BASE")
            poll=asyncio.create_task(r.poll())
            for _ in range(50):
                if s.history[("ch",0)] and s.history[("dm",prefix.hex())]:
                    break
                await asyncio.sleep(.1)
            self.assertEqual(s.history[("ch",0)][0].text,"teste canal")
            self.assertEqual(s.history[("dm",prefix.hex())][0].text,"teste privado")
            status,code,timeout=await r.send(("ch",0),"TX canal")
            self.assertEqual(status,"Aceite pelo radio")
            self.assertTrue(any(f[0]==3 and f.endswith(b"TX canal") for f in frames))
            status,code,timeout=await r.send(("dm",prefix.hex()),"TX privada")
            self.assertEqual(code,"11223344")
            m=Message("00:00","EU","TX privada",status=status)
            s.wait_ack(m,code,timeout)
            await asyncio.sleep(.3)
            self.assertEqual(m.status,"ACK recebido")
            self.assertTrue(any(f[0]==2 and f.endswith(b"TX privada") for f in frames))
        finally:
            if poll:
                poll.cancel()
                await asyncio.gather(poll,return_exceptions=True)
            await r.close()
            loop.remove_reader(master)
            os.close(master)
            os.close(slave)

if __name__=="__main__":
    unittest.main()
