"""Navigation regression tests, independent of curses and real radio."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from meshterm import BBS, State
from language import set_language


class NavigationTests(unittest.TestCase):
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
        self.state.connected=True
        self.app=BBS(Mock(),self.c,self.state,Mock(),SimpleNamespace(theme="amber",ascii=False,demo=True))
        self.app.height=24
        self.app.width=40

    def select(self,index):
        for _ in range(index):
            self.app.input(self.c.KEY_DOWN)
        self.app.input(self.c.KEY_ENTER)

    def test_home_arrows_and_shortcuts_same_destination(self):
        for index,key,page in ((0,"1","channels"),(1,"2","contacts"),(2,"3","status"),
                               (3,"4","help"),(6,"7","channel_menu"),
                               (7,"8","contact_menu"),(8,"9","backup_menu"),
                               (10,"L","language"),(11,"F","filters")):
            with self.subTest(page=page):
                self.app.nav("home")
                self.select(index)
                self.assertEqual(self.app.page,page)
                self.app.nav("home")
                self.app.input(key)
                self.assertEqual(self.app.page,page)

    def test_menu_scroll_and_highlight_at_minimum_height(self):
        self.app.height=20
        self.app.nav("home")
        self.app.input(self.c.KEY_UP)
        self.assertEqual(self.app.sel,0)
        for _ in range(25):
            self.app.input(self.c.KEY_DOWN)
        self.assertEqual(self.app.sel,11)
        self.app.draw_menu(6,16)
        self.assertEqual(self.app.offset,2)
        calls=self.app.w.addstr.call_args_list
        self.assertTrue(any("F - Filtros" in a.args[2] and
                            a.args[3]&self.c.A_REVERSE and 6<=a.args[0]<16 for a in calls))
        self.app.input(self.c.KEY_ENTER)
        self.assertEqual(self.app.page,"filters")

    def test_submenus_use_same_shortcuts(self):
        with patch.object(self.app,"start_form") as start:
            for page,index,kind in (("channel_menu",0,"hashtag"),
                                    ("channel_menu",1,"private_new"),("channel_menu",2,"private_join"),
                                    ("channel_menu",3,"channel_link"),
                                    ("contact_menu",1,"contact_manual"),("contact_menu",2,"contact_link")):
                self.app.nav(page)
                self.select(index)
                start.assert_called_with(kind)
        self.app.nav("contact_menu")
        self.select(0)
        self.assertEqual(self.app.page,"contacts")
        for page,index in (("channel_menu",4),("contact_menu",3),("backup_menu",8)):
            self.app.nav(page)
            self.select(index)
            self.assertEqual(self.app.page,"home")

    def test_language_selection_initially_follows_current(self):
        set_language("en")
        self.app.nav("language")
        self.assertEqual(self.app.sel,1)
        with patch.object(self.app,"choose_language") as choose:
            self.app.input(self.c.KEY_UP)
            self.app.input("\r")
            choose.assert_called_once_with("pt-PT")
        self.app.language_return="backup_menu"
        self.app.nav("language")
        self.app.input(self.c.KEY_DOWN)
        self.app.input("\r")
        self.assertEqual(self.app.page,"backup_menu")

    def test_backup_quit_and_restore_confirm_default_cancel(self):
        self.app.nav("backup_menu")
        self.select(1)
        self.assertTrue(self.app.backup_private)
        self.assertEqual(self.app.page,"backup_confirm")
        self.app.input("\r")
        self.assertEqual(self.app.page,"backup_menu")
        self.app.radio.backup_snapshot.assert_not_called()
        self.app.input(self.c.KEY_F10)
        self.app.input("\r")
        self.assertFalse(self.app.confirm_quit)
        self.assertTrue(self.app.running)
        self.app.input(self.c.KEY_F10)
        self.app.input(self.c.KEY_RIGHT)
        self.app.input("\r")
        self.assertFalse(self.app.running)

    def test_restore_focus_space_numeric_and_explicit_confirmation(self):
        self.app.restore_doc={"name":"Test","radio_settings":{}}
        self.app.nav("restore_select")
        self.app.input(self.c.KEY_DOWN)
        self.app.input(" ")
        self.assertEqual(self.app.restore_selected,{"name"})
        self.app.input("3")  # missing field cannot be selected
        self.assertEqual(self.app.restore_selected,{"name"})
        self.app.input("2")
        self.assertEqual(self.app.restore_selected,set())
        self.app.input("\r")
        self.assertEqual(self.app.page,"restore_select")
        self.app.input("2")
        self.app.input("\r")
        self.assertEqual(self.app.page,"restore_confirm")
        with patch.object(self.app,"start_apply") as apply:
            self.app.input(self.c.KEY_RIGHT)
            self.app.input(self.c.KEY_LEFT)
            self.app.input("\r")
            apply.assert_not_called()
            self.assertEqual(self.app.page,"backup_menu")
            self.app.restore_doc={"name":"Test"}
            self.app.nav("restore_select")
            self.app.restore_selected={"name"}
            self.app.input("\r")
            self.app.input(self.c.KEY_RIGHT)
            self.app.input("\r")
            apply.assert_called_once_with({"name":"Test"},{"name"})

    def test_chat_and_forms_arrows_not_interpreted_as_shortcuts(self):
        self.app.nav("form")
        self.app.form_kind="hashtag"
        self.app.input("7")
        self.app.input(self.c.KEY_DOWN)
        self.assertEqual(self.app.form_text,"7")
        self.assertEqual(self.app.page,"form")
        self.state.known_channels.add(0)
        self.app.open(("ch",0))
        self.app.input(self.c.KEY_UP)
        self.assertEqual(self.app.offset,1)
        self.app.input("9")
        self.assertEqual(self.state.drafts[("ch",0)],"9")
        self.app.input(self.c.KEY_DOWN)
        self.assertEqual(self.app.offset,0)


if __name__=="__main__":
    unittest.main()
