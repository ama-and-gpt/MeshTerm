import sys, tempfile, unittest, copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from meshterm import State, Message, Demo
from history_store import HistoryStore
from channel_tools import hashtag
from restore_tools import parse_rf_fields

class HistoryTests(unittest.TestCase):
    def test_persistence_isolation_and_slot_reuse(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"history.sqlite3"
            store=HistoryStore(path)
            s=State(store)
            s.identify({"public_key":"11"*32})
            key=("ch",1)
            s.configure_channel(1,*hashtag("#casa"))
            s.add(key,Message("10:00","BASE","hello"))
            dm=("dm","ab"*6)
            m=Message("10:00","EU","test",status="A aguardar ACK")
            s.add(dm,m)
            m.status="ACK recebido"
            s.history_update(m)
            store.close()
            store=HistoryStore(path)
            s=State(store)
            s.identify({"public_key":"11"*32})
            s.configure_channel(1,*hashtag("#casa"))
            self.assertEqual(s.history[key][0].text,"hello")
            self.assertEqual(s.history[dm][0].status,"ACK recebido")
            s.configure_channel(1,*hashtag("#outro"))
            self.assertFalse(s.history[key])
            s.configure_channel(3,*hashtag("#casa"))
            self.assertEqual(s.history[("ch",3)][0].text,"hello")
            s.identify({"public_key":"22"*32})
            s.configure_channel(1,*hashtag("#casa"))
            self.assertFalse(s.history[key])
            self.assertFalse(s.history[dm])
            store.close()

class RestoreTests(unittest.IsolatedAsyncioTestCase):
    async def test_merge_and_safety_copy(self):
        s=State(); r=Demo(s); await r.connect()
        doc,_=await r.backup_snapshot()
        doc["channels"].append({"name":"Private","secret":"ba"*16})
        doc["radio_settings"]=parse_rf_fields(["869,6","62.5","7","8","18"])
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                bad=copy.deepcopy(doc); bad["radio_settings"]["frequency"]=433000
                await r.apply_restore(bad,{"radio","channels"},d)
            self.assertEqual(list(Path(d).iterdir()),[])
            res=await r.apply_restore(doc,{"channels","radio"},d)
            self.assertEqual(res["changed"],2)
            self.assertTrue(res["backup"].exists())
            self.assertEqual(s.info["radio_freq"],869.6)
            self.assertEqual(s.channels[2],"Private")
            again=await r.apply_restore(doc,{"channels","radio"},d)
            self.assertEqual(again["changed"],0)
        await r.close()
