"""Reply selection must never transmit, retarget or discard a draft."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from meshterm import BBS, State, Message, HISTORY, LIMIT
from language import set_language


class MentionTests(unittest.TestCase):
    def setUp(self):
        set_language("pt-PT")
        self.addCleanup(set_language,"pt-PT")
        keys = ("UP","DOWN","LEFT","RIGHT","ENTER","F1","F2","F3","F4","F5",
                "F6","F7","F8","F10","PPAGE","NPAGE","BACKSPACE")
        self.c = SimpleNamespace(
            **{"KEY_"+key: 256+i for i,key in enumerate(keys)},
            A_REVERSE=1<<18,A_DIM=1<<19,A_BOLD=1<<20,
            has_colors=lambda:False,error=type("CursesError",(Exception,),{}),
        )
        self.state = State()
        self.state.connected = True
        self.key = ("ch",0)
        self.state.known_channels.add(0)
        self.state.channels[0] = "Public"
        self.window = Mock()
        self.window.getmaxyx.return_value = (20,40)
        self.radio = Mock()
        self.app = BBS(self.window,self.c,self.state,self.radio,
                       SimpleNamespace(theme="amber",ascii=False,demo=True,columns=40))
        self.app.open(self.key)

    def add(self, sender, text="ola", status=""):
        msg = Message("21/12 10:00",sender,text,status=status)
        self.state.add(self.key,msg,incoming=not status)
        return msg

    def begin(self):
        self.app.input(self.c.KEY_F7)
        self.assertTrue(self.app.selecting_messages)

    def check_no_send(self):
        self.radio.send.assert_not_called()
        self.assertIsNone(self.app.send_task)

    def test_select_incoming_and_prepend_exact_name(self):
        first = self.add("Estação São João")
        self.add("EU","local","Aceite pelo radio")
        last = self.add("EU","remote named EU")
        self.add("EU","local","ACK recebido")
        self.state.drafts[self.key] = "já escrevi"
        self.begin()
        self.assertIs(self.app.selected_message,last)
        self.app.input(self.c.KEY_UP)
        self.assertIs(self.app.selected_message,first)
        self.app.input(self.c.KEY_UP)
        self.assertIs(self.app.selected_message,first)
        self.app.input(self.c.KEY_DOWN)
        self.assertIs(self.app.selected_message,last)
        self.app.input(self.c.KEY_UP)
        self.app.input(self.c.KEY_ENTER)
        self.assertEqual(self.state.drafts[self.key],"@[Estação São João] já escrevi")
        self.assertFalse(self.app.selecting_messages)
        self.assertEqual(self.app.offset,0)
        self.check_no_send()

    def test_duplicate_and_r_shortcut(self):
        self.add("EU")
        self.state.drafts[self.key] = "@[EU] reply"
        self.begin()
        self.app.input("R")
        self.assertEqual(self.state.drafts[self.key],"@[EU] reply")
        self.begin()
        self.app.input("r")
        self.assertEqual(self.state.drafts[self.key],"@[EU] reply")
        self.check_no_send()

    def test_cancel_keeps_offset_draft_and_normal_keys(self):
        self.add("A")
        self.state.drafts[self.key] = "draft"
        self.app.offset = 4
        for cancel in ("\x1b",self.c.KEY_F7):
            self.begin()
            self.app.input("x")
            self.app.input(cancel)
            self.assertFalse(self.app.selecting_messages)
            self.assertEqual(self.app.page,"chat")
            self.assertEqual(self.app.offset,4)
            self.assertEqual(self.state.drafts[self.key],"draft")
        self.app.input("r")
        self.app.input(self.c.KEY_UP)
        self.assertEqual(self.state.drafts[self.key],"draftr")
        self.assertEqual(self.app.offset,5)
        self.check_no_send()

    def test_empty_mode_no_enter_send(self):
        self.add("EU","only outgoing","TX simulada")
        self.state.drafts[self.key] = "do not send"
        self.begin()
        self.assertIsNone(self.app.selected_message)
        self.app.input("\r")
        self.assertTrue(self.app.selecting_messages)
        self.assertEqual(self.state.drafts[self.key],"do not send")
        msg = self.add("new")
        self.app.input("\r")
        self.assertIsNone(self.app.selected_message)
        self.app.input(self.c.KEY_DOWN)
        self.assertIs(self.app.selected_message,msg)
        self.app.input("\r")
        self.assertEqual(self.state.drafts[self.key],"@[new] do not send")
        self.check_no_send()

    def test_byte_limit_never_truncates(self):
        self.add("É")
        mention = "@[É] "
        prefix_bytes = len(mention.encode("utf-8"))
        exact = "a"*(LIMIT-prefix_bytes)
        self.state.drafts[self.key] = exact+"é"
        self.begin()
        self.app.input("\r")
        self.assertTrue(self.app.selecting_messages)
        self.assertEqual(self.state.drafts[self.key],exact+"é")
        self.assertIn("140 B",self.app.notice)
        self.app.input("\x1b")
        self.state.drafts[self.key] = exact
        self.begin()
        self.app.input("\r")
        self.assertEqual(len(self.state.drafts[self.key].encode("utf-8")),LIMIT)
        self.assertEqual(self.state.drafts[self.key],mention+exact)
        self.check_no_send()

    def test_invalid_sender_and_readonly(self):
        self.state.drafts[self.key] = "draft"
        for name in ("Canal","","]foo","a[b","x\x1b"):
            with self.subTest(name=name):
                self.add(name)
                self.begin()
                self.app.input("\r")
                self.assertEqual(self.state.drafts[self.key],"draft")
                self.assertTrue(self.app.selecting_messages)
                self.app.input("\x1b")
        self.add("valid")
        self.state.connected = False
        self.begin()
        self.app.input("\r")
        self.assertEqual(self.state.drafts[self.key],"draft")
        self.assertTrue(self.app.selecting_messages)
        self.check_no_send()

    def test_arrival_equal_message_and_eviction(self):
        first = self.add("same")
        self.begin()
        second = self.add("same")
        self.assertEqual(first,second)
        self.assertIs(self.app.selected_message,first)
        self.app.input(self.c.KEY_DOWN)
        self.assertIs(self.app.selected_message,second)
        self.app.input(self.c.KEY_UP)
        self.assertIs(self.app.selected_message,first)
        for i in range(HISTORY):
            self.add(f"node{i}")
        self.state.drafts[self.key] = "untouched"
        self.app.input("\r")
        self.assertTrue(self.app.selecting_messages)
        self.assertIsNone(self.app.selected_message)
        self.assertEqual(self.state.drafts[self.key],"untouched")
        self.check_no_send()

    def test_conversation_change_clears_selection(self):
        self.add("old")
        self.begin()
        self.app.input(self.c.KEY_F1)
        self.assertFalse(self.app.selecting_messages)
        self.app.open(self.key)
        self.begin()
        self.state.identify({"public_key":"old"})
        self.state.identify({"public_key":"new"})
        self.app.input("\r")
        self.assertEqual(self.app.page,"home")
        self.assertFalse(self.app.selecting_messages)
        self.check_no_send()

    def test_private_and_ascii_display_only(self):
        prefix = "112233445566"
        self.state.contacts[prefix+"00"*26] = {"adv_name":"São João","type":1}
        self.key = ("dm",prefix)
        self.app.open(self.key)
        self.state.receive("dm",{"pubkey_prefix":prefix,"text":"olá"})
        self.app.args.ascii = True
        self.begin()
        self.app.input("\r")
        self.assertEqual(self.state.drafts[self.key],"@[São João] ")
        self.check_no_send()

    def test_long_message_visible_and_highlighted(self):
        for i in range(10):
            self.add(f"node{i}", "a"*140)
        self.app.offset = 2
        self.begin()
        self.app.input(self.c.KEY_PPAGE)
        self.assertEqual(self.app.selected_message.sender,"node4")
        self.app.render()
        calls = self.window.addstr.call_args_list
        self.assertTrue(any("node4" in a.args[2] and
                            a.args[3]&self.c.A_REVERSE and 6<=a.args[0]<14
                            for a in calls))
        self.assertEqual(self.app.offset,2)
        self.app.input("\x1b")
        self.assertEqual(self.app.offset,2)

    def test_wait_for_existing_send(self):
        self.add("A")
        self.app.send_task = Mock()
        self.app.send_task.done.return_value = False
        self.app.input(self.c.KEY_F7)
        self.assertFalse(self.app.selecting_messages)
        self.assertIn("envio",self.app.notice)
        self.app.send_task.done.return_value = True
        self.begin()


if __name__ == "__main__":
    unittest.main()
