#!/usr/bin/env python3
"""MeshTerm V1.0.1 — terminal BBS para MeshCore Companion USB."""
import argparse
import asyncio
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime
import logging
import sys
import time
import textwrap
import unicodedata
import json
import tempfile
import math
from language import DEFAULT, LANGUAGES, tr, late, set_language, get_language, display_meta, display_sender
from history_store import HistoryStore, channel_token
from restore_tools import read_document, plan_restore, current_rf, parse_rf_fields, validate_rf, change_count
from pathlib import Path
from backup_tools import build_backup, save_backup, inspect_backup, write_json_exclusive
from channel_tools import (hashtag, named_channel, channel_uri, contact_uri,
                           contact_record, choose_slot, hex_key, PUBLIC_KEY)

VERSION = "1.0.1"
LIMIT = 140  # limite conservador em bytes UTF-8
HISTORY = 200
TYPES = {0: "Outro", 1: "Chat", 2: "Repeater", 3: "Room", 4: "Sensor"}
THEMES = ("amber", "green", "white")


def clean(value):
    """Nao permitir que dados remotos introduzam sequencias de controlo."""
    return "".join(c if c.isprintable() else " " for c in str(value or ""))


def cells(s):
    return sum(0 if unicodedata.combining(c) else 2 if
               unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in s)


def cut(s, width):
    out = ""
    for c in s:
        if cells(out + c) > width:
            break
        out += c
    return out


def wrap(s, width):
    lines = []
    for line in textwrap.wrap(clean(s), max(1, width), break_long_words=True,
                              break_on_hyphens=False) or [""]:
        while cells(line) > width:
            p = cut(line, width)
            if not p:
                p = line[0]
            lines.append(p)
            line = line[len(p):]
        lines.append(line)
    return lines


def ack_code(x):
    return x.hex() if isinstance(x, bytes) else str(x or "").lower()


def valid_text(s):
    return bool(s.strip()) and len(s.encode("utf-8")) <= LIMIT


def stamp(ts=None):
    try:
        return datetime.fromtimestamp(ts if ts and ts > 0 else time.time()).strftime("%d/%m %H:%M")
    except (ValueError, OverflowError, OSError, TypeError):
        return "--:--"


@dataclass
class Message:
    stamp: str
    sender: str
    text: str
    meta: str = ""
    status: str = ""
    deadline: float = 0
    storage_id: int = None


class State:
    def __init__(self,store=None):
        self.connected = False
        self.status = late('A iniciar...')
        self.info = {}
        self.device = {}
        self.battery = None
        self.contacts = {}
        self.channels = {}
        self.known_channels = set()
        self.history = defaultdict(lambda: deque(maxlen=HISTORY))
        self.unread = defaultdict(int)
        self.drafts = {}
        self.current = None
        self.pending_acks = {}
        self.early_acks = {}
        self.last_rf = {}
        self.identity = None
        self.store = store
        self.history_error = False
        self.channel_tokens = {}
        self.loaded_tokens = set()

    @property
    def status(self):
        return self._status() if callable(self._status) else self._status

    @status.setter
    def status(self, value):
        self._status = value

    def identify(self, info):
        key = info.get("public_key")
        if self.identity is not None and key != self.identity:
            self.history.clear()
            self.unread.clear()
            self.drafts.clear()
            self.pending_acks.clear()
            self.early_acks.clear()
            self.current = None
            self.contacts.clear()
            self.channels.clear()
            self.known_channels.clear()
            self.last_rf.clear()
            self.channel_tokens.clear()
            self.loaded_tokens.clear()
        self.identity = key
        self.info = info
        if self.store and self.identity:
            try:
                for token in self.store.dm_tokens(self.identity):
                    self.load_history(("dm",token[3:]),token)
            except Exception:
                self.history_error=True

    def load_history(self,key,token):
        if not self.store or not token or token in self.loaded_tokens:
            return
        try:
            rows=self.store.load(self.identity,token)
            for rowid,ts,sender,text,meta,status in rows:
                if status=="A aguardar ACK":
                    status="Sem ACK (sessao anterior)"
                self.history[key].append(Message(ts,sender,text,meta,status,storage_id=rowid))
            self.loaded_tokens.add(token)
        except Exception:
            self.history_error=True

    def configure_channel(self,index,name,secret):
        token=channel_token(name,secret)
        old=self.channel_tokens.get(index)
        key=("ch",index)
        if old!=token:
            if old:
                self.loaded_tokens.discard(old)
            if old or key in self.history:
                if self.current==key:
                    self.current=None
                # A local slot can be reused. Never attribute old messages
                # or a draft to the new channel.
                self.history.pop(key,None)
                self.unread.pop(key,None)
                self.drafts.pop(key,None)
            if token:
                self.channel_tokens[index]=token
                self.loaded_tokens.discard(token)
                if self.identity:
                    self.load_history(key,token)
            else:
                self.channel_tokens.pop(index,None)

    def history_update(self,msg):
        if self.store and msg.storage_id is not None:
            try:
                self.store.update(msg.storage_id,msg.status)
            except Exception:
                self.history_error=True

    def matches(self, prefix):
        return [v for k, v in self.contacts.items() if k.startswith(prefix)]

    def contact_name(self, prefix):
        found = self.matches(prefix)
        return clean(found[0].get("adv_name") or prefix) if len(found) == 1 else prefix

    def name(self, key):
        kind, ident = key
        if kind != "ch":
            return self.contact_name(ident)
        name = self.channels.get(ident)
        if name is None or (ident not in self.known_channels and name == f"Canal {ident}"):
            return tr("Canal {0}", ident)
        return clean(name)

    def can_send(self, key):
        if not self.connected:
            return False
        kind, ident = key
        if kind == "ch":
            return ident in self.known_channels
        found = self.matches(ident)
        return len(found) == 1 and found[0].get("type") == 1

    def add(self, key, msg, incoming=True):
        self.history[key].append(msg)
        if self.store and self.identity:
            token=self.channel_tokens.get(key[1]) if key[0]=="ch" else "dm:"+key[1]
            if token:
                try:
                    msg.storage_id=self.store.append(self.identity,token,msg)
                    self.loaded_tokens.add(token)
                except Exception:
                    self.history_error=True
        if incoming and self.current != key:
            self.unread[key] += 1

    def receive(self, kind, data):
        if kind == "ch":
            idx = data.get("channel_idx")
            if not isinstance(idx, int) or not 0 <= idx <= 255:
                return
            key = ("ch", idx)
            self.channels.setdefault(idx, f"Canal {idx}")
            sender, sep, body = clean(data.get("text")).partition(": ")
            if not sep:
                body, sender = sender, "Canal"
        else:
            prefix = str(data.get("pubkey_prefix") or "").lower()
            if len(prefix) != 12 or any(c not in "0123456789abcdef" for c in prefix):
                return
            key = ("dm", prefix)
            sender, body = self.contact_name(prefix), clean(data.get("text"))
        meta = []
        path = data.get("path_len")
        if isinstance(path, int):
            meta.append("directo" if path == 255 else f"{path} saltos")
        if isinstance(data.get("SNR"), (int, float)):
            meta.append(f"SNR {data['SNR']:.1f}")
        if isinstance(data.get("RSSI"), (int, float)):
            meta.append(f"RSSI {data['RSSI']:.0f}")
        self.add(key, Message(stamp(data.get("sender_timestamp")), sender, body, " | ".join(meta)))

    def ack(self, code):
        if not code:
            return
        now = time.monotonic()
        msg = self.pending_acks.pop(code, None)
        if msg is not None:
            msg.status = "ACK recebido"
            self.history_update(msg)
        else:
            self.early_acks[code] = now

    def wait_ack(self, msg, code, timeout):
        if not code:
            msg.status = "Aceite; sem codigo ACK"
            self.history_update(msg)
            return
        if code in self.early_acks and time.monotonic() - self.early_acks.pop(code) < 10:
            msg.status = "ACK recebido"
        else:
            msg.status = "A aguardar ACK"
            msg.deadline = time.monotonic() + min(180, max(5, timeout))
            self.pending_acks[code] = msg
        self.history_update(msg)

    def tick(self):
        now = time.monotonic()
        for code, msg in list(self.pending_acks.items()):
            if now >= msg.deadline:
                msg.status = "Sem ACK (nao confirmado)"
                self.history_update(msg)
                del self.pending_acks[code]
        for code, ts in list(self.early_acks.items()):
            if now - ts > 10:
                del self.early_acks[code]

    def rows(self, page):
        if page == "channels":
            return [(("ch", i), f"{i:02}  {self.name(('ch', i))}") for i, n in sorted(self.channels.items())]
        result = []
        prefixes = set()
        for key, contact in sorted(self.contacts.items(),
                                   key=lambda x: (clean(x[1].get("adv_name")).casefold(), x[0])):
            prefix = key[:12]
            if prefix in prefixes:
                continue
            prefixes.add(prefix)
            name = self.contact_name(prefix)
            typ = tr(TYPES.get(contact.get("type"), "?"))
            if len(self.matches(prefix)) != 1:
                typ = tr('Ambiguo')
            result.append((("dm", prefix), f"{name} [{typ}] {prefix[:6]}"))
        for kind, prefix in self.history:
            if kind == "dm" and prefix not in prefixes:
                result.append((("dm", prefix), tr('{0} [desconhecido]', prefix)))
        return result


