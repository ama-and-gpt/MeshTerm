"""Small TSV catalogue. Portuguese source text is the stable lookup key.

Only software-owned text is passed to tr(); do not translate received
messages, node/channel names, keys, paths, or protocol field names.
"""
from pathlib import Path
from string import Formatter

DEFAULT = "pt-PT"
LANGUAGES = ("pt-PT", "en")
CATALOGUE = Path(__file__).resolve().with_name("languages.tsv")
_current = DEFAULT
_table = {}
_loaded = False
_catalogue_ok = False


def _fields(text):
    # Only plain positional placeholders are allowed in catalogue cells.
    result = []
    for _, field, spec, conv in Formatter().parse(text):
        if field is not None:
            if not field.isdecimal() or spec or conv:
                raise ValueError("Invalid translation placeholder")
            result.append(int(field))
    return sorted(result)


def load_catalogue(path=CATALOGUE):
    """Load UTF-8 TSV; a malformed row/translation falls back to Portuguese."""
    global _table, _loaded, _catalogue_ok
    _loaded = True
    _table = {}
    _catalogue_ok = False
    try:
        lines = Path(path).read_text(encoding="utf-8-sig").splitlines()
        header = lines[0].split("\t")
        if not header or header[0] != DEFAULT or "en" not in header or len(set(header)) != len(header):
            return False
        for line in lines[1:]:
            if not line:
                continue
            row = [v.replace(r"\n", "\n") for v in line.split("\t")]
            if len(row) != len(header) or not row[0] or row[0] in _table:
                continue
            try:
                fields = _fields(row[0])
            except ValueError:
                continue
            translations = {}
            for code, text in zip(header[1:], row[1:]):
                try:
                    if text and _fields(text) == fields:
                        translations[code] = text
                except ValueError:
                    pass
            _table[row[0]] = translations
        _catalogue_ok = bool(_table) and any("en" in v for v in _table.values())
        return _catalogue_ok
    except (OSError, UnicodeError, IndexError):
        return False


def set_language(code):
    global _current
    if not _loaded:
        load_catalogue()
    if code not in LANGUAGES:
        raise ValueError("Unsupported language")
    # Keep terminal usable even when the file is absent.
    _current = code if code == DEFAULT or _catalogue_ok else DEFAULT
    return _current


def get_language():
    return _current


def tr(source, *values):
    """Translate a static Portuguese source template; never mutate source data."""
    if not _loaded:
        load_catalogue()
    text = _table.get(source, {}).get(_current, source)
    if not values:
        return text
    try:
        return text.format(*values)
    except (IndexError, ValueError, KeyError):
        return source.format(*values)


def late(source, *values):
    """Defer rendering of persistent UI status until the active language is known."""
    return lambda: tr(source, *values)


def display_meta(meta):
    """Translate software-generated path information in old/new SQLite history."""
    parts = []
    for part in meta.split(" | "):
        n, sep, label = part.partition(" ")
        if part == "directo":
            parts.append(tr("directo"))
        elif sep and n.isdecimal() and label == "saltos":
            parts.append(tr("{0} saltos", n))
        else:
            parts.append(part)
    return " | ".join(parts)


def display_sender(sender, status):
    # An incoming node really named EU must remain EU.
    return tr("EU") if sender == "EU" and status else sender
