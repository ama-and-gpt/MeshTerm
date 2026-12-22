"""Regression tests for the full-screen phosphor theme switch."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meshterm import BBS


class ThemeTests(unittest.TestCase):
    def make_bbs(self, colors=256, pairs=256, supported=True, theme="amber", windows_console=False):
        c = SimpleNamespace(
            COLORS=colors, COLOR_PAIRS=pairs, COLOR_BLACK=0,
            COLOR_YELLOW=3, COLOR_GREEN=2, COLOR_WHITE=7,
            A_BOLD=1 << 20, A_REVERSE=1 << 18, A_DIM=1 << 19,
            has_colors=Mock(return_value=supported), start_color=Mock(),
            init_pair=Mock(), color_pair=lambda pair: pair << 8,
            error=type("CursesError", (Exception,), {}),
        )
        w = Mock()
        app = BBS(w, c, None, None, SimpleNamespace(theme=theme, ascii=False), windows_console=windows_console)
        app.height = 25
        app.width = 80
        return app, c, w

    def test_distinct_pairs_and_full_redraw(self):
        app, c, w = self.make_bbs()
        self.assertEqual(c.init_pair.call_args_list, [
            call(1, 214, 0), call(2, 2, 0), call(3, 7, 0),
        ])
        for theme in (0, 1, 2, 0):
            app.theme = theme
            app.setup_theme()
            pair = c.color_pair(theme + 1)
            self.assertEqual(app.theme_attr, pair)
            w.bkgdset.assert_called_with(" ", pair)
            w.attrset.assert_called_with(pair)
            w.clear.assert_called_with()
            w.clearok.assert_called_with(True)
            for style in (0, c.A_BOLD, c.A_REVERSE, c.A_DIM):
                app.line(1, "same text", style)
                w.addstr.assert_called_with(1, 0, "same text", pair | style)
        self.assertEqual(w.clearok.call_count, 5)
        self.assertEqual(w.clear.call_count, 5)
        c.start_color.assert_called_once()
        self.assertEqual(c.init_pair.call_count, 3)

    def test_8_color_palette_and_initial_theme(self):
        app, c, w = self.make_bbs(colors=8, pairs=64, theme="white")
        c.init_pair.assert_any_call(1, 3, 0)
        self.assertEqual(app.theme_attr, c.color_pair(3))

    def test_single_pair_fallback(self):
        app, c, w = self.make_bbs(colors=8, pairs=2)
        for theme, color in enumerate((3, 2, 7)):
            app.theme = theme
            app.setup_theme()
            c.init_pair.assert_called_with(1, color, 0)
            w.clearok.assert_called_with(True)
            self.assertEqual(app.theme_attr, c.color_pair(1))

    def test_monochrome_fallback(self):
        for supported, pairs in ((False, 0), (True, 1)):
            with self.subTest(supported=supported):
                app, c, w = self.make_bbs(pairs=pairs, supported=supported)
                c.init_pair.assert_not_called()
                self.assertEqual(app.theme_attr, 0)
                app.theme = 1
                app.setup_theme()
                app.line(1, "plain", c.A_REVERSE)
                w.addstr.assert_called_with(1, 0, "plain", c.A_REVERSE)
                w.clearok.assert_called_with(True)

    def test_windows_uses_immutable_inverted_pairs_and_resets_attributes(self):
        app,c,w = self.make_bbs(windows_console=True)
        self.assertEqual(c.init_pair.call_args_list,[
            call(1,214,0),call(2,2,0),call(3,7,0),
            call(4,0,214),call(5,0,2),call(6,0,7),
        ])
        for theme in (0,1,2,0):
            app.theme = theme
            app.setup_theme()
            normal, inverse = c.color_pair(theme+1),c.color_pair(theme+4)
            self.assertEqual(app.theme_attr,normal)
            self.assertEqual(app.highlight_attr,inverse)
            w.reset_mock()
            app.line(1,"selected",c.A_REVERSE | c.A_BOLD)
            self.assertEqual(w.method_calls,[
                call.addstr(1,0,"selected",inverse|c.A_BOLD),
                call.attrset(normal),
            ])
            app.line(2,"normal")
            w.addstr.assert_called_with(2,0,"normal",normal)
            w.attrset.assert_called_with(normal)
        self.assertEqual(c.init_pair.call_count,6)

    def test_windows_limited_pairs_keep_normal_background(self):
        for pairs in (2,4,6):
            with self.subTest(pairs=pairs):
                app,c,w = self.make_bbs(pairs=pairs,windows_console=True)
                app.line(1,"> selected",c.A_REVERSE)
                w.addstr.assert_called_with(1,0,"> selected",app.theme_attr|c.A_BOLD)
                w.attrset.assert_called_with(app.theme_attr)

    def test_windows_frame_guard_and_minimum_terminal(self):
        from meshterm import State
        app,c,w = self.make_bbs(windows_console=True)
        app.s = State()
        app.args.demo = True
        app.args.columns = 40
        for physical_height in (19,20,21,24,37):
            with self.subTest(physical_height=physical_height):
                w.reset_mock()
                w.getmaxyx.return_value = (physical_height,120)
                app.render()
                logical = physical_height-1 if physical_height>20 else physical_height
                self.assertEqual(app.height,logical)
                for args in w.addstr.call_args_list:
                    self.assertLess(args.args[0],logical)
                w.move.assert_called_with(physical_height-1,0)
                if physical_height>20:
                    w.clrtoeol.assert_called_once_with()
                    self.assertEqual(w.method_calls[-4:],[
                        call.attrset(app.theme_attr),call.move(physical_height-1,0),
                        call.clrtoeol(),call.refresh()])
                else:
                    w.clrtoeol.assert_not_called()


if __name__ == "__main__":
    unittest.main()
