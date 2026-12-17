"""Testes de estado e do adaptador USB, atraves de pseudo-terminal Linux."""
import asyncio
import os
import struct
import sys
import time
import tempfile
import json
import unittest
from pathlib import Path
from collections import deque
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from meshterm import State, Radio, Demo, Message, valid_text, clean, wrap, cells
from channel_tools import hashtag, named_channel, channel_uri, contact_uri, choose_slot, PUBLIC_KEY
from backup_tools import build_backup, save_backup, inspect_backup, official_path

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

class ManagementTests(unittest.TestCase):
    def test_hash_and_links(self):
        name,key=hashtag("test")
        self.assertEqual((name,key.hex()),("#test","9cd8fcf22a47333b591d96a2b848b73f"))
        self.assertEqual(channel_uri("meshcore://channel/add?name=%23test&secret="+key.hex()),(name,key))
        self.assertEqual(contact_uri("meshcore://contact/add?name=T-Deck&public_key="+"ab"*32+"&type=1"),("T-Deck","ab"*32))
        for bad in ("meshcore://channel/add?name=%23test&secret="+"aa"*16,
                    "meshcore://channel/add?name=Private&secret="+"00"*16,
                    "meshcore://channel/add?name=Private&secret="+"aa"*16+"&region_scope=Portugal"):
            with self.assertRaises(ValueError):
                channel_uri(bad)
    def test_safe_slot(self):
        name,key=hashtag("test")
        slots={0:("",bytes(16)),1:("occupied",b"a"*16),2:("",bytes(16))}
        self.assertEqual(choose_slot(slots,name,key),(2,True))
        slots[2]=(name,key)
        self.assertEqual(choose_slot(slots,name,key),(2,False))
        with self.assertRaises(ValueError):
            choose_slot(slots,name,b"b"*16)
        with self.assertRaises(ValueError):
            choose_slot(slots,"new",b"b"*16)
    def test_random_private(self):
        name,key=named_channel("Quinta")
        self.assertEqual(len(key),16)
        self.assertNotEqual(key,named_channel("Quinta")[1])