class Radio:
    """Adaptador para meshcore_py 2.3.25. Comandos serializados para nao disputar respostas."""
    def __init__(self, state, port, baud):
        self.s = state
        self.port = port
        self.baud = baud
        self.mc = None
        self.E = None
        self.lock = asyncio.Lock()

    def check(self, result, *types):
        if result is None or result.type not in types:
            reason = getattr(result, "payload", None)
            if isinstance(reason, dict):
                reason = reason.get("reason", tr('resposta inesperada'))
            raise RuntimeError(reason or tr('sem resposta do radio'))
        return result.payload or {}

    async def connect(self):
        from meshcore import MeshCore, EventType
        self.E = EventType
        await self.close()
        self.s.status = late('A ligar a {0}...', self.port)
        self.mc = await MeshCore.create_serial(self.port, self.baud, default_timeout=3)
        if self.mc is None:
            raise RuntimeError(tr('Sem resposta. Confirma firmware Companion USB.'))
        self.mc.auto_update_contacts = False

        async def on_ack(e):
            self.s.ack(ack_code(e.payload.get("code")))

        async def on_disc(e):
            self.s.connected = False
            self.s.status = late('USB desligado. F5 para tentar novamente.')

        async def on_contact(e):
            # NEW_CONTACT pode ser apenas candidato, nao contacto guardado.
            # A lista autoritativa e obtida por get_contacts.
            self.s.status = late('Novo anuncio detectado. F5 actualiza contactos.')

        self.mc.subscribe(self.E.ACK, on_ack)
        self.mc.subscribe(self.E.DISCONNECTED, on_disc)
        self.mc.subscribe(self.E.NEW_CONTACT, on_contact)
        # O handshake da biblioteca ja obtem SELF_INFO. Repetir apenas se necessario.
        info = self.mc.self_info
        if not info or not info.get("public_key"):
            info = self.check(await self.mc.commands.send_appstart(), self.E.SELF_INFO)
        self.s.identify(info)
        self.s.connected = True
        await self.refresh()

    async def refresh(self):
        if not self.mc or not self.s.connected:
            raise RuntimeError(tr('Radio desligado'))
        self.s.status = late('A ler radio / contactos / canais...')
        warnings = []
        async with self.lock:
            if not self.s.connected:
                return
            try:
                self.s.identify(self.check(await self.mc.commands.send_appstart(),self.E.SELF_INFO))
            except Exception:
                warnings.append("RF")
            for name, command, event, attr in (
                    ("radio", self.mc.commands.send_device_query, self.E.DEVICE_INFO, "device"),
                    ("contactos", self.mc.commands.get_contacts, self.E.CONTACTS, "contacts"),
                    ("bateria", self.mc.commands.get_bat, self.E.BATTERY, "battery")):
                try:
                    value = self.check(await command(), event)
                    if attr == "battery":
                        value = value.get("level")
                    setattr(self.s, attr, value)
                except Exception:
                    warnings.append(name)
            max_ch = self.s.device.get("max_channels", 1)
            channels = {}
            answered = set()
            for i in range(min(256, max(1, int(max_ch)))):
                if not self.s.connected:
                    break
                try:
                    p = self.check(await self.mc.commands.get_channel(i), self.E.CHANNEL_INFO)
                    name = clean(p.get("channel_name"))
                    if name:
                        channels[i] = name
                        answered.add(i)
                    self.s.configure_channel(i,p.get("channel_name",""),p.get("channel_secret"))
                except Exception:
                    self.s.configure_channel(i,"",None)
                    if i == 0:
                        warnings.append("canais")
            # manter historico de canais ja recebidos, mas so enviar para canais confirmados
            for kind, idx in self.s.history:
                if kind == "ch":
                    channels.setdefault(idx, f"Canal {idx}")
            self.s.channels = channels
            self.s.known_channels = answered
        if self.s.connected:
            self.s.status = lambda warnings=tuple(warnings): tr('Ligado.') + (tr(' Falha ao ler: ') + ", ".join(tr(w) for w in warnings) if warnings else "")

    async def poll(self):
        while self.s.connected:
            try:
                async with self.lock:
                    if not self.s.connected:
                        break
                    ev = await self.mc.commands.get_msg(timeout=3)
                if ev is None or ev.type == self.E.ERROR:
                    self.s.status = late('Nao foi possivel consultar a fila; nova tentativa.')
                    await asyncio.sleep(2)
                elif ev.type == self.E.CONTACT_MSG_RECV:
                    self.s.receive("dm", ev.payload)
                    await asyncio.sleep(.08)
                elif ev.type == self.E.CHANNEL_MSG_RECV:
                    self.s.receive("ch", ev.payload)
                    await asyncio.sleep(.08)
                elif ev.type == self.E.NO_MORE_MSGS:
                    await asyncio.sleep(1.3)
                else:
                    await asyncio.sleep(.15)
            except asyncio.CancelledError:
                raise
            except Exception:
                self.s.status = late('Erro de leitura USB. F5 para actualizar.')
                await asyncio.sleep(2)

    async def _read_slot(self, index):
        payload = self.check(await self.mc.commands.get_channel(index), self.E.CHANNEL_INFO)
        name, secret = payload.get("channel_name"), payload.get("channel_secret")
        if payload.get("channel_idx") != index or not isinstance(name, str) or not isinstance(secret, bytes) or len(secret) != 16:
            raise RuntimeError(tr('Resposta de canal invalida; nada alterado.'))
        return name, secret

    async def add_channel(self, name, secret):
        if not self.s.connected:
            raise RuntimeError(tr('Radio desligado.'))
        async with self.lock:
            if not self.s.connected:
                raise RuntimeError(tr('Radio desligado.'))
            n = self.s.device.get("max_channels")
            if not isinstance(n,int) or not 1 <= n <= 256:
                raise RuntimeError(tr('Limite de canais desconhecido; F5.'))
            # Ler todos os slots frescos antes de escrever. Falhar em caso de
            # resposta ausente ou ambigua, sem assumir que um slot esta livre.
            slots = {}
            for i in range(n):
                slots[i] = await self._read_slot(i)
            index, write = choose_slot(slots,name,secret)
            if write:
                # Ultima verificacao, sem outros comandos deste cliente no meio.
                if await self._read_slot(index) != ("",bytes(16)):
                    raise RuntimeError(tr('Posicao deixou de estar livre.'))
                self.check(await self.mc.commands.set_channel(index,name,secret), self.E.OK)
                if await self._read_slot(index) != (name,secret):
                    raise RuntimeError(tr('Escrita nao confirmada; F5 antes de repetir.'))
                # Um slot reutilizado nao pode herdar historico/rascunho antigo.
                key=("ch",index)
                self.s.history.pop(key,None)
                self.s.unread.pop(key,None)
                self.s.drafts.pop(key,None)
            self.s.channels[index] = name
            self.s.configure_channel(index,name,secret)
            self.s.known_channels.add(index)
            return index,write

    async def channel_secret(self,index):
        if not self.s.connected:
            raise RuntimeError(tr('Radio desligado.'))
        async with self.lock:
            name,secret=await self._read_slot(index)
            if not name or not any(secret):
                raise RuntimeError(tr('Canal indisponivel ou chave nula.'))
            return name,secret

    async def add_chat_contact(self,name,key):
        record=contact_record(name,key)
        if not self.s.connected:
            raise RuntimeError(tr('Radio desligado.'))
        async with self.lock:
            if not self.s.connected:
                raise RuntimeError(tr('Radio desligado.'))
            fresh=self.check(await self.mc.commands.get_contacts(),self.E.CONTACTS)
            self.s.contacts=fresh
            if key == self.s.identity:
                raise ValueError(tr('Nao podes adicionar o proprio no.'))
            if any(k != key and k.startswith(key[:12]) for k in fresh):
                raise ValueError(tr('Prefixo de chave ambiguo.'))
            if key in fresh:
                if fresh[key].get("type") != 1:
                    raise ValueError(tr('Contacto existente nao e Companion.'))
                return key[:12],False
            self.check(await self.mc.commands.add_contact(record),self.E.OK)
            self.s.contacts=self.check(await self.mc.commands.get_contacts(),self.E.CONTACTS)
            if key not in self.s.contacts or self.s.contacts[key].get("type") != 1:
                raise RuntimeError(tr('Contacto nao confirmado; F5.'))
            return key[:12],True

    async def backup_snapshot(self, include_private=False):
        async with self.lock:
            return build_backup(*(await self._capture_locked(include_private)))

    async def _capture_locked(self,include_private=False):
        if not self.s.connected:
            raise RuntimeError(tr('Radio desligado.'))
        cmd=self.mc.commands
        info=self.check(await cmd.send_appstart(),self.E.SELF_INFO)
        if info.get("public_key")!=self.s.identity:
            raise RuntimeError(tr('Identidade do radio mudou. Reconecta.'))
        device=self.check(await cmd.send_device_query(),self.E.DEVICE_INFO)
        contacts=self.check(await cmd.get_contacts(),self.E.CONTACTS)
        n=device.get("max_channels")
        if not isinstance(n,int) or not 1<=n<=256:
            raise RuntimeError(tr('Limite de canais desconhecido.'))
        slots={}
        for i in range(n):
            if not self.s.connected:
                raise RuntimeError(tr('Radio desligado durante leitura.'))
            slots[i]=await self._read_slot(i)
        optional={"unavailable":[]}
        for label,method,event in (
                ("autoadd",cmd.get_autoadd_config,self.E.AUTOADD_CONFIG),
                ("tuning",cmd.get_tuning,self.E.TUNING_PARAMS)):
            try:
                optional[label]=self.check(await method(),event)
            except Exception:
                optional["unavailable"].append(label)
        secret=None
        if include_private:
            # The firmware may deny this operation. Do not silently
            # label a backup without the identity as complete.
            ev=await cmd.export_private_key()
            if ev is None or ev.type != self.E.PRIVATE_KEY:
                raise RuntimeError(tr('Exportacao de identidade bloqueada pelo firmware.'))
            secret=ev.payload.get("private_key")
            if not isinstance(secret,bytes) or len(secret)!=64:
                raise RuntimeError(tr('Resposta de identidade incompleta.'))
        if not self.s.connected:
            raise RuntimeError(tr('Radio desligado durante leitura.'))
        return info,device,contacts,slots,optional,secret


    async def apply_restore(self,doc,selected,directory):
        self.last_safety_backup=None
        async with self.lock:
            capture=await self._capture_locked()
            info,device,contacts,slots,_,_=capture
            plan=plan_restore(doc,selected,info,device,contacts,slots)
            if not change_count(plan):
                return {"backup":None,"changed":0,"skipped":plan["skipped"]}
            official,meta=build_backup(*capture)
            main,extra=await asyncio.to_thread(save_backup,directory,official,meta)
            self.last_safety_backup=main
            if extra is None:
                raise RuntimeError(tr('Metadados de seguranca nao guardados.'))
            cmd=self.mc.commands
            try:
                for i,n,k in plan["channels"]:
                    if not self.s.connected or await self._read_slot(i)!=("",bytes(16)):
                        raise RuntimeError(tr('Posicao deixou de estar livre.'))
                    self.check(await cmd.set_channel(i,n,k),self.E.OK)
                    if await self._read_slot(i)!=(n,k):
                        raise RuntimeError(tr('Canal nao confirmado.'))
                    self.s.configure_channel(i,n,k)
                    self.s.channels[i]=n
                    self.s.known_channels.add(i)
                for record in plan["contacts"]:
                    fresh=self.check(await cmd.get_contacts(),self.E.CONTACTS)
                    pub=record["public_key"]
                    if any(k.startswith(pub[:12]) for k in fresh) or len(fresh)>=device["max_contacts"]:
                        raise RuntimeError(tr('Lista de contactos mudou; F5.'))
                    self.check(await cmd.add_contact(record),self.E.OK)
                    self.s.contacts=self.check(await cmd.get_contacts(),self.E.CONTACTS)
                    if pub not in self.s.contacts or self.s.contacts[pub].get("type")!=record["type"]:
                        raise RuntimeError(tr('Contacto nao confirmado.'))
                if plan["name"] is not None:
                    self.check(await cmd.set_name(plan["name"]),self.E.OK)
                if plan["position"] is not None:
                    self.check(await cmd.set_coords(*plan["position"]),self.E.OK)
                if plan["radio"] is not None:
                    r=plan["radio"]
                    if any(r[k]!=current_rf(info)[k] for k in ("frequency","bandwidth","spreading_factor","coding_rate")):
                        self.check(await cmd.set_radio(math.nextafter(r["frequency"]/1000,math.inf),
                            math.nextafter(r["bandwidth"]/1000,math.inf),r["spreading_factor"],r["coding_rate"]),self.E.OK)
                    if r["tx_power"]!=info["tx_power"]:
                        self.check(await cmd.set_tx_power(r["tx_power"]),self.E.OK)
                after=self.check(await cmd.send_appstart(),self.E.SELF_INFO)
                self.s.identify(after)
                if (after["public_key"]!=info["public_key"] or
                    plan["radio"] is not None and current_rf(after)!=plan["radio"] or
                    plan["name"] is not None and after["name"]!=plan["name"] or
                    plan["position"] is not None and (round(after["adv_lat"],6),round(after["adv_lon"],6))!=plan["position"]):
                    raise RuntimeError(tr('Configuracao nao confirmada na releitura.'))
            except Exception as exc:
                raise RuntimeError(tr('Alteracao possivelmente parcial. F5. ')+str(exc)) from exc
            return {"backup":main,"changed":change_count(plan),"skipped":plan["skipped"]}

    async def advertise(self):
        if not self.s.connected:
            raise RuntimeError(tr('Radio desligado.'))
        async with self.lock:
            if not self.s.connected:
                raise RuntimeError(tr('Radio desligado.'))
            self.check(await self.mc.commands.send_advert(flood=False),self.E.OK)

    async def send(self, key, text):
        if not valid_text(text) or not self.s.can_send(key):
            raise RuntimeError(tr('Destino ou texto invalido'))
        kind, ident = key
        async with self.lock:
            if not self.s.can_send(key):
                raise RuntimeError(tr('Destino indisponivel'))
            if kind == "ch":
                self.check(await self.mc.commands.send_chan_msg(ident, text), self.E.OK)
                return "Aceite pelo radio", "", 0
            c = self.s.matches(ident)[0]
            p = self.check(await self.mc.commands.send_msg(c, text), self.E.MSG_SENT)
            return "Aceite pelo radio", ack_code(p.get("expected_ack")), float(p.get("suggested_timeout", 10000)) / 800

    async def close(self):
        self.s.connected = False
        if self.mc:
            mc, self.mc = self.mc, None
            await mc.disconnect()


