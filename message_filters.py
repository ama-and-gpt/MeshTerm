"""Local, literal receive filters; rules and counters contain no radio secrets."""
from dataclasses import asdict, dataclass, replace
from functools import cached_property
import json
from pathlib import Path
import tempfile
import unicodedata

from backup_tools import write_json_exclusive
from language import tr

MAX_RULES = 128
MAX_PATTERN = 512
KINDS = ("sender", "content")


class FilterError(ValueError):
    pass


def normalized(value):
    return unicodedata.normalize("NFKC", value).casefold().strip()


def valid_pattern(value):
    return (isinstance(value,str) and 0 < len(value) <= MAX_PATTERN and
            bool(normalized(value)) and all(c.isprintable() for c in value))


@dataclass(frozen=True)
class Rule:
    kind: str
    pattern: str
    enabled: bool = True
    hits: int = 0

    @cached_property
    def signature(self):
        return normalized(self.pattern)


def filter_file(demo=False):
    return Path.cwd()/("meshterm.demo.filters.json" if demo else "meshterm.filters.json")


class FilterBook:
    def __init__(self,path=None):
        self.path = Path(path) if path is not None else None
        self.rules = []
        self.enabled = True
        self.total = 0
        self.load_error = False
        self.save_error = False
        if self.path is not None:
            self.load()

    def load(self):
        try:
            with self.path.open(encoding="utf-8") as file:
                data = json.load(file)
            if (not isinstance(data,dict) or type(data.get("version")) is not int or
                data["version"] != 1 or type(data.get("enabled")) is not bool or
                type(data.get("total")) is not int or data["total"] < 0 or
                not isinstance(data.get("rules"),list) or len(data["rules"]) > MAX_RULES):
                raise ValueError
            rules, seen = [], set()
            for item in data["rules"]:
                if (not isinstance(item,dict) or item.get("kind") not in KINDS or
                    not valid_pattern(item.get("pattern")) or
                    type(item.get("enabled")) is not bool or
                    type(item.get("hits")) is not int or item["hits"] < 0):
                    raise ValueError
                rule = Rule(item["kind"],item["pattern"],item["enabled"],item["hits"])
                signature = (rule.kind,normalized(rule.pattern))
                if signature in seen:
                    raise ValueError
                seen.add(signature)
                rules.append(rule)
            if sum(r.hits for r in rules)>data["total"]:
                raise ValueError
            self.rules, self.enabled, self.total = rules,data["enabled"],data["total"]
        except FileNotFoundError:
            pass
        except (OSError,ValueError,TypeError):
            # Fail open and do not overwrite a damaged/unreadable file.
            self.load_error = True

    def _write(self,rules,enabled,total):
        if self.load_error:
            raise FilterError(tr('Ficheiro de filtros invalido.'))
        if self.path is None:
            return
        data = {"version":1,"enabled":enabled,"total":total,
                "rules":[asdict(rule) for rule in rules]}
        try:
            with tempfile.TemporaryDirectory(dir=self.path.parent,prefix=".meshterm-filters-") as directory:
                temp = Path(directory)/"filters.json"
                write_json_exclusive(temp,data)
                temp.replace(self.path)
        except (OSError,ValueError,TypeError) as exc:
            self.save_error = True
            raise FilterError(tr('Falha ao guardar filtros.')) from exc
        self.save_error = False

    def _commit(self,rules,enabled):
        self._write(rules,enabled,self.total)
        self.rules,self.enabled = rules,enabled

    def set_rule(self,kind,pattern,index=None):
        if kind not in KINDS or not valid_pattern(pattern):
            raise FilterError(tr('Filtro vazio ou invalido.'))
        pattern = pattern.strip()
        signature = (kind,normalized(pattern))
        if any((r.kind,normalized(r.pattern)) == signature for i,r in enumerate(self.rules) if i!=index):
            raise FilterError(tr('Filtro ja existe.'))
        rules = list(self.rules)
        if index is None:
            if len(rules)>=MAX_RULES:
                raise FilterError(tr('Limite de filtros atingido.'))
            rules.append(Rule(kind,pattern))
        else:
            old = rules[index]
            hits = old.hits if (old.kind,normalized(old.pattern))==signature else 0
            rules[index] = Rule(kind,pattern,old.enabled,hits)
        self._commit(rules,self.enabled)

    def toggle(self,index):
        rules = list(self.rules)
        rules[index] = replace(rules[index],enabled=not rules[index].enabled)
        self._commit(rules,self.enabled)

    def remove(self,index):
        rules = list(self.rules)
        del rules[index]
        self._commit(rules,self.enabled)

    def toggle_all(self):
        self._commit(list(self.rules),not self.enabled)

    def matching_index(self,key,msg):
        if self.load_error or not self.enabled or not self.rules:
            return None
        sender,body = normalized(msg.sender),normalized(msg.text)
        prefix = key[1].lower() if key[0]=="dm" else None
        for i,rule in enumerate(self.rules):
            if not rule.enabled:
                continue
            pattern = rule.signature
            if rule.kind=="sender":
                # Channel display names are not cryptographically authenticated.
                if ((pattern==sender and not (key[0]=="ch" and msg.sender=="Canal"))
                    or (prefix is not None and pattern==prefix)):
                    return i
            elif pattern in body:
                return i
        return None

    def reject(self,key,msg):
        """Count each newly rejected incoming message once, using first match."""
        index = self.matching_index(key,msg)
        if index is None:
            return False
        self.rules[index] = replace(self.rules[index],hits=self.rules[index].hits+1)
        self.total += 1
        self.flush()
        return True

    def flush(self):
        try:
            self._write(self.rules,self.enabled,self.total)
        except FilterError:
            # Keep live count on disk failure; retry on another hit or exit.
            pass
