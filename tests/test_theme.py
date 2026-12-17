"""Regression tests for the full-screen phosphor theme switch."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meshterm import BBS


class ThemeTests(unittest.TestCase):
    def make_bbs(self, colors=256, pairs=256, supported=True, theme="amber"):
        c = SimpleNamespace(
            COLORS=colors, COLOR_PAIRS=pairs, COLOR_BLACK=0,
            COLOR_YELLOW=3, COLOR_GREEN=2, COLOR_WHITE=7,
            A_BOLD=1 << 20, A_REVERSE=1 << 18, A_DIM=1 << 19,
            has_colors=Mock(return_value=supported), start_color=Mock(),
            init_pair=Mock(), color_pair=lambda pair: pair << 8,
            error=type("CursesError", (Exception,), {}),
        )
        w = Mock()
        app = BBS(w, c, None, None, SimpleNamespace(theme=theme, ascii=False))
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


if __name__ == "__main__":
    unittest.main()