class Demo:
    """Simulacao local: nunca abre a porta USB e nunca transmite RF."""
    def __init__(self, state):
        self.s = state
        self.tasks = set()

    async def connect(self):
        self.s.identify({"name": "BBS-DEMO", "public_key": "00"*32,
                         "radio_freq": 869.525, "radio_bw": 62.5, "radio_sf": 8, "radio_cr": 8,
                         "tx_power": 20,"max_tx_power":22,"adv_lat":0.0,"adv_lon":0.0})
        self.s.device = {"model": "Heltec V3 (simulada)", "ver": "DEMO", "max_channels": 8,"max_contacts":100}
        self.s.battery = 3980
        self.s.connected = True
        self.s.contacts = {
            "a1b2c3d4e5f6"+"11"*26: {"adv_name": "ESTACAO-BASE", "type": 1},
            "b2c3d4e5f6a1"+"22"*26: {"adv_name": "QUINTA", "type": 1},
            "c3d4e5f6a1b2"+"33"*26: {"adv_name": "REPETIDOR", "type": 2},
            "d4e5f6a1b2c3"+"44"*26: {"adv_name": "METEO-EXT", "type": 4},
        }
        self.demo_slots = {i:("",bytes(16)) for i in range(8)}
        self.demo_slots[0]=("Public",PUBLIC_KEY)
        self.demo_slots[1]=hashtag("#teste")
        self.s.channels = {0: "Public", 1: "#teste"}
        self.s.known_channels = set(self.s.channels)
        for i,(name,secret) in self.demo_slots.items():
            self.s.configure_channel(i,name,secret)
        self.s.receive("ch", {"channel_idx": 0, "text": tr('ESTACAO-BASE: Boas, rede operacional!'),
                              "SNR": 8.5, "path_len": 1})
        self.s.receive("dm", {"pubkey_prefix": "b2c3d4e5f6a1", "text": tr('Ola! Teste de terminal.'),
                              "SNR": 10.0, "path_len": 0})
        await self.refresh()

    async def refresh(self):
        self.s.status = late('DEMO LOCAL - nenhum pacote RF.')

    async def poll(self):
        while self.s.connected:
            await asyncio.sleep(1)

    async def add_channel(self,name,secret):
        index,write=choose_slot(self.demo_slots,name,secret)
        if write:
            self.demo_slots[index]=(name,secret)
        self.s.channels[index]=name
        self.s.configure_channel(index,name,secret)
        self.s.known_channels.add(index)
        return index,write

    async def channel_secret(self,index):
        name,secret=self.demo_slots[index]
        if not name:
            raise RuntimeError(tr('Canal indisponivel.'))
        return name,secret

    async def add_chat_contact(self,name,key):
        record=contact_record(name,key)
        if key == self.s.identity:
            raise ValueError(tr('Nao podes adicionar o proprio no.'))
        if any(k != key and k.startswith(key[:12]) for k in self.s.contacts):
            raise ValueError(tr('Prefixo de chave ambiguo.'))
        if key in self.s.contacts:
            if self.s.contacts[key].get("type") != 1:
                raise ValueError(tr('Contacto existente nao e Companion.'))
            return key[:12],False
        self.s.contacts[key]=record
        return key[:12],True

    async def backup_snapshot(self, include_private=False):
        info=dict(self.s.info,manual_add_contacts=False,
                  adv_loc_policy=0,adv_type=1,max_tx_power=22,multi_acks=0,
                  telemetry_mode_base=0,telemetry_mode_loc=0,telemetry_mode_env=0)
        contacts={}
        for pub,c in self.s.contacts.items():
            contacts[pub]=dict({"flags":0,"adv_lat":0.0,"adv_lon":0.0,
                       "last_advert":0,"lastmod":0,"out_path_len":-1,
                       "out_path_hash_mode":0,"out_path":""},**c)
        return build_backup(info,self.s.device,contacts,self.demo_slots,
                            {"autoadd":{"config":30,"max_hops":0},"unavailable":[]},
                            bytes([0xab])*64 if include_private else None,demo=True)

    async def apply_restore(self,doc,selected,directory):
        self.last_safety_backup=None
        plan=plan_restore(doc,selected,self.s.info,self.s.device,self.s.contacts,self.demo_slots)
        if not change_count(plan):
            return {"backup":None,"changed":0,"skipped":plan["skipped"]}
        official,meta=await self.backup_snapshot(False)
        main,extra=save_backup(directory,official,meta)
        self.last_safety_backup=main
        if extra is None:
            raise RuntimeError(tr('Metadados de seguranca nao guardados.'))
        for i,n,k in plan["channels"]:
            self.demo_slots[i]=(n,k)
            self.s.configure_channel(i,n,k)
            self.s.channels[i]=n
            self.s.known_channels.add(i)
        for record in plan["contacts"]:
            self.s.contacts[record["public_key"]]=dict(record,lastmod=0)
        if plan["name"] is not None:
            self.s.info["name"]=plan["name"]
        if plan["position"] is not None:
            self.s.info["adv_lat"],self.s.info["adv_lon"]=plan["position"]
        if plan["radio"] is not None:
            r=plan["radio"]
            self.s.info.update(radio_freq=r["frequency"]/1000,radio_bw=r["bandwidth"]/1000,
                               radio_sf=r["spreading_factor"],radio_cr=r["coding_rate"],tx_power=r["tx_power"])
        return {"backup":main,"changed":change_count(plan),"skipped":plan["skipped"]}

    async def advertise(self):
        await asyncio.sleep(.2)

    async def send(self, key, text):
        if not valid_text(text) or not self.s.can_send(key):
            raise RuntimeError(tr('Destino ou texto invalido'))
        await asyncio.sleep(.3)
        if key[0] == "ch":
            return "TX simulada", "", 0
        code = f"{time.monotonic_ns() & 0xffffffff:08x}"

        async def ack_later():
            await asyncio.sleep(.75)
            self.s.ack(code)

        t = asyncio.create_task(ack_later())
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)
        return "TX simulada", code, 5

    async def close(self):
        self.s.connected = False
        for t in self.tasks:
            t.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)


