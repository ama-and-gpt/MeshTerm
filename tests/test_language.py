"""Language catalogue, persisted preference and history compatibility."""
import ast
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

import language
from language import tr, set_language, get_language, display_meta, display_sender
from meshterm import State, Message, language_preference, write_preferences, prefs_file
from restore_tools import parse_rf_fields
from channel_tools import hashtag


class LanguageTests(unittest.TestCase):
    def setUp(self):
        language.load_catalogue()
        set_language("pt-PT")

    def tearDown(self):
        language.load_catalogue()
        set_language("pt-PT")

    def test_catalogue_complete(self):
        # Every literal UI source string must have an English entry with
        # a compatible template. The canonical PT history status stays in DB.
        table=language._table
        self.assertGreater(len(table),300)
        for file in ROOT.glob("*.py"):
            for n in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
                if (isinstance(n,ast.Call) and isinstance(n.func,ast.Name)
                    and n.func.id in ("tr","late") and n.args
                    and isinstance(n.args[0],ast.Constant) and isinstance(n.args[0].value,str)):
                    key=n.args[0].value
                    self.assertIn(key,table,f"{file.name}:{n.lineno}")
                    self.assertIn("en",table[key],f"{file.name}:{n.lineno}")
        self.assertTrue(all("en" in v for v in table.values()))

    def test_english_pt_and_history(self):
        s=State()
        s.receive("ch",{"channel_idx":5,"text":"EU: ACK recebido","path_len":2})
        msg=s.history[("ch",5)][0]
        self.assertEqual(msg.text,"ACK recebido")
        self.assertEqual(s.name(("ch",5)),"Canal 5")
        set_language("en")
        self.assertEqual(s.status,"Starting...")
        self.assertEqual(s.name(("ch",5)),"Channel 5")
        self.assertEqual(tr("ACK recebido"),"ACK received")
        self.assertEqual(msg.text,"ACK recebido")
        self.assertEqual(display_sender(msg.sender,msg.status),"EU")
        self.assertEqual(display_sender("EU","ACK recebido"),"ME")
        self.assertEqual(display_meta(msg.meta),"2 hops")
        self.assertEqual(display_meta("directo | SNR 12.0"),"direct | SNR 12.0")
        s.channels[5]="Canal 5"
        s.known_channels.add(5)
        self.assertEqual(s.name(("ch",5)),"Canal 5")
        with self.assertRaisesRegex(ValueError,"hashtag without spaces"):
            hashtag("abc def")
        with self.assertRaisesRegex(ValueError,"Invalid RF parameters"):
            parse_rf_fields(["invalid"]*5)
        set_language("pt-PT")
        self.assertEqual(s.status,"A iniciar...")
        self.assertEqual(tr("ACK recebido"),"ACK recebido")
        self.assertEqual(tr("Mensagem [{0}/{1} B]",1,140),"Mensagem [1/140 B]")

    def test_broken_catalogue_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"languages.tsv"
            p.write_text("pt-PT\ten\nNome {0}\tName {1}\nA iniciar...\tStarting...\n",encoding="utf-8")
            self.assertTrue(language.load_catalogue(p))
            set_language("en")
            self.assertEqual(tr("Nome {0}","X"),"Nome X")
            self.assertEqual(tr("A iniciar..."),"Starting...")
            self.assertFalse(language.load_catalogue(Path(d)/"missing.tsv"))
            self.assertEqual(set_language("en"),"pt-PT")
            self.assertEqual(tr("A iniciar..."),"A iniciar...")

    def test_preferences_legacy_and_language(self):
        with tempfile.TemporaryDirectory() as d,patch("meshterm.Path.cwd",return_value=Path(d)):
            p=prefs_file()
            write_preferences(p,{"theme":"green","columns":40})
            self.assertEqual(language_preference(),"pt-PT")
            write_preferences(p,{"theme":"green","columns":40,"language":"en"})
            self.assertEqual(language_preference(),"en")
            self.assertEqual(language_preference(demo=True),"pt-PT")
            self.assertEqual(json.loads(p.read_text())["theme"],"green")

if __name__=="__main__":
    unittest.main()
