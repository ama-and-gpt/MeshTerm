"""Receive-only filtering, persistence, history safety and keyboard operations."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from meshterm import BBS, State, Message
from history_store import HistoryStore
from message_filters import FilterBook, FilterError, filter_file
from language import set_language


class FilterTests(unittest.TestCase):
    def setUp(self):
        set_language("pt-PT")
        self.addCleanup(set_language,"pt-PT")
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"meshterm.filters.json"
        self.book=FilterBook(self.path)
        self.state=State(filters=self.book)
        self.key=("ch",0)

    def recv(self,sender,body,index=0):
        self.state.receive("ch",{"channel_idx":index,"text":f"{sender}: {body}"})

    def test_exact_sender_and_literal_unicode_content(self):
        self.book.set_rule("sender"," aviso ")
        self.book.set_rule("content","É [teste]")
        self.recv("AVISO","ola")
        self.recv("avisos","ola")
        self.recv("outro","um e\u0301 [TESTE] xyz")
        self.recv("outro","é teste")
        self.assertEqual(self.book.total,2)
        self.assertEqual([r.hits for r in self.book.rules],[1,1])
        self.assertEqual([m.text for m in self.state.history[self.key]],["ola","é teste"])
        self.assertEqual(self.state.unread[self.key],2)

    def test_first_match_counts_once_and_persists(self):
        self.book.set_rule("sender","aviso")
        self.book.set_rule("content","spam")
        self.recv("AVISO","spam")
        self.recv("other","Spam",1)
        loaded=FilterBook(self.path)
        self.assertEqual(loaded.total,2)
        self.assertEqual([r.hits for r in loaded.rules],[1,1])
        self.assertIsNone(self.state.history.get(self.key))
        self.assertEqual(self.state.unread[self.key],0)
        self.assertFalse(loaded.load_error)
        loaded.remove(0)
        self.assertEqual(FilterBook(self.path).total,2)

    def test_pause_disable_edit_and_reenable(self):
        self.book.set_rule("content","spam")
        self.recv("a","spam")
        self.book.toggle_all()
        self.recv("a","spam")
        self.assertEqual(self.book.total,1)
        self.assertEqual(len(self.state.visible_history(self.key)),1)
        self.book.toggle_all()
        self.assertEqual(self.state.visible_history(self.key),[])
        self.book.toggle(0)
        self.recv("a","spam")
        self.assertEqual(len(self.state.visible_history(self.key)),2)
        self.assertFalse(FilterBook(self.path).rules[0].enabled)
        self.book.set_rule("content","different",0)
        self.book.toggle(0)
        self.assertEqual(self.book.rules[0].hits,0)
        self.assertEqual(self.book.total,1)
        self.recv("a","different")
        self.assertEqual(self.book.total,2)

    def test_channel_unknown_sender_and_private_prefix(self):
        self.book.set_rule("sender","Canal")
        self.state.receive("ch",{"channel_idx":0,"text":"unnamed"})
        self.assertEqual(len(self.state.history[self.key]),1)
        prefix="aabbccddeeff"
        self.state.contacts[prefix+"00"*26]={"adv_name":"Contact","type":1}
        self.book.set_rule("sender",prefix.upper())
        self.state.receive("dm",{"pubkey_prefix":prefix,"text":"hello"})
        self.state.contacts[prefix+"00"*26]["adv_name"]="Renamed"
        self.state.receive("dm",{"pubkey_prefix":prefix,"text":"hello again"})
        self.assertEqual(self.book.total,2)
        self.assertNotIn(("dm",prefix),self.state.history)

    def test_local_output_ack_and_history_unchanged(self):
        self.book.set_rule("sender","EU")
        self.book.set_rule("content","spam")
        msg=Message("now","EU","spam",status="A aguardar ACK")
        self.state.add(self.key,msg,incoming=False)
        self.state.wait_ack(msg,"code",10)
        self.state.ack("code")
        self.assertEqual(self.book.total,0)
        self.assertEqual(self.state.visible_history(self.key),[msg])
        self.assertEqual(msg.status,"ACK recebido")

    def test_hidden_history_reversible_and_unread_recount(self):
        self.recv("one","spam")
        self.recv("two","hello")
        self.assertEqual(self.state.unread[self.key],2)
        self.book.set_rule("content","spam")
        self.state.recount_unread()
        self.assertEqual(self.state.unread[self.key],1)
        self.assertEqual([m.text for m in self.state.visible_history(self.key)],["hello"])
        self.assertEqual(len(self.state.history[self.key]),2)
        self.assertEqual(self.book.total,0)
        self.book.remove(0)
        self.state.recount_unread()
        self.assertEqual(self.state.unread[self.key],2)
        self.state.read_conversation(self.key)
        self.book.set_rule("content","spam")
        self.state.recount_unread()
        self.assertEqual(self.state.unread[self.key],0)

    def test_sqlite_new_blocked_not_stored_old_not_deleted(self):
        store=HistoryStore(Path(self.temp.name)/"history.sqlite3")
        self.addCleanup(store.close)
        self.state=State(store,self.book)
        self.state.identify({"public_key":"radio"})
        self.state.configure_channel(0,"Public",bytes(range(16)))
        self.recv("source","spam old")
        token=self.state.channel_tokens[0]
        self.book.set_rule("content","spam")
        self.recv("source","spam new")
        self.recv("source","ok")
        rows=store.load("radio",token)
        self.assertEqual([r[3] for r in rows],["spam old","ok"])
        self.assertEqual([m.text for m in self.state.visible_history(self.key)],["ok"])
        self.book.toggle_all()
        self.assertEqual([m.text for m in self.state.visible_history(self.key)],["spam old","ok"])

    def test_invalid_duplicate_and_corrupt_file_preserved(self):
        self.book.set_rule("content","SPAM")
        for value in (""," ","spam","x\x1b","x"*513):
            with self.subTest(value=value):
                before=self.path.read_bytes()
                with self.assertRaises(FilterError):
                    self.book.set_rule("content",value)
                self.assertEqual(self.path.read_bytes(),before)
        self.path.write_text("{bad",encoding="utf-8")
        book=FilterBook(self.path)
        self.assertTrue(book.load_error)
        self.assertIsNone(book.matching_index(self.key,Message("now","name","spam")))
        with self.assertRaises(FilterError):
            book.set_rule("content","new")
        self.assertEqual(self.path.read_text(),"{bad")

    def test_save_failure_transaction_and_retry_counter(self):
        self.book.set_rule("content","spam")
        before=self.path.read_bytes()
        with patch("message_filters.write_json_exclusive",side_effect=OSError("disk")):
            with self.assertRaises(FilterError):
                self.book.set_rule("sender","new")
            self.assertEqual(len(self.book.rules),1)
            self.recv("other","spam")
            self.assertTrue(self.book.save_error)
            self.assertEqual(self.book.total,1)
            self.assertEqual(self.path.read_bytes(),before)
        self.book.flush()
        self.assertFalse(self.book.save_error)
        self.assertEqual(FilterBook(self.path).total,1)

    def test_demo_file_separate(self):
        with patch("message_filters.Path.cwd",return_value=Path(self.temp.name)):
            self.assertNotEqual(filter_file(),filter_file(True))
            demo=FilterBook(filter_file(True))
            demo.set_rule("sender","DEMO")
            self.assertFalse(filter_file().exists())


class FilterUITests(unittest.TestCase):
    def setUp(self):
        set_language("pt-PT")
        self.addCleanup(set_language,"pt-PT")
        keys=("UP","DOWN","LEFT","RIGHT","ENTER","F1","F2","F3","F4","F5",
              "F6","F7","F8","F10","PPAGE","NPAGE","BACKSPACE")
        self.c=SimpleNamespace(**{"KEY_"+k:256+i for i,k in enumerate(keys)},
            A_REVERSE=1<<18,A_DIM=1<<19,A_BOLD=1<<20,has_colors=lambda:False,
            error=type("CursesError",(Exception,),{}))
        self.s=State()
        self.s.connected=True
        self.key=("ch",0)
        self.s.channels[0]="Public"
        self.s.known_channels.add(0)
        self.radio=Mock()
        self.w=Mock()
        self.w.getmaxyx.return_value=(20,40)
        self.app=BBS(self.w,self.c,self.s,self.radio,
                     SimpleNamespace(theme="amber",ascii=False,demo=True,columns=40),
                     windows_console=False)
        self.app.open(self.key)
        self.s.receive("ch",{"channel_idx":0,"text":"AVISO: spam frase"})
        self.s.drafts[self.key]="draft"

    def test_f7_b_confirmation_cancel_and_save(self):
        self.app.input(self.c.KEY_F7)
        self.app.input("b")
        self.assertEqual(self.app.page,"filter_form")
        self.assertEqual(self.app.filter_text,"AVISO")
        self.app.input("\r")
        self.app.input("\r") # no selected by default
        self.assertEqual(self.app.page,"filter_form")
        self.assertEqual(self.s.filters.rules,[])
        self.app.input("\r")
        self.app.input("s")
        self.assertEqual(self.app.page,"chat")
        self.assertEqual(self.s.drafts[self.key],"draft")
        self.assertEqual(self.s.visible_history(self.key),[])
        self.assertEqual(len(self.s.history[self.key]),1)
        self.radio.send.assert_not_called()
        self.assertIsNone(self.app.send_task)

    def test_selected_content_edit_manager_toggle_delete(self):
        self.app.input(self.c.KEY_F7)
        self.app.input("c")
        self.assertEqual(self.app.filter_text,"spam frase")
        self.app.input("\x15")
        for letter in "frase":
            self.app.input(letter)
        self.app.input("\r")
        self.app.input("s")
        self.assertEqual(self.s.filters.rules[0].pattern,"frase")
        self.app.input(self.c.KEY_F8)
        self.assertEqual(self.app.page,"filters")
        self.app.input(" ")
        self.assertFalse(self.s.filters.rules[0].enabled)
        self.app.input("d")
        self.app.input("\r")
        self.assertEqual(len(self.s.filters.rules),1)
        self.app.input("d")
        self.app.input("s")
        self.assertFalse(self.s.filters.rules)
        self.app.input("\x1b")
        self.assertEqual(self.app.page,"chat")
        self.assertEqual(self.s.drafts[self.key],"draft")
        self.app.input("b")
        self.app.input("c")
        self.assertEqual(self.s.drafts[self.key],"draftbc")
        self.radio.send.assert_not_called()

    def test_identity_change_prevents_return_to_old_chat(self):
        self.s.identify({"public_key":"old"})
        self.app.input(self.c.KEY_F8)
        self.s.identify({"public_key":"new"})
        self.app.input("\x1b")
        self.assertEqual(self.app.page,"home")


if __name__=="__main__":
    unittest.main()