class BBS:
    def __init__(self, win, curses, state, radio, args):
        self.w, self.c, self.s, self.radio, self.args = win, curses, state, radio, args
        self.page = "home"
        self.key = None
        self.sel = 0
        self.offset = 0
        self.theme = THEMES.index(args.theme)
        self.theme_attr = 0
        self._theme_pairs = None
        self.working = None
        self.poll_task = None
        self.send_task = None
        self.running = True
        self.width = self.height = 0
        self.x0 = 0
        self.confirm_quit = False
        self.notice = ""
        self.form_kind = ""
        self.form_step = 0
        self.form_values = []
        self.form_text = ""
        self.share = None
        self.backup_private = False
        self.backup_summary = []
        self.backup_result = None
        self.language_return = "home"
        self.restore_doc = None
        self.restore_selected = set()
        self.rf_fields = []
        self.rf_index = 0
        self.rf_pending = None
        self.setup_theme()

    def setup_theme(self):
        c = self.c
        self.theme_attr = 0
        try:
            if c.has_colors():
                if self._theme_pairs is None:
                    c.start_color()
                    amber = 214 if c.COLORS >= 256 else c.COLOR_YELLOW
                    colors = (amber, c.COLOR_GREEN, c.COLOR_WHITE)
                    # Keep each theme's pair immutable: reusing one pair can
                    # leave previously drawn cells unchanged on some terminals.
                    if c.COLOR_PAIRS >= len(THEMES) + 1:
                        for pair, color in enumerate(colors, 1):
                            c.init_pair(pair, color, c.COLOR_BLACK)
                        self._theme_pairs = tuple(c.color_pair(i)
                                                  for i in range(1, len(THEMES) + 1))
                    else:
                        self._theme_pairs = ()
                if self._theme_pairs:
                    self.theme_attr = self._theme_pairs[self.theme]
                elif c.COLOR_PAIRS >= 2:
                    # Fallback for terminals with only a single usable pair.
                    amber = 214 if c.COLORS >= 256 else c.COLOR_YELLOW
                    color = (amber, c.COLOR_GREEN, c.COLOR_WHITE)[self.theme]
                    c.init_pair(1, color, c.COLOR_BLACK)
                    self.theme_attr = c.color_pair(1)
        except c.error:
            pass

        # Apply the theme to empty cells as well as future text. Invalidate the
        # physical screen so even unchanged headings and footer are repainted.
        self.w.bkgdset(" ", self.theme_attr)
        self.w.attrset(self.theme_attr)
        self.w.clear()
        self.w.clearok(True)

    def line(self, y, text="", attr=0, x=0):
        if not 0 <= y < self.height or x >= self.width:
            return
        s = clean(text)
        if self.args.ascii:
            s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).encode("ascii", "replace").decode()
        # deixar a ultima celula livre evita erro em terminais curses pequenos.
        s = cut(s, max(0, self.width - x - 1))
        try:
            self.w.addstr(y, self.x0 + x, s, self.theme_attr | attr)
        except self.c.error:
            pass

    def center(self, y, text, attr=0):
        self.line(y, text, attr, max(0, (self.width - cells(text))//2))

    def nav(self, page):
        if page not in ("restore_file","restore_select","restore_confirm","backup_busy"):
            self.restore_doc=None
        self.form_values = []
        self.form_text = ""
        self.share = None
        self.page = page
        self.s.current = None
        self.sel = self.offset = 0
        self.notice = ""

    def open(self, key):
        self.key = key
        self.page = "chat"
        self.s.current = key
        self.s.unread[key] = 0
        self.offset = 0
        self.notice = ""

    def render(self):
        c = self.c
        h, w = self.w.getmaxyx()
        self.height = h
        self.width = min(w, self.args.columns)
        self.x0 = max(0, (w-self.width)//2)
        self.w.erase()
        if h < 20 or w < 40:
            self.line(0, tr('MeshTerm: mínimo 40x20.'))
            self.line(1, tr('Aumenta o terminal. F10 sai.'))
            self.w.refresh()
            return
        rule = "-" * (self.width - 1)
        title = "M E S H T E R M   /   B B S"
        self.center(0, title, c.A_BOLD)
        self.center(1, f"V{VERSION}    MESHCORE USB    {'DEMO' if self.args.demo else tr('SERIE')}")
        self.line(2, rule)
        conn = "ONLINE" if self.s.connected else "OFFLINE"
        bat = f"  {self.s.battery/1000:.2f}V" if isinstance(self.s.battery, (int,float)) else ""
        who = clean(self.s.info.get("name", "---"))
        self.line(3, f"{conn}  {who}{bat}", c.A_BOLD)
        self.line(4, rule)
        if self.page == "home":
            self.center(5 if h==20 else 6, tr('MENU PRINCIPAL'), c.A_REVERSE)
            unread_ch = sum(n for k,n in self.s.unread.items() if k[0] == "ch")
            unread_dm = sum(n for k,n in self.s.unread.items() if k[0] == "dm")
            for y, t in enumerate((
                tr('1 - Canais / Publico ({0} por ler)', unread_ch),
                tr('2 - Contactos / Privadas ({0})', unread_dm),
                tr('3 - Estado do terminal'),
                tr('4 - Ajuda / comandos'),
                tr('5 - Actualizar / ligar'),
                tr('6 - Fosforo: {0}', THEMES[self.theme].upper()),
                tr('7 - Criar / juntar canal'),
                tr('8 - Nova conversa / contacto'),
                tr('9 - Backup / ferramentas'),
                tr('0 - Terminar sessao')), 6 if h==20 else 7):
                self.line(y, t, c.A_BOLD if y == 8 else 0, 2)
            self.line(h-4, tr('0-9 | L: Idioma / Language'))
        elif self.page in ("channels", "contacts"):
            rows = self.s.rows(self.page)
            self.line(6, tr('CANAIS') if self.page == "channels" else tr('CONTACTOS'), c.A_REVERSE)
            view = max(1,h-12)
            self.sel = min(self.sel, max(0, len(rows)-1))
            self.offset = max(0, min(self.offset, self.sel))
            if self.sel >= self.offset+view:
                self.offset = self.sel-view+1
            if not rows:
                self.line(8, tr('Nenhum registo. F5 actualiza.'))
            for i,(key,name) in enumerate(rows[self.offset:self.offset+view], self.offset):
                n = self.s.unread[key]
                mark = f"*{n} " if n else "   "
                # asegurar visibilidade das novas mensagens em ecras de 40 colunas
                self.line(8+i-self.offset, (">" if i==self.sel else " ")+mark+name,
                          c.A_REVERSE if i==self.sel else 0)
            self.line(h-4, tr('N: novo  K: chave  ENTER: abrir') if self.page=="channels"
                      else tr('N: nova conversa  ENTER: abrir'))
        elif self.page == "backup_menu":
            self.line(6,tr('BACKUP / FERRAMENTAS'),c.A_REVERSE)
            for y,line in enumerate([tr('1 - Backup sem chave de identidade'),
                tr('2 - Backup com identidade privada'),tr('3 - Verificar ficheiro de backup'),
                tr('4 - Guardar preferencias locais'),tr('5 - Enviar anuncio directo'),
                tr('6 - Restauro selectivo'),tr('7 - Configuracao RF'),
                tr('8 - Idioma / Language'),tr('ESC - Voltar')],7):
                self.line(y,line)
            self.line(h-4,tr('Backups ficam no PC, nao na rede.'))
        elif self.page == "language":
            self.line(6,tr("IDIOMA / LANGUAGE"),c.A_REVERSE)
            for i,(code,label) in enumerate(zip(LANGUAGES,("Português (pt-PT)","English (en)")),1):
                selected=get_language()==code
                self.line(7+i,(">" if selected else " ")+f"{i} - {label}",c.A_REVERSE if selected else 0)
            self.line(12,tr("Idioma: {0}",get_language()))
            self.line(h-4,tr("Escolhe o idioma [1-2]."))
        elif self.page == "backup_confirm":
            self.line(6,tr('CONFIRMAR BACKUP'),c.A_REVERSE)
            self.draw_text([tr('Nome, radio, contactos, canais.'),
                tr('Inclui SEGREDOS de canais.'),
                tr('INCLUI CHAVE PRIVADA DE IDENTIDADE.') if self.backup_private else tr('Nao inclui chave privada do no.'),
                tr('JSON sem palavra-passe.'),
                tr('Guarda em local seguro.'),
                tr('Criar backup local? S/N')],8,h-4)
        elif self.page == "backup_busy":
            self.line(6,tr('A PROCESSAR CONFIGURACAO'),c.A_REVERSE)
            self.line(8,tr('Aguarda; nao retires o USB.'))
        elif self.page == "backup_result":
            self.line(6,tr('RESULTADO DO BACKUP / RESTAURO'),c.A_REVERSE)
            self.draw_text(self.backup_summary,8,h-4)
        elif self.page == "backup_inspect":
            self.line(6,tr('VERIFICAR JSON'),c.A_REVERSE)
            self.line(8,tr('Caminho do ficheiro de backup:'))
            text=self.form_text
            while cells(text)>self.width-4:
                text=text[1:]
            self.line(10,"> "+text,c.A_BOLD)
            self.line(12,tr('So verifica; nao altera o radio.'))
            self.line(h-4,tr('ENTER verifica  ESC cancela'))
        elif self.page == "restore_file":
            self.line(6,tr('RESTAURO SELECTIVO'),c.A_REVERSE)
            self.line(8,tr('Caminho do JSON MeshCore:'))
            tail=self.form_text
            while cells(tail)>self.width-4:
                tail=tail[1:]
            self.line(10,"> "+tail,c.A_BOLD)
            self.line(12,tr('CTRL-U limpa o campo.'))
            self.line(h-4,tr('ENTER abre  ESC cancela'))
        elif self.page == "restore_select":
            self.line(6,tr('ESCOLHER O QUE RESTAURAR'),c.A_REVERSE)
            self.line(7,tr('Origem: ')+clean(self.restore_doc.get("name","?")))
            for y,(section,label,field) in enumerate(self.restore_options(),8):
                mark="x" if section in self.restore_selected else " "
                self.line(y,f"{y-7} [{mark}] {label}"+(tr(' (ausente)') if field not in self.restore_doc else ""))
            self.line(14,tr('Identidade mantida; so novos canais.'))
            self.line(h-4,tr('1-5 alterna  ENTER confirma'))
        elif self.page == "restore_confirm":
            self.line(6,tr('CONFIRMAR RESTAURO'),c.A_REVERSE)
            self.draw_text([", ".join(label for section,label,_ in self.restore_options() if section in self.restore_selected),
                            tr('Backup de seguranca antes da escrita.'),
                            tr('Canais/contactos: apenas novos.'),
                            tr('RF/localizacao podem mudar.') if self.restore_selected & {"radio","position"} else tr('Identidade nao sera alterada.'),
                            tr('Aplicar? S/N')],7,h-4)
            self.line(h-4,tr('S - aplicar   N/ESC - cancelar'))
        elif self.page == "rf_edit":
            self.line(6,tr('CONFIGURACAO RF'),c.A_REVERSE)
            for i,label in enumerate((tr('Freq. MHz'),"BW kHz","SF","CR","TX dBm")):
                self.line(8+i,(">" if i==self.rf_index else " ")+f"{label:12} {self.rf_fields[i]}",
                          c.A_REVERSE if i==self.rf_index else 0)
            self.line(14,tr('CTRL-U limpa. Setas mudam campo.'))
            self.line(h-4,tr('ENTER avanca/confirma  ESC cancela'))
        elif self.page == "rf_confirm":
            self.line(6,tr('CONFIRMAR CONFIGURACAO RF'),c.A_REVERSE)
            r=self.rf_pending
            self.draw_text([f"{r['frequency']/1000:g} MHz / {r['bandwidth']/1000:g} kHz",
                            f"SF{r['spreading_factor']} CR{r['coding_rate']} TX {r['tx_power']} dBm",
                            tr('Pode perder ligacao com outros nos.'),
                            tr('Respeita frequencia/potencia locais.'),
                            tr('Backup antes de escrever. S/N')],8,h-4)
            self.line(h-4,tr('S - aplicar   N/ESC - cancelar'))
        elif self.page == "advert_confirm":
            self.line(6,tr('ANUNCIO DIRECTO'),c.A_REVERSE)
            self.draw_text([tr('Enviar um anuncio do no?'),
                            tr('Transmite a identidade do radio.'),
                            tr('Confirmar? S/N')],8,h-4)
        elif self.page == "channel_menu":
            self.line(6,tr('CRIAR / JUNTAR CANAL'),c.A_REVERSE)
            for y,line in enumerate([tr('1 - Juntar / criar #hashtag'),
                tr('2 - Criar canal privado'),tr('3 - Juntar canal privado'),
                tr('4 - Importar link MeshCore'),tr('ESC - Voltar')],8):
                self.line(y,line)
            self.line(h-4,tr('So usa posicoes livres do radio.'))
        elif self.page == "contact_menu":
            self.line(6,tr('NOVA CONVERSA'),c.A_REVERSE)
            for y,line in enumerate([tr('1 - Escolher contacto existente'),
                tr('2 - Adicionar por chave publica'),
                tr('3 - Importar link de contacto'),tr('ESC - Voltar')],8):
                self.line(y,line)
            self.line(h-4,tr('Abre o chat sem transmitir.'))
        elif self.page == "form":
            labels = self.form_labels()
            self.line(6,labels[0],c.A_REVERSE)
            self.line(8,labels[1][self.form_step],c.A_BOLD)
            if self.form_kind in ("private_new","private_join"):
                self.line(10,tr('Nome e chave partilhados em privado.'))
            elif self.form_kind=="hashtag":
                self.line(10,tr('Exemplo: #quinta (nao e privado)'))
            elif self.form_kind in ("channel_link","contact_link"):
                self.line(10,tr('Cola o link meshcore://... completo.'))
            elif self.form_kind=="contact_manual":
                self.line(10,tr('Chave publica de 64 caracteres hex.'))
            masked = self.form_kind=="private_join" and self.form_step==1 or self.form_kind=="channel_link"
            shown = "*"*len(self.form_text) if masked else self.form_text
            tail=shown
            while cells(tail) > self.width-4:
                tail=tail[1:]
            self.line(12,"> "+tail,c.A_BOLD)
            self.line(13,tr('{0} caracteres', len(self.form_text)))
            self.line(h-4,tr('ENTER continua  ESC cancela'))
        elif self.page == "confirm_add":
            self.line(6,tr('CONFIRMAR ALTERACAO'),c.A_REVERSE)
            self.line(8,tr('Canal') if self.form_kind.startswith(("private","channel","hashtag")) else tr('Contacto'))
            self.draw_text([self.form_values[0],tr('Adicionar ao radio? S/N'),
                            tr('Nao transmite mensagens.')],9,h-4)
        elif self.page == "busy_add":
            self.line(6,tr('A GUARDAR / LER RADIO'),c.A_REVERSE)
            self.line(8,tr('Aguarda a resposta da Heltec.'))
        elif self.page == "share":
            self.line(6,tr('CHAVE DO CANAL'),c.A_REVERSE)
            if self.share:
                name,secret=self.share
                self.line(8,name,c.A_BOLD)
                self.line(10,secret.hex(),c.A_BOLD)
                self.line(12,tr('Partilha apenas com quem autorizas.'))
                self.line(13,tr('ESC oculta a chave.'))
        elif self.page == "chat":
            if self.s.current != self.key:
                self.nav("home")
                return
            self.line(5, (tr('CANAL: ') if self.key[0]=="ch" else tr('PRIVADA: '))+self.s.name(self.key), c.A_REVERSE)
            lines = []
            for msg in self.s.history[self.key]:
                # mostrar timestamp, origem e estado numa linha compacta
                lines.extend((x, c.A_BOLD) for x in wrap(f"{msg.stamp} {display_sender(msg.sender,msg.status)}", self.width-1))
                lines.extend((x, 0) for x in wrap(msg.text, self.width-1))
                detail = " / ".join(part for part in (display_meta(msg.meta), tr(msg.status)) if part)
                if detail:
                    lines.extend((x, c.A_DIM) for x in wrap(detail, self.width-1))
                lines.append(("", 0))
            count = max(1,h-12)
            self.offset = min(self.offset, max(0,len(lines)-count))
            end = max(0,len(lines)-self.offset)
            for y, (line, attr) in enumerate(lines[max(0,end-count):end], 6):
                self.line(y,line,attr)
            self.line(h-6, rule)
            draft = self.s.drafts.get(self.key, "")
            enabled = self.s.can_send(self.key)
            self.line(h-5, (tr('Mensagem [{0}/{1} B]', len(draft.encode('utf-8')), LIMIT)
                           if enabled else tr('Somente leitura / sem destino valido')), c.A_BOLD)
            tail = draft
            while cells(tail) > self.width-4:
                tail = tail[1:]
            self.line(h-4, "> "+tail, c.A_BOLD)
            self.line(h-3, tr('ENTER envia  PgUp/PgDn  ESC volta'))
        elif self.page == "status":
            self.line(6,tr('ESTADO DO TERMINAL'),c.A_REVERSE)
            d,i = self.s.device,self.s.info
            entries = [
                tr('Modelo: {0}', tr(d.get('model','---')) if self.args.demo else d.get('model','---')),
                f"Firmware: {d.get('ver','---')}",
                tr('Porta: {0}', self.args.port or 'DEMO'),
                f"Baud: {self.args.baud}",
                f"Freq: {i.get('radio_freq','---')} MHz",
                f"BW: {i.get('radio_bw','---')} kHz SF{i.get('radio_sf','?')}",
                f"CR: {i.get('radio_cr','?')}  TX: {i.get('tx_power','?')} dBm",
                tr('Contactos: {0}  Canais: {1}', len(self.s.contacts), len(self.s.known_channels)),
                tr('Chave: {0}...', str(i.get('public_key','---'))[:12]),
                tr('Historico: ')+(tr('ERRO') if self.s.history_error else "SQLite" if self.s.store else "RAM"),
                tr('Idioma: {0}',get_language()),
                tr('Estado: ')+self.s.status,
            ]
            self.draw_text(entries, 7, h-4)
        elif self.page == "help":
            self.line(6,tr('AJUDA'),c.A_REVERSE)
            self.draw_text([tr('ESC: menu / voltar'), tr('F1: canais   F2: contactos'),
                            tr('F3: estado   F4: ajuda'), tr('F5: actualiza / liga'),
                            tr('F6: cor      F10: sair'), tr('7/N: criar ou juntar canal.'),
                            tr('8/N: nova conversa / contacto.'),
                            tr('K: mostrar chave na lista de canais.'), tr('9: backup e ferramentas.'), tr('L: idioma (menu principal).'), tr('Setas + ENTER: abrir conversa.'),
                            tr('Escreve a mensagem e usa ENTER.'), tr('PgUp/PgDn: ler historico.'),
                            tr('Canal: aceite pelo radio != entrega.'), tr('Privada: ACK confirma recepcao.'),
                            tr('Sem reenvio automatico. Historico local.')], 7,h-4)
        if self.page != "chat":
            self.line(h-3, rule)
        self.line(h-2, self.notice or (tr('Historico: erro de acesso ao disco') if self.s.history_error else self.s.status), c.A_BOLD)
        self.line(h-1, tr('Sair? S/N') if self.confirm_quit else tr('ESC MENU | F5 ACT | F6 COR | F10 SAIR'))
        self.w.refresh()

    def draw_text(self, lines, start, end):
        flat = [part for line in lines for part in wrap(line,self.width-1)]
        visible = max(0,end-start)
        self.offset = min(self.offset, max(0,len(flat)-visible))
        for y, text in enumerate(flat[self.offset:self.offset+visible],start):
            self.line(y,text)

    async def connect(self):
        try:
            if self.poll_task:
                self.poll_task.cancel()
                await asyncio.gather(self.poll_task,return_exceptions=True)
            await self.radio.connect()
            self.poll_task = asyncio.create_task(self.radio.poll())
        except Exception as exc:
            self.s.connected = False
            self.s.status = lambda detail=clean(exc): tr('Falha: ') + detail
            logging.warning(tr('Falha na ligacao: %s'), exc)
            try:
                await self.radio.close()
            except Exception:
                pass

    async def refresh(self):
        self.notice = ""
        if self.s.connected:
            try:
                await self.radio.refresh()
            except Exception as exc:
                self.notice = tr('Falha: ') + clean(exc)
        else:
            await self.connect()

    def start_refresh(self):
        if self.working and not self.working.done():
            self.notice = tr('Aguarda a operacao em curso.')
        elif self.send_task and not self.send_task.done():
            self.notice = tr('Aguarda o envio.')
        else:
            self.working = asyncio.create_task(self.refresh())

    async def send(self,key,text):
        try:
            status,code,timeout = await self.radio.send(key,text)
            msg = Message(stamp(), "EU",text,status=status)
            self.s.add(key,msg,incoming=False)
            if self.s.drafts.get(key) == text:
                self.s.drafts[key] = ""
            if key[0] == "dm":
                self.s.wait_ack(msg,code,timeout)
            self.notice = tr(status)
        except Exception as exc:
            self.notice = tr('Envio nao confirmado: ')+clean(exc)
            # nao repetir automaticamente; texto fica guardado no rascunho
        self.offset = 0

    def form_labels(self):
        return {
            "hashtag":(tr('CANAL HASHTAG'),[tr('Nome / #hashtag:')]),
            "private_new":(tr('CRIAR CANAL PRIVADO'),[tr('Nome do canal:')]),
            "private_join":(tr('JUNTAR CANAL PRIVADO'),[tr('Nome do canal:'),tr('Chave (32 hex):')]),
            "channel_link":(tr('LINK DE CANAL'),[tr('Link do convite:')]),
            "contact_manual":(tr('ADICIONAR CONTACTO'),[tr('Nome do contacto:'),tr('Chave publica (64 hex):')]),
            "contact_link":(tr('LINK DE CONTACTO'),[tr('Link do contacto:')]),
        }[self.form_kind]

    def idle(self):
        return not any(t and not t.done() for t in (self.working,self.send_task))

    def start_form(self,kind):
        if not self.s.connected or not self.idle():
            self.notice=tr('Liga o radio / aguarda F5.')
            return
        self.nav("form")
        self.form_kind=kind
        self.form_step=0

    def form_enter(self):
        steps=self.form_labels()[1]
        if not self.form_text.strip():
            self.notice=tr('Preenche o campo.')
            return
        values=self.form_values+[self.form_text]
        if self.form_step+1<len(steps):
            self.form_values=values
            self.form_text=""
            self.form_step+=1
            self.notice=""
            return
        try:
            if self.form_kind=="hashtag":
                result=hashtag(values[0])
            elif self.form_kind=="private_new":
                result=named_channel(values[0])
            elif self.form_kind=="private_join":
                result=named_channel(values[0],hex_key(values[1],16))
            elif self.form_kind=="channel_link":
                result=channel_uri(values[0])
            elif self.form_kind=="contact_manual":
                record=contact_record(values[0],values[1])
                result=(record["adv_name"],record["public_key"])
            else:
                result=contact_uri(values[0])
            self.form_values=list(result)
            self.form_text=""
            self.page="confirm_add"
            self.notice=""
        except ValueError as exc:
            self.notice=clean(exc)

    async def save_form(self,kind,values):
        try:
            if kind.startswith(("private","channel","hashtag")):
                index,wrote=await self.radio.add_channel(*values)
                if kind=="private_new" and wrote:
                    self.nav("share")
                    self.share=tuple(values)
                    self.notice=tr('Canal criado. ESC abre canais.')
                else:
                    self.open(("ch",index))
                    self.notice=tr('Canal adicionado.') if wrote else tr('Canal ja configurado.')
            else:
                prefix,wrote=await self.radio.add_chat_contact(*values)
                self.open(("dm",prefix))
                self.notice=tr('Contacto adicionado.') if wrote else tr('Contacto ja existente.')
        except Exception as exc:
            self.nav("channel_menu" if kind.startswith(("private","channel","hashtag")) else "contact_menu")
            self.notice=tr('Falha: ')+clean(exc)

    async def show_secret(self,index):
        try:
            result=await self.radio.channel_secret(index)
            self.nav("share")
            self.share=result
        except Exception as exc:
            self.nav("channels")
            self.notice=tr('Falha: ')+clean(exc)

    async def make_backup(self, include_private):
        try:
            official,meta=await self.radio.backup_snapshot(include_private)
            directory=Path(self.args.backup_dir)
            if self.args.demo:
                directory=directory/"demo"
            main,extra=await asyncio.to_thread(save_backup,directory,official,meta)
            self.backup_result=main
            self.backup_summary=[tr('Backup criado:'),str(main),
                                 tr('Canais: {0} / Contactos: {1}', len(official['channels']), len(official['contacts'])),
                                 tr('Identidade privada: ')+(tr('SIM') if "private_key" in official else tr('NAO')),
                                 tr('Metadados: ')+(tr('guardados') if extra else tr('falha; JSON principal guardado')),
                                 tr('IMPORTANTE: JSON sem encriptacao.')]
            if meta["optional"]["unavailable"]:
                self.backup_summary.append(tr('Omitido: ')+", ".join(meta["optional"]["unavailable"]))
            self.nav("backup_result")
        except Exception as exc:
            self.nav("backup_menu")
            self.notice=tr('Falha: ')+clean(exc)
            # Avoid dumping any private key from payload or debug logs.

    def verify_file(self):
        try:
            result=inspect_backup(self.form_text.strip().strip('"'))
            self.backup_summary=[tr('Estrutura MeshCore reconhecida.'),
                                 tr('No: ')+result["name"],
                                 tr('Canais: {0} / Contactos: {1}', result['channels'], result['contacts']),
                                 tr('Radio: ')+(tr('SIM') if result["radio"] else tr('NAO')),
                                 tr('Identidade privada: ')+(tr('SIM') if result["identity"] else tr('NAO')),
                                 tr('Verificacao local; nao restaurado.')]
            self.nav("backup_result")
        except Exception:
            self.notice=tr('JSON invalido ou inacessivel.')

    @staticmethod
    def restore_options():
        return (("radio",tr('Radio RF'),"radio_settings"),("name",tr('Nome do no'),"name"),
                ("position",tr('Localizacao'),"position_settings"),("channels",tr('Canais'),"channels"),
                ("contacts",tr('Contactos'),"contacts"))

    def open_restore(self):
        try:
            self.restore_doc=read_document(self.form_text.strip().strip('"'))
            self.restore_selected=set()
            self.nav("restore_select")
        except Exception:
            self.notice=tr('JSON invalido ou inacessivel.')

    async def apply_job(self,doc,selected):
        try:
            directory=Path(self.args.backup_dir)
            if self.args.demo:
                directory=directory/"demo"
            result=await self.radio.apply_restore(doc,selected,directory)
            self.backup_summary=[tr('Alteracoes confirmadas: {0}', result['changed']),
                                 tr('Entradas ja existentes: {0}', result['skipped']),
                                 tr('Identidade mantida.')]
            if result["backup"]:
                self.backup_result=result["backup"]
                self.backup_summary+=[tr('Backup de seguranca:'),str(result["backup"])]
            else:
                self.backup_summary.append(tr('Sem alteracoes; nao foi necessario backup.'))
        except Exception as exc:
            self.backup_summary=[tr('Restauro/configuracao interrompido.'),clean(exc)]
            path=getattr(self.radio,"last_safety_backup",None)
            if path:
                self.backup_summary+=[tr('Backup de seguranca:'),str(path),tr('F5 actualiza. Pode haver alteracoes parciais.')]
        finally:
            self.restore_doc=None
            self.restore_selected.clear()
            self.nav("backup_result")

    def start_apply(self,doc,selected):
        if not self.idle() or not self.s.connected:
            self.notice=tr('Liga o radio / aguarda F5.')
            return
        self.page="backup_busy"
        self.working=asyncio.create_task(self.apply_job(doc,set(selected)))

    def save_preferences(self):
        try:
            path=prefs_file(self.args.demo)
            value={"theme":THEMES[self.theme],"columns":self.args.columns,
                   "port":self.args.port,"baud":self.args.baud,"ascii":self.args.ascii,"language":get_language()}
            write_preferences(path,value)
            self.notice=tr('Preferencias guardadas.')
        except Exception:
            self.notice=tr('Falha ao guardar preferencias.')

    def choose_language(self, code):
        chosen=set_language(code)
        self.args.lang=chosen
        destination=self.language_return
        self.nav(destination)
        if chosen!=code:
            self.notice=tr("Ficheiro de idiomas indisponivel.")
            return
        try:
            path=prefs_file(self.args.demo)
            try:
                value=json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(value,dict):
                    raise ValueError("Invalid preferences")
            except FileNotFoundError:
                value={}
            value["language"]=chosen
            write_preferences(path,value)
            self.notice=tr("Idioma guardado.")
        except (OSError,ValueError,TypeError):
            self.notice=tr("Idioma alterado; falha ao guardar.")

    async def do_advert(self):
        try:
            await self.radio.advertise()
            self.nav("backup_menu")
            self.notice=tr('Anuncio aceite.') if not self.args.demo else tr('Anuncio simulado.')
        except Exception as exc:
            self.nav("backup_menu")
            self.notice=tr('Falha: ')+clean(exc)

    def input(self,k):
        c = self.c
        if self.confirm_quit:
            if isinstance(k,str) and k.lower() in ("s","y"):
                self.running=False
            elif k in ("n","N","\x1b"):
                self.confirm_quit=False
            return
        if self.page in ("busy_add","backup_busy"):
            return
        if k == c.KEY_F10 or (self.page=="home" and k=="0"):
            self.share=None
            self.confirm_quit=True
            return
        if k == c.KEY_F5 or (self.page=="home" and k=="5"):
            self.start_refresh()
            return
        if k == c.KEY_F6 or (self.page=="home" and k=="6"):
            self.theme=(self.theme+1)%len(THEMES)
            self.setup_theme()
            return
        for page, fkey, num in (("channels",c.KEY_F1,"1"),("contacts",c.KEY_F2,"2"),
                               ("status",c.KEY_F3,"3"),("help",c.KEY_F4,"4")):
            if k==fkey or (self.page=="home" and k==num):
                self.nav(page)
                return
        if k=="\x1b":
            if self.page=="language":
                self.nav(self.language_return)
                return
            if self.page in ("backup_confirm","backup_result","backup_inspect","advert_confirm","restore_file","restore_select","restore_confirm","rf_edit","rf_confirm"):
                self.restore_doc=None
                self.nav("backup_menu")
                return
            if self.page=="share":
                self.nav("channels")
                return
            if self.page in ("form","confirm_add"):
                self.nav("channel_menu" if self.form_kind.startswith(("private","channel","hashtag")) else "contact_menu")
                return
            self.nav(("channels" if self.key[0]=="ch" else "contacts")
                     if self.page=="chat" and self.key else "home")
            return
        enter = k in ("\n","\r",c.KEY_ENTER)
        if self.page=="home" and isinstance(k,str) and k.lower()=="l":
            self.language_return="home"
            self.nav("language")
        elif self.page=="language":
            if k in ("1","2"):
                self.choose_language(LANGUAGES[int(k)-1])
        elif self.page=="home" and k in ("7","8","9"):
            self.nav({"7":"channel_menu","8":"contact_menu","9":"backup_menu"}[k])
        elif self.page=="backup_menu":
            if k in ("1","2"):
                if not self.idle() or not self.s.connected:
                    self.notice=tr('Liga o radio / aguarda F5.')
                else:
                    self.backup_private=k=="2"
                    self.nav("backup_confirm")
            elif k=="3":
                self.nav("backup_inspect")
                if self.backup_result:
                    self.form_text=str(self.backup_result)
            elif k=="4":
                self.save_preferences()
            elif k=="5":
                if self.idle() and self.s.connected:
                    self.nav("advert_confirm")
                else:
                    self.notice=tr('Liga o radio / aguarda F5.')
            elif k=="6":
                if self.idle() and self.s.connected:
                    self.nav("restore_file")
                    if self.backup_result:
                        self.form_text=str(self.backup_result)
                else:
                    self.notice=tr('Liga o radio / aguarda F5.')
            elif k=="7":
                if self.idle() and self.s.connected:
                    try:
                        r=current_rf(self.s.info)
                        self.rf_fields=[f"{r['frequency']/1000:g}",f"{r['bandwidth']/1000:g}",
                                        str(r["spreading_factor"]),str(r["coding_rate"]),str(r["tx_power"])]
                        self.rf_index=0
                        self.nav("rf_edit")
                    except Exception:
                        self.notice=tr('Configuracao RF indisponivel.')
                else:
                    self.notice=tr('Liga o radio / aguarda F5.')
            elif k=="8":
                self.language_return="backup_menu"
                self.nav("language")
        elif self.page=="restore_select":
            if isinstance(k,str) and k in "12345" and len(k)==1:
                section,_,field=self.restore_options()[int(k)-1]
                if field in self.restore_doc:
                    if section in self.restore_selected:
                        self.restore_selected.remove(section)
                    else:
                        self.restore_selected.add(section)
            elif enter:
                if self.restore_selected:
                    self.nav("restore_confirm")
                else:
                    self.notice=tr('Selecciona pelo menos uma secao.')
        elif self.page=="restore_confirm":
            if k in ("s","S","y","Y"):
                self.start_apply(self.restore_doc,self.restore_selected)
            elif k in ("n","N"):
                self.restore_doc=None
                self.nav("backup_menu")
        elif self.page=="rf_edit":
            if k==c.KEY_UP:
                self.rf_index=max(0,self.rf_index-1)
            elif k==c.KEY_DOWN:
                self.rf_index=min(4,self.rf_index+1)
            elif enter:
                if self.rf_index<4:
                    self.rf_index+=1
                else:
                    try:
                        self.rf_pending=validate_rf(parse_rf_fields(self.rf_fields),self.s.info)
                        self.nav("rf_confirm")
                    except ValueError as exc:
                        self.notice=clean(exc)
            elif k in (c.KEY_BACKSPACE,"\b","\x7f"):
                self.rf_fields[self.rf_index]=self.rf_fields[self.rf_index][:-1]
            elif k=="\x15":
                self.rf_fields[self.rf_index]=""
            elif isinstance(k,str) and k in "0123456789.," and len(k)==1 and len(self.rf_fields[self.rf_index])<12:
                self.rf_fields[self.rf_index]+=k
        elif self.page=="rf_confirm":
            if k in ("s","S","y","Y"):
                self.start_apply({"public_key":self.s.identity,"radio_settings":self.rf_pending},{"radio"})
            elif k in ("n","N"):
                self.nav("backup_menu")
        elif self.page=="backup_confirm":
            if k in ("s","S","y","Y") and self.idle() and self.s.connected:
                self.page="backup_busy"
                self.working=asyncio.create_task(self.make_backup(self.backup_private))
            elif k in ("n","N"):
                self.nav("backup_menu")
        elif self.page=="advert_confirm":
            if k in ("s","S","y","Y") and self.idle() and self.s.connected:
                self.page="backup_busy"
                self.working=asyncio.create_task(self.do_advert())
            elif k in ("n","N"):
                self.nav("backup_menu")
        elif self.page in ("backup_inspect","restore_file"):
            if enter:
                self.open_restore() if self.page=="restore_file" else self.verify_file()
            elif k in (c.KEY_BACKSPACE,"\b","\x7f"):
                self.form_text=self.form_text[:-1]
            elif k=="\x15":
                self.form_text=""
            elif isinstance(k,str) and k.isprintable() and len(self.form_text)<1024:
                self.form_text+=k
        elif self.page=="backup_result":
            if k in (c.KEY_DOWN,c.KEY_NPAGE):
                self.offset=min(100,self.offset+1)
            elif k in (c.KEY_UP,c.KEY_PPAGE):
                self.offset=max(0,self.offset-1)
        elif self.page=="channel_menu":
            kind={"1":"hashtag","2":"private_new","3":"private_join","4":"channel_link"}.get(k)
            if kind:
                self.start_form(kind)
        elif self.page=="contact_menu":
            if k=="1":
                self.nav("contacts")
            elif k in ("2","3"):
                self.start_form("contact_manual" if k=="2" else "contact_link")
        elif self.page=="form":
            if enter:
                self.form_enter()
            elif k in (c.KEY_BACKSPACE,"\b","\x7f"):
                self.form_text=self.form_text[:-1]
            elif k=="\x15":
                self.form_text=""
            elif isinstance(k,str) and k.isprintable() and len(self.form_text)<512:
                self.form_text+=k
        elif self.page=="confirm_add":
            if isinstance(k,str) and k.lower() in ("s","y"):
                if self.idle() and self.s.connected:
                    values=tuple(self.form_values)
                    self.form_values=[]
                    self.page="busy_add"
                    self.working=asyncio.create_task(self.save_form(self.form_kind,values))
                else:
                    self.notice=tr('Radio indisponivel; aguarda.')
            elif isinstance(k,str) and k.lower()=="n":
                self.nav("channel_menu" if self.form_kind.startswith(("private","channel","hashtag")) else "contact_menu")
        elif self.page in ("channels","contacts"):
            rows=self.s.rows(self.page)
            if isinstance(k,str) and k.lower()=="n":
                self.nav("channel_menu" if self.page=="channels" else "contact_menu")
                return
            if isinstance(k,str) and k.lower()=="k" and self.page=="channels" and rows:
                if self.idle() and self.s.connected:
                    index=rows[min(self.sel,len(rows)-1)][0][1]
                    self.page="busy_add"
                    self.working=asyncio.create_task(self.show_secret(index))
                return
            if k in (c.KEY_UP,c.KEY_DOWN,c.KEY_PPAGE,c.KEY_NPAGE):
                delta={c.KEY_UP:-1,c.KEY_DOWN:1,c.KEY_PPAGE:-10,c.KEY_NPAGE:10}[k]
                self.sel=max(0,min(max(0,len(rows)-1),self.sel+delta))
            elif enter and rows:
                self.open(rows[min(self.sel,len(rows)-1)][0])
        elif self.page in ("help","status"):
            if k in (c.KEY_DOWN,c.KEY_NPAGE):
                self.offset=min(30,self.offset+1)
            elif k in (c.KEY_UP,c.KEY_PPAGE):
                self.offset=max(0,self.offset-1)
        elif self.page=="chat":
            if k in (c.KEY_UP,c.KEY_PPAGE):
                self.offset+=1 if k==c.KEY_UP else max(1,self.height-13)
                return
            if k in (c.KEY_DOWN,c.KEY_NPAGE):
                self.offset=max(0,self.offset-(1 if k==c.KEY_DOWN else max(1,self.height-13)))
                return
            if self.send_task and not self.send_task.done():
                return
            draft=self.s.drafts.get(self.key,"")
            if enter:
                if not self.s.can_send(self.key):
                    self.notice=tr('Destino indisponivel - somente leitura.')
                elif not valid_text(draft):
                    self.notice=tr('Escreve uma mensagem (max. 140 bytes).')
                else:
                    self.notice=tr('A enviar...')
                    self.send_task=asyncio.create_task(self.send(self.key,draft))
            elif k in (c.KEY_BACKSPACE,"\b","\x7f"):
                self.s.drafts[self.key]=draft[:-1]
            elif k=="\x15":  # Ctrl-U
                self.s.drafts[self.key]=""
            elif isinstance(k,str) and k.isprintable() and self.s.can_send(self.key):
                if len((draft+k).encode("utf-8"))<=LIMIT:
                    self.s.drafts[self.key]=draft+k

    async def run(self):
        self.w.keypad(True)
        self.w.nodelay(True)
        try:
            self.c.curs_set(0)
        except self.c.error:
            pass
        self.working=asyncio.create_task(self.connect())
        try:
            while self.running:
                self.s.tick()
                self.render()
                for _ in range(32):
                    try:
                        k=self.w.get_wch()
                    except self.c.error:
                        break
                    self.input(k)
                await asyncio.sleep(.06)
        finally:
            for task in (self.working,self.send_task,self.poll_task):
                if task:
                    task.cancel()
            await asyncio.gather(*(t for t in (self.working,self.send_task,self.poll_task) if t),
                                 return_exceptions=True)
            await self.radio.close()


def ports():
    from serial.tools.list_ports import comports
    return sorted(comports(),key=lambda p:p.device)


def prefs_file(demo=False):
    return Path.cwd()/("meshterm.demo.settings.json" if demo else "meshterm.settings.json")


def write_preferences(path,value):
    # Atomic replacement; no channel secrets or identity keys are stored here.
    with tempfile.TemporaryDirectory(dir=path.parent,prefix=".meshterm-prefs-") as d:
        tmp=Path(d)/"settings.json"
        write_json_exclusive(tmp,value)
        tmp.replace(path)


def language_preference(demo=False):
    try:
        lang=json.loads(prefs_file(demo).read_text(encoding="utf-8")).get("language")
        return lang if lang in LANGUAGES else DEFAULT
    except (OSError,ValueError,TypeError,AttributeError):
        return DEFAULT


def apply_prefs(args):
    try:
        stored=json.loads(prefs_file(args.demo).read_text(encoding="utf-8"))
        if args.theme is None and stored.get("theme") in THEMES:
            args.theme=stored["theme"]
        if args.columns is None and stored.get("columns") in (40,80):
            args.columns=stored["columns"]
        if not args.demo and not args.ports and args.port is None and isinstance(stored.get("port"),str):
            args.port=stored["port"]
        if args.baud is None and isinstance(stored.get("baud"),int) and stored["baud"]>0:
            args.baud=stored["baud"]
        if args.ascii is None:
            args.ascii=stored.get("ascii") is True
    except (OSError,ValueError,TypeError,AttributeError):
        pass
    args.theme=args.theme or "amber"
    args.columns=args.columns or 80
    args.baud=115200 if args.baud is None else args.baud
    args.ascii=bool(args.ascii)


def main():
    # Resolve language before constructing argparse help and CLI messages.
    initial=argparse.ArgumentParser(add_help=False,allow_abbrev=False)
    initial.add_argument("--lang",choices=LANGUAGES)
    initial.add_argument("--demo",action="store_true")
    startup,_=initial.parse_known_args()
    requested=startup.lang or language_preference(startup.demo)
    if set_language(requested)!=requested:
        print(tr("Ficheiro de idiomas indisponivel."),file=sys.stderr)
    parser=argparse.ArgumentParser(allow_abbrev=False,description=tr('MeshTerm BBS para MeshCore USB serie'))
    parser.add_argument("--lang",choices=LANGUAGES,help=tr("idioma da interface (pt-PT ou en)"))
    parser.add_argument("--port",help=tr('COM3 ou /dev/ttyUSB0'))
    parser.add_argument("--baud",type=int)
    parser.add_argument("--demo",action="store_true",help=tr('simulacao completamente local'))
    parser.add_argument("--ports",action="store_true",help=tr('lista portas serie'))
    parser.add_argument("--theme",choices=THEMES)
    parser.add_argument("--columns",choices=(40,80),type=int)
    parser.add_argument("--ascii",action="store_true",default=None,help=tr('substituir caracteres nao ASCII'))
    parser.add_argument("--unicode",dest="ascii",action="store_false",default=None,help=tr('conservar unicode'))
    parser.add_argument("--backup-dir",default="backups",help=tr('pasta local dos backups'))
    parser.add_argument("--inspect-backup",help=tr('verifica JSON sem abrir o radio'))
    parser.add_argument("--history-file",help=tr('ficheiro SQLite do historico local'))
    parser.add_argument("--no-history",action="store_true",help=tr('nao carregar nem guardar mensagens'))

    args=parser.parse_args()
    args.lang=get_language()
    if args.inspect_backup:
        try:
            result=inspect_backup(args.inspect_backup)
            print(tr('Backup MeshCore: estrutura reconhecida'))
            print(tr('No:'),clean(result["name"]))
            print(tr('Canais:'),result["channels"],tr('Contactos:'),result["contacts"])
            print(tr('Radio:'),result["radio"],tr('| Identidade privada:'),result["identity"])
        except Exception:
            parser.exit(1,tr('Backup invalido ou inacessivel. Nenhum dado escrito.\n'))
        return
    apply_prefs(args)
    if args.baud<=0:
        parser.error(tr('baud invalido'))
    if args.demo and (args.port or args.ports):
        parser.error(tr('--demo nao abre USB; nao combinar com --port ou --ports'))
    if not args.demo:
        try:
            import meshcore
            available=ports()
        except ImportError:
            parser.exit(1,tr('Instala primeiro: python -m pip install -r requirements.txt\n'))
        if args.ports:
            for p in available:
                print(f"{p.device}: {p.description}")
            if not available:
                print(tr('Sem portas serie detectadas.'))
            return
        if not args.port:
            if not available:
                parser.exit(1,tr('Nenhuma porta detectada. Liga o radio, indica --port ou usa --demo.\n'))
            for i,p in enumerate(available,1):
                print(f"{i}: {p.device} - {p.description}")
            try:
                choice=int(input(tr('Numero da porta: ')))
                if not 1<=choice<=len(available):
                    raise ValueError
                args.port=available[choice-1].device
            except (ValueError,EOFError,KeyboardInterrupt):
                parser.exit(1,tr('Seleccao cancelada ou invalida.\n'))
    try:
        import curses
    except ImportError:
        parser.exit(1,tr('No Windows instala windows-curses: python -m pip install windows-curses\n')
                    if sys.platform=='win32' else tr('Python sem curses. Instala uma versao com suporte curses.\n'))
    # evitar despejar mensagens da biblioteca no ecrã curses
    logging.disable(logging.CRITICAL)
    store=None
    history_error=False
    if not args.no_history and (not args.demo or args.history_file):
        try:
            path=Path(args.history_file or "meshterm_history.sqlite3")
            if args.demo:
                path=path.with_name("demo_"+path.name)
            store=HistoryStore(path)
        except Exception:
            history_error=True
    state=State(store)
    state.history_error=history_error
    radio=Demo(state) if args.demo else Radio(state,args.port,args.baud)
    try:
        # locks modernos sao ligados ao loop aquando da primeira utilizacao
        curses.wrapper(lambda win: asyncio.run(BBS(win,curses,state,radio,args).run()))
    except KeyboardInterrupt:
        pass
    except curses.error as exc:
        parser.exit(1,tr('Executa num terminal interactivo (minimo 40x20): {0}\n', exc))
    finally:
        if store:
            store.close()


if __name__ == "__main__":
    main()