class BackupTests(unittest.IsolatedAsyncioTestCase):
    async def test_export_files(self):
        state=State()
        radio=Demo(state)
        await radio.connect()
        with tempfile.TemporaryDirectory() as d:
            official,meta=await radio.backup_snapshot(False)
            self.assertNotIn("private_key",official)
            self.assertEqual(official["radio_settings"]["frequency"],869525)
            self.assertEqual(official["radio_settings"]["bandwidth"],62500)
            self.assertEqual(official["channels"][0]["secret"],PUBLIC_KEY.hex())
            main,extra=save_backup(d,official,meta)
            self.assertTrue(main.name.startswith("DEMO_"))
            self.assertEqual(inspect_backup(main)["channels"],2)
            self.assertFalse(inspect_backup(main)["identity"])
            self.assertEqual(json.loads(extra.read_text())["slot_mapping"][2]["slot"],2)
            official,meta=await radio.backup_snapshot(True)
            main,extra=save_backup(d,official,meta)
            self.assertEqual(len(json.loads(main.read_text())["private_key"]),128)
            self.assertTrue(inspect_backup(main)["identity"])
            self.assertNotIn("private_key",json.loads(extra.read_text()))
        await radio.close()
    def test_path(self):
        self.assertEqual(official_path({"out_path_len":2,"out_path_hash_mode":1,"out_path":"aabbccdd"}),"aabb,ccdd")
        self.assertIsNone(official_path({"out_path_len":2,"out_path_hash_mode":0,"out_path":"aabb"}))
        self.assertIsNone(official_path({"out_path_len":-1}))
        self.assertEqual(official_path({"out_path_len":0}),"")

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
        name,secret=named_channel("Teste privado")
        idx,created=await r.add_channel(name,secret)
        self.assertTrue(created)
        self.assertEqual(await r.channel_secret(idx),(name,secret))
        self.assertEqual(await r.add_channel(name,secret),(idx,False))
        prefix,created=await r.add_chat_contact("Novo","ab"*32)
        self.assertTrue(created)
        self.assertTrue(s.can_send(("dm",prefix)))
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
        channels={0:(b"Public",PUBLIC_KEY),1:(b"",bytes(16)),2:(b"guardado",b"g"*16),3:(b"",bytes(16))}
        contacts={key:bytes([1,0,255])+bytes(64)+b"BASE".ljust(32,b"\0")+
                  struct.pack("<IiiI",int(time.time()),0,0,int(time.time()))}
        private_allowed=[True]
        rf=[869525,62500,8,8,20]
        name=[b"TEST-RADIO"]
        pos=[0,0]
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
                    send(bytes([5,1,rf[4],22])+bytes([0x42])*32+struct.pack("<ii",*pos)+bytes(4)+
                         struct.pack("<IIBB",*rf[:4])+name[0])
                elif op==11:
                    rf[:4]=struct.unpack("<IIBB",data[1:11])
                    send(b"\x00")
                elif op==12:
                    rf[4]=int.from_bytes(data[1:5],"little")
                    send(b"\x00")
                elif op==8:
                    name[0]=data[1:]
                    send(b"\x00")
                elif op==14:
                    pos[:]=struct.unpack("<ii",data[1:9])
                    send(b"\x00")
                elif op==22:
                    send(bytes([13,10,10,4])+bytes(4)+b"2026-12-17".ljust(12,b"\0")+
                         b"Heltec V3 emulada".ljust(40,b"\0")+b"1.0".ljust(20,b"\0")+bytes(2))
                elif op==4:
                    send(b"\x02"+struct.pack("<I",len(contacts)))
                    for contact_key,record in contacts.items():
                        send(b"\x03"+contact_key+record)
                    send(b"\x04"+struct.pack("<I",int(time.time())))
                elif op==20:
                    send(b"\x0c"+struct.pack("<HII",3980,1,100))
                elif op==31:
                    ch_name,secret=channels[data[1]]
                    send(bytes([18,data[1]])+ch_name.ljust(32,b"\0")+secret)
                elif op==32:
                    assert data[1]>0 and channels[data[1]]==(b"",bytes(16))
                    channels[data[1]]=(data[2:34].rstrip(b"\0"),data[34:50])
                    send(b"\x00")
                elif op==9:
                    new_key=data[1:33]
                    assert new_key not in contacts
                    contacts[new_key]=data[33:]+struct.pack("<I",int(time.time()))
                    send(b"\x00")
                elif op==59:
                    send(bytes([25,30,4]))
                elif op==43:
                    send(bytes([23])+struct.pack("<II",100,120))
                elif op==23:
                    send(b"\x0e"+bytes([0x35])*64 if private_allowed[0] else b"\x0f")
                elif op==7:
                    send(b"\x00")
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
            self.assertEqual(s.channels,{0:"Public",2:"guardado"})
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
            nm,sec=hashtag("quinta")
            self.assertEqual(await r.add_channel(nm,sec),(1,True))
            self.assertEqual(channels[1],(b"#quinta",sec))
            self.assertEqual(await r.add_channel(nm,sec),(1,False))
            self.assertEqual(await r.channel_secret(1),(nm,sec))
            self.assertEqual(channels[2],(b"guardado",b"g"*16))
            private_name,private_secret=named_channel("Casa")
            self.assertEqual(await r.add_channel(private_name,private_secret),(3,True))
            with self.assertRaises(ValueError):
                await r.add_channel(*hashtag("sem-espaco"))
            self.assertEqual(len([f for f in frames if f[0]==32]),2)
            new_key="ab"*32
            self.assertEqual(await r.add_chat_contact("T-DECK",new_key),(new_key[:12],True))
            self.assertTrue(s.can_send(("dm",new_key[:12])))
            self.assertEqual(await r.add_chat_contact("T-DECK",new_key),(new_key[:12],False))
            self.assertEqual(len([f for f in frames if f[0]==9]),1)
            official,meta=await r.backup_snapshot(False)
            self.assertNotIn("private_key",official)
            self.assertEqual(official["public_key"],"42"*32)
            self.assertEqual(official["radio_settings"]["frequency"],869525)
            self.assertEqual(official["radio_settings"]["bandwidth"],62500)
            self.assertEqual(official["auto_add_settings"]["auto_add_max_hops"],4)
            self.assertEqual(meta["optional"]["tuning"]["airtime_factor"],120)
            self.assertEqual(len(official["channels"]),4)
            self.assertEqual(len(official["contacts"]),2)
            self.assertEqual(len([f for f in frames if f[0]==23]),0)
            full,meta=await r.backup_snapshot(True)
            self.assertEqual(full["private_key"],"35"*64)
            self.assertEqual(len([f for f in frames if f[0]==23]),1)
            private_allowed[0]=False
            with self.assertRaises(RuntimeError):
                await r.backup_snapshot(True)
            await r.advertise()
            self.assertTrue(any(f==b"\x07" for f in frames))
            self.assertEqual(len([f for f in frames if f[0]==32]),2)
            self.assertEqual(len([f for f in frames if f[0]==9]),1)
            from tempfile import TemporaryDirectory
            from pathlib import Path
            import json
            import copy
            doc=copy.deepcopy(official)
            doc["name"]="RESTORED"
            doc["radio_settings"].update(frequency=869600,spreading_factor=7,tx_power=18)
            doc["position_settings"].update(latitude="38.712345",longitude="-9.123456")
            doc["contacts"].append(dict(doc["contacts"][0],public_key="91"*32,name="NOVO"))
            with TemporaryDirectory() as d:
                conflict=copy.deepcopy(doc)
                conflict["channels"].append({"name":"guardado","secret":"ff"*16})
                before=len([f for f in frames if f[0] in (8,9,11,12,14,32)])
                with self.assertRaises(ValueError):
                    await r.apply_restore(conflict,{"channels","radio"},d)
                self.assertEqual(len([f for f in frames if f[0] in (8,9,11,12,14,32)]),before)
                self.assertEqual(list(Path(d).iterdir()),[])
                result=await r.apply_restore(doc,{"radio","name","position","contacts","channels"},d)
                self.assertEqual(result["changed"],4)
                self.assertEqual(rf,[869600,62500,7,8,18])
                self.assertEqual(name[0],b"RESTORED")
                self.assertEqual(pos,[38712345,-9123456])
                self.assertIn(bytes.fromhex("91"*32),contacts)
                self.assertEqual(s.identity,"42"*32)
                previous=json.loads(result["backup"].read_text())
                self.assertEqual(previous["name"],"TEST-RADIO")
                self.assertEqual(previous["radio_settings"]["frequency"],869525)
                self.assertNotIn("private_key",previous)
                self.assertEqual(len(list(Path(d).iterdir())),2)
                again=await r.apply_restore(doc,{"radio","name","position","channels","contacts"},d)
                self.assertEqual(again["changed"],0)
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
