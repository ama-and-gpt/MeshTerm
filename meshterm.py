#!/usr/bin/env python3
"""MeshTerm V0.4 — terminal BBS para MeshCore Companion USB."""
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
from history_store import HistoryStore, channel_token
from restore_tools import read_document, plan_restore, current_rf, parse_rf_fields, validate_rf, change_count
from pathlib import Path
from backup_tools import build_backup, save_backup, inspect_backup, write_json_exclusive
from channel_tools import (hashtag, named_channel, channel_uri, contact_uri,
                           contact_record, choose_slot, hex_key, PUBLIC_KEY)

VERSION = "0.4"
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
        self.status = "A iniciar..."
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
        return clean(self.channels.get(ident, f"Canal {ident}")) if kind == "ch" else self.contact_name(ident)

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
            return [(("ch", i), f"{i:02}  {clean(n)}") for i, n in sorted(self.channels.items())]
        result = []
        prefixes = set()
        for key, contact in sorted(self.contacts.items(),
                                   key=lambda x: (clean(x[1].get("adv_name")).casefold(), x[0])):
            prefix = key[:12]
            if prefix in prefixes:
                continue
            prefixes.add(prefix)
            name = self.contact_name(prefix)
            typ = TYPES.get(contact.get("type"), "?")
            if len(self.matches(prefix)) != 1:
                typ = "Ambiguo"
            result.append((("dm", prefix), f"{name} [{typ}] {prefix[:6]}"))
        for kind, prefix in self.history:
            if kind == "dm" and prefix not in prefixes:
                result.append((("dm", prefix), f"{prefix} [desconhecido]"))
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
                reason = reason.get("reason", "resposta inesperada")
            raise RuntimeError(reason or "sem resposta do radio")
        return result.payload or {}

    async def connect(self):
        from meshcore import MeshCore, EventType
        self.E = EventType
        await self.close()
        self.s.status = f"A ligar a {self.port}..."
        self.mc = await MeshCore.create_serial(self.port, self.baud, default_timeout=3)
        if self.mc is None:
            raise RuntimeError("Sem resposta. Confirma firmware Companion USB.")
        self.mc.auto_update_contacts = False

        async def on_ack(e):
            self.s.ack(ack_code(e.payload.get("code")))

        async def on_disc(e):
            self.s.connected = False
            self.s.status = "USB desligado. F5 para tentar novamente."

        async def on_contact(e):
            # NEW_CONTACT pode ser apenas candidato, nao contacto guardado.
            # A lista autoritativa e obtida por get_contacts.
            self.s.status = "Novo anuncio detectado. F5 actualiza contactos."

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
            raise RuntimeError("Radio desligado")
        self.s.status = "A ler radio / contactos / canais..."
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
            self.s.status = "Ligado." + (" Falha ao ler: " + ", ".join(warnings) if warnings else "")

    async def poll(self):
        while self.s.connected:
            try:
                async with self.lock:
                    if not self.s.connected:
                        break
                    ev = await self.mc.commands.get_msg(timeout=3)
                if ev is None or ev.type == self.E.ERROR:
                    self.s.status = "Nao foi possivel consultar a fila; nova tentativa."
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
                self.s.status = "Erro de leitura USB. F5 para actualizar."
                await asyncio.sleep(2)

    async def _read_slot(self, index):
        payload = self.check(await self.mc.commands.get_channel(index), self.E.CHANNEL_INFO)
        name, secret = payload.get("channel_name"), payload.get("channel_secret")
        if payload.get("channel_idx") != index or not isinstance(name, str) or not isinstance(secret, bytes) or len(secret) != 16:
            raise RuntimeError("Resposta de canal invalida; nada alterado.")
        return name, secret

    async def add_channel(self, name, secret):
        if not self.s.connected:
            raise RuntimeError("Radio desligado.")
        async with self.lock:
            if not self.s.connected:
                raise RuntimeError("Radio desligado.")
            n = self.s.device.get("max_channels")
            if not isinstance(n,int) or not 1 <= n <= 256:
                raise RuntimeError("Limite de canais desconhecido; F5.")
            # Ler todos os slots frescos antes de escrever. Falhar em caso de
            # resposta ausente ou ambigua, sem assumir que um slot esta livre.
            slots = {}
            for i in range(n):
                slots[i] = await self._read_slot(i)
            index, write = choose_slot(slots,name,secret)
            if write:
                # Ultima verificacao, sem outros comandos deste cliente no meio.
                if await self._read_slot(index) != ("",bytes(16)):
                    raise RuntimeError("Posicao deixou de estar livre.")
                self.check(await self.mc.commands.set_channel(index,name,secret), self.E.OK)
                if await self._read_slot(index) != (name,secret):
                    raise RuntimeError("Escrita nao confirmada; F5 antes de repetir.")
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
            raise RuntimeError("Radio desligado.")
        async with self.lock:
            name,secret=await self._read_slot(index)
            if not name or not any(secret):
                raise RuntimeError("Canal indisponivel ou chave nula.")
            return name,secret

    async def add_chat_contact(self,name,key):
        record=contact_record(name,key)
        if not self.s.connected:
            raise RuntimeError("Radio desligado.")
        async with self.lock:
            if not self.s.connected:
                raise RuntimeError("Radio desligado.")
            fresh=self.check(await self.mc.commands.get_contacts(),self.E.CONTACTS)
            self.s.contacts=fresh
            if key == self.s.identity:
                raise ValueError("Nao podes adicionar o proprio no.")
            if any(k != key and k.startswith(key[:12]) for k in fresh):
                raise ValueError("Prefixo de chave ambiguo.")
            if key in fresh:
                if fresh[key].get("type") != 1:
                    raise ValueError("Contacto existente nao e Companion.")
                return key[:12],False
            self.check(await self.mc.commands.add_contact(record),self.E.OK)
            self.s.contacts=self.check(await self.mc.commands.get_contacts(),self.E.CONTACTS)
            if key not in self.s.contacts or self.s.contacts[key].get("type") != 1:
                raise RuntimeError("Contacto nao confirmado; F5.")
            return key[:12],True

    async def backup_snapshot(self, include_private=False):
        async with self.lock:
            return build_backup(*(await self._capture_locked(include_private)))

    async def _capture_locked(self,include_private=False):
        if not self.s.connected:
            raise RuntimeError("Radio desligado.")
        cmd=self.mc.commands
        info=self.check(await cmd.send_appstart(),self.E.SELF_INFO)
        if info.get("public_key")!=self.s.identity:
            raise RuntimeError("Identidade do radio mudou. Reconecta.")
        device=self.check(await cmd.send_device_query(),self.E.DEVICE_INFO)
        contacts=self.check(await cmd.get_contacts(),self.E.CONTACTS)
        n=device.get("max_channels")
        if not isinstance(n,int) or not 1<=n<=256:
            raise RuntimeError("Limite de canais desconhecido.")
        slots={}
        for i in range(n):
            if not self.s.connected:
                raise RuntimeError("Radio desligado durante leitura.")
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
                raise RuntimeError("Exportacao de identidade bloqueada pelo firmware.")
            secret=ev.payload.get("private_key")
            if not isinstance(secret,bytes) or len(secret)!=64:
                raise RuntimeError("Resposta de identidade incompleta.")
        if not self.s.connected:
            raise RuntimeError("Radio desligado durante leitura.")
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
                raise RuntimeError("Metadados de seguranca nao guardados.")
            cmd=self.mc.commands
            try:
                for i,n,k in plan["channels"]:
                    if not self.s.connected or await self._read_slot(i)!=("",bytes(16)):
                        raise RuntimeError("Posicao deixou de estar livre.")
                    self.check(await cmd.set_channel(i,n,k),self.E.OK)
                    if await self._read_slot(i)!=(n,k):
                        raise RuntimeError("Canal nao confirmado.")
                    self.s.configure_channel(i,n,k)
                    self.s.channels[i]=n
                    self.s.known_channels.add(i)
                for record in plan["contacts"]:
                    fresh=self.check(await cmd.get_contacts(),self.E.CONTACTS)
                    pub=record["public_key"]
                    if any(k.startswith(pub[:12]) for k in fresh) or len(fresh)>=device["max_contacts"]:
                        raise RuntimeError("Lista de contactos mudou; F5.")
                    self.check(await cmd.add_contact(record),self.E.OK)
                    self.s.contacts=self.check(await cmd.get_contacts(),self.E.CONTACTS)
                    if pub not in self.s.contacts or self.s.contacts[pub].get("type")!=record["type"]:
                        raise RuntimeError("Contacto nao confirmado.")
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
                    raise RuntimeError("Configuracao nao confirmada na releitura.")
            except Exception as exc:
                raise RuntimeError("Alteracao possivelmente parcial. F5. "+str(exc)) from exc
            return {"backup":main,"changed":change_count(plan),"skipped":plan["skipped"]}

    async def advertise(self):
        if not self.s.connected:
            raise RuntimeError("Radio desligado.")
        async with self.lock:
            if not self.s.connected:
                raise RuntimeError("Radio desligado.")
            self.check(await self.mc.commands.send_advert(flood=False),self.E.OK)

    async def send(self, key, text):
        if not valid_text(text) or not self.s.can_send(key):
            raise RuntimeError("Destino ou texto invalido")
        kind, ident = key
        async with self.lock:
            if not self.s.can_send(key):
                raise RuntimeError("Destino indisponivel")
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
        self.s.receive("ch", {"channel_idx": 0, "text": "ESTACAO-BASE: Boas, rede operacional!",
                              "SNR": 8.5, "path_len": 1})
        self.s.receive("dm", {"pubkey_prefix": "b2c3d4e5f6a1", "text": "Ola! Teste de terminal.",
                              "SNR": 10.0, "path_len": 0})
        await self.refresh()

    async def refresh(self):
        self.s.status = "DEMO LOCAL - nenhum pacote RF."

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
            raise RuntimeError("Canal indisponivel.")
        return name,secret

    async def add_chat_contact(self,name,key):
        record=contact_record(name,key)
        if key == self.s.identity:
            raise ValueError("Nao podes adicionar o proprio no.")
        if any(k != key and k.startswith(key[:12]) for k in self.s.contacts):
            raise ValueError("Prefixo de chave ambiguo.")
        if key in self.s.contacts:
            if self.s.contacts[key].get("type") != 1:
                raise ValueError("Contacto existente nao e Companion.")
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
            raise RuntimeError("Metadados de seguranca nao guardados.")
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
            raise RuntimeError("Destino ou texto invalido")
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
        self.restore_doc = None
        self.restore_selected = set()
        self.rf_fields = []
        self.rf_index = 0
        self.rf_pending = None
        self.setup_theme()

    def setup_theme(self):
        c = self.c
        try:
            if not c.has_colors():
                return
            c.start_color()
            bg = c.COLOR_BLACK
            color = (c.COLOR_YELLOW, c.COLOR_GREEN, c.COLOR_WHITE)[self.theme]
            if self.theme == 0 and c.COLORS >= 256:
                color = 214
            c.init_pair(1, color, bg)
            self.w.bkgd(" ", c.color_pair(1))
        except c.error:
            pass

    def line(self, y, text="", attr=0, x=0):
        if not 0 <= y < self.height or x >= self.width:
            return
        s = clean(text)
        if self.args.ascii:
            s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).encode("ascii", "replace").decode()
        # deixar a ultima celula livre evita erro em terminais curses pequenos.
        s = cut(s, max(0, self.width - x - 1))
        try:
            self.w.addstr(y, self.x0 + x, s, attr)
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
            self.line(0, "MeshTerm: mínimo 40x20.")
            self.line(1, "Aumenta o terminal. F10 sai.")
            self.w.refresh()
            return
        rule = "-" * (self.width - 1)
        title = "M E S H T E R M   /   B B S"
        self.center(0, title, c.A_BOLD)
        self.center(1, f"V{VERSION}    MESHCORE USB    {'DEMO' if self.args.demo else 'SERIE'}")
        self.line(2, rule)
        conn = "ONLINE" if self.s.connected else "OFFLINE"
        bat = f"  {self.s.battery/1000:.2f}V" if isinstance(self.s.battery, (int,float)) else ""
        who = clean(self.s.info.get("name", "---"))
        self.line(3, f"{conn}  {who}{bat}", c.A_BOLD)
        self.line(4, rule)
        if self.page == "home":
            self.center(5 if h==20 else 6, "MENU PRINCIPAL", c.A_REVERSE)
            unread_ch = sum(n for k,n in self.s.unread.items() if k[0] == "ch")
            unread_dm = sum(n for k,n in self.s.unread.items() if k[0] == "dm")
            for y, t in enumerate((
                f"1 - Canais / Publico ({unread_ch} por ler)",
                f"2 - Contactos / Privadas ({unread_dm})",
                "3 - Estado do terminal",
                "4 - Ajuda / comandos",
                "5 - Actualizar / ligar",
                f"6 - Fosforo: {THEMES[self.theme].upper()}",
                "7 - Criar / juntar canal",
                "8 - Nova conversa / contacto",
                "9 - Backup / ferramentas",
                "0 - Terminar sessao"), 6 if h==20 else 7):
                self.line(y, t, c.A_BOLD if y == 8 else 0, 2)
            self.line(h-4, "Selecciona uma opcao [0-9].")
        elif self.page in ("channels", "contacts"):
            rows = self.s.rows(self.page)
            self.line(6, "CANAIS" if self.page == "channels" else "CONTACTOS", c.A_REVERSE)
            view = max(1,h-12)
            self.sel = min(self.sel, max(0, len(rows)-1))
            self.offset = max(0, min(self.offset, self.sel))
            if self.sel >= self.offset+view:
                self.offset = self.sel-view+1
            if not rows:
                self.line(8, "Nenhum registo. F5 actualiza.")
            for i,(key,name) in enumerate(rows[self.offset:self.offset+view], self.offset):
                n = self.s.unread[key]
                mark = f"*{n} " if n else "   "
                # asegurar visibilidade das novas mensagens em ecras de 40 colunas
                self.line(8+i-self.offset, (">" if i==self.sel else " ")+mark+name,
                          c.A_REVERSE if i==self.sel else 0)
            self.line(h-4, "N: novo  K: chave  ENTER: abrir" if self.page=="channels"
                      else "N: nova conversa  ENTER: abrir")
        elif self.page == "backup_menu":
            self.line(6,"BACKUP / FERRAMENTAS",c.A_REVERSE)
            for y,line in enumerate(["1 - Backup sem chave de identidade",
                "2 - Backup com identidade privada","3 - Verificar ficheiro de backup",
                "4 - Guardar preferencias locais","5 - Enviar anuncio directo",
                "6 - Restauro selectivo","7 - Configuracao RF",
                "ESC - Voltar"],7):
                self.line(y,line)
            self.line(h-4,"Backups ficam no PC, nao na rede.")
        elif self.page == "backup_confirm":
            self.line(6,"CONFIRMAR BACKUP",c.A_REVERSE)
            self.draw_text(["Nome, radio, contactos, canais.",
                "Inclui SEGREDOS de canais.",
                "INCLUI CHAVE PRIVADA DE IDENTIDADE." if self.backup_private else "Nao inclui chave privada do no.",
                "JSON sem palavra-passe.",
                "Guarda em local seguro.",
                "Criar backup local? S/N"],8,h-4)
        elif self.page == "backup_busy":
            self.line(6,"A PROCESSAR CONFIGURACAO",c.A_REVERSE)
            self.line(8,"Aguarda; nao retires o USB.")
        elif self.page == "backup_result":
            self.line(6,"RESULTADO DO BACKUP / RESTAURO",c.A_REVERSE)
            self.draw_text(self.backup_summary,8,h-4)
        elif self.page == "backup_inspect":
            self.line(6,"VERIFICAR JSON",c.A_REVERSE)
            self.line(8,"Caminho do ficheiro de backup:")
            text=self.form_text
            while cells(text)>self.width-4:
                text=text[1:]
            self.line(10,"> "+text,c.A_BOLD)
            self.line(12,"So verifica; nao altera o radio.")
            self.line(h-4,"ENTER verifica  ESC cancela")
        elif self.page == "restore_file":
            self.line(6,"RESTAURO SELECTIVO",c.A_REVERSE)
            self.line(8,"Caminho do JSON MeshCore:")
            tail=self.form_text
            while cells(tail)>self.width-4:
                tail=tail[1:]
            self.line(10,"> "+tail,c.A_BOLD)
            self.line(12,"CTRL-U limpa o campo.")
            self.line(h-4,"ENTER abre  ESC cancela")
        elif self.page == "restore_select":
            self.line(6,"ESCOLHER O QUE RESTAURAR",c.A_REVERSE)
            self.line(7,"Origem: "+clean(self.restore_doc.get("name","?")))
            for y,(section,label,field) in enumerate(self.restore_options(),8):
                mark="x" if section in self.restore_selected else " "
                self.line(y,f"{y-7} [{mark}] {label}"+(" (ausente)" if field not in self.restore_doc else ""))
            self.line(14,"Identidade mantida; so novos canais.")
            self.line(h-4,"1-5 alterna  ENTER confirma")
        elif self.page == "restore_confirm":
            self.line(6,"CONFIRMAR RESTAURO",c.A_REVERSE)
            self.draw_text([", ".join(label for section,label,_ in self.restore_options() if section in self.restore_selected),
                            "Backup de seguranca antes da escrita.",
                            "Canais/contactos: apenas novos.",
                            "RF/localizacao podem mudar." if self.restore_selected & {"radio","position"} else "Identidade nao sera alterada.",
                            "Aplicar? S/N"],7,h-4)
            self.line(h-4,"S - aplicar   N/ESC - cancelar")
        elif self.page == "rf_edit":
            self.line(6,"CONFIGURACAO RF",c.A_REVERSE)
            for i,label in enumerate(("Freq. MHz","BW kHz","SF","CR","TX dBm")):
                self.line(8+i,(">" if i==self.rf_index else " ")+f"{label:12} {self.rf_fields[i]}",
                          c.A_REVERSE if i==self.rf_index else 0)
            self.line(14,"CTRL-U limpa. Setas mudam campo.")
            self.line(h-4,"ENTER avanca/confirma  ESC cancela")
        elif self.page == "rf_confirm":
            self.line(6,"CONFIRMAR CONFIGURACAO RF",c.A_REVERSE)
            r=self.rf_pending
            self.draw_text([f"{r['frequency']/1000:g} MHz / {r['bandwidth']/1000:g} kHz",
                            f"SF{r['spreading_factor']} CR{r['coding_rate']} TX {r['tx_power']} dBm",
                            "Pode perder ligacao com outros nos.",
                            "Respeita frequencia/potencia locais.",
                            "Backup antes de escrever. S/N"],8,h-4)
            self.line(h-4,"S - aplicar   N/ESC - cancelar")
        elif self.page == "advert_confirm":
            self.line(6,"ANUNCIO DIRECTO",c.A_REVERSE)
            self.draw_text(["Enviar um anuncio do no?",
                            "Transmite a identidade do radio.",
                            "Confirmar? S/N"],8,h-4)
        elif self.page == "channel_menu":
            self.line(6,"CRIAR / JUNTAR CANAL",c.A_REVERSE)
            for y,line in enumerate(["1 - Juntar / criar #hashtag",
                "2 - Criar canal privado","3 - Juntar canal privado",
                "4 - Importar link MeshCore","ESC - Voltar"],8):
                self.line(y,line)
            self.line(h-4,"So usa posicoes livres do radio.")
        elif self.page == "contact_menu":
            self.line(6,"NOVA CONVERSA",c.A_REVERSE)
            for y,line in enumerate(["1 - Escolher contacto existente",
                "2 - Adicionar por chave publica",
                "3 - Importar link de contacto","ESC - Voltar"],8):
                self.line(y,line)
            self.line(h-4,"Abre o chat sem transmitir.")
        elif self.page == "form":
            labels = self.form_labels()
            self.line(6,labels[0],c.A_REVERSE)
            self.line(8,labels[1][self.form_step],c.A_BOLD)
            if self.form_kind in ("private_new","private_join"):
                self.line(10,"Nome e chave partilhados em privado.")
            elif self.form_kind=="hashtag":
                self.line(10,"Exemplo: #quinta (nao e privado)")
            elif self.form_kind in ("channel_link","contact_link"):
                self.line(10,"Cola o link meshcore://... completo.")
            elif self.form_kind=="contact_manual":
                self.line(10,"Chave publica de 64 caracteres hex.")
            masked = self.form_kind=="private_join" and self.form_step==1 or self.form_kind=="channel_link"
            shown = "*"*len(self.form_text) if masked else self.form_text
            tail=shown
            while cells(tail) > self.width-4:
                tail=tail[1:]
            self.line(12,"> "+tail,c.A_BOLD)
            self.line(13,f"{len(self.form_text)} caracteres")
            self.line(h-4,"ENTER continua  ESC cancela")
        elif self.page == "confirm_add":
            self.line(6,"CONFIRMAR ALTERACAO",c.A_REVERSE)
            self.line(8,"Canal" if self.form_kind.startswith(("private","channel","hashtag")) else "Contacto")
            self.draw_text([self.form_values[0],"Adicionar ao radio? S/N",
                            "Nao transmite mensagens."],9,h-4)
        elif self.page == "busy_add":
            self.line(6,"A GUARDAR / LER RADIO",c.A_REVERSE)
            self.line(8,"Aguarda a resposta da Heltec.")
        elif self.page == "share":
            self.line(6,"CHAVE DO CANAL",c.A_REVERSE)
            if self.share:
                name,secret=self.share
                self.line(8,name,c.A_BOLD)
                self.line(10,secret.hex(),c.A_BOLD)
                self.line(12,"Partilha apenas com quem autorizas.")
                self.line(13,"ESC oculta a chave.")
        elif self.page == "chat":
            if self.s.current != self.key:
                self.nav("home")
                return
            self.line(5, ("CANAL: " if self.key[0]=="ch" else "PRIVADA: ")+self.s.name(self.key), c.A_REVERSE)
            lines = []
            for msg in self.s.history[self.key]:
                # mostrar timestamp, origem e estado numa linha compacta
                lines.extend((x, c.A_BOLD) for x in wrap(f"{msg.stamp} {msg.sender}", self.width-1))
                lines.extend((x, 0) for x in wrap(msg.text, self.width-1))
                detail = " / ".join(part for part in (msg.meta, msg.status) if part)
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
            self.line(h-5, (f"Mensagem [{len(draft.encode('utf-8'))}/{LIMIT} B]"
                           if enabled else "Somente leitura / sem destino valido"), c.A_BOLD)
            tail = draft
            while cells(tail) > self.width-4:
                tail = tail[1:]
            self.line(h-4, "> "+tail, c.A_BOLD)
            self.line(h-3, "ENTER envia  PgUp/PgDn  ESC volta")
        elif self.page == "status":
            self.line(6,"ESTADO DO TERMINAL",c.A_REVERSE)
            d,i = self.s.device,self.s.info
            entries = [
                f"Modelo: {d.get('model','---')}",
                f"Firmware: {d.get('ver','---')}",
                f"Porta: {self.args.port or 'DEMO'}",
                f"Baud: {self.args.baud}",
                f"Freq: {i.get('radio_freq','---')} MHz",
                f"BW: {i.get('radio_bw','---')} kHz SF{i.get('radio_sf','?')}",
                f"CR: {i.get('radio_cr','?')}  TX: {i.get('tx_power','?')} dBm",
                f"Contactos: {len(self.s.contacts)}  Canais: {len(self.s.known_channels)}",
                f"Chave: {str(i.get('public_key','---'))[:12]}...",
                "Historico: "+("ERRO" if self.s.history_error else "SQLite" if self.s.store else "RAM"),
                "Estado: "+self.s.status,
            ]
            self.draw_text(entries, 7, h-4)
        elif self.page == "help":
            self.line(6,"AJUDA",c.A_REVERSE)
            self.draw_text(["ESC: menu / voltar", "F1: canais   F2: contactos",
                            "F3: estado   F4: ajuda", "F5: actualiza / liga",
                            "F6: cor      F10: sair", "7/N: criar ou juntar canal.",
                            "8/N: nova conversa / contacto.",
                            "K: mostrar chave na lista de canais.", "9: backup e ferramentas.", "Setas + ENTER: abrir conversa.",
                            "Escreve a mensagem e usa ENTER.", "PgUp/PgDn: ler historico.",
                            "Canal: aceite pelo radio != entrega.", "Privada: ACK confirma recepcao.",
                            "Sem reenvio automatico. Historico local."], 7,h-4)
        if self.page != "chat":
            self.line(h-3, rule)
        self.line(h-2, self.notice or ("Historico: erro de acesso ao disco" if self.s.history_error else self.s.status), c.A_BOLD)
        self.line(h-1, "Sair? S/N" if self.confirm_quit else "ESC MENU | F5 ACT | F6 COR | F10 SAIR")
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
            self.s.status = "Falha: " + clean(exc)
            logging.warning("Falha na ligacao: %s", exc)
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
                self.notice = "Falha: " + clean(exc)
        else:
            await self.connect()

    def start_refresh(self):
        if self.working and not self.working.done():
            self.notice = "Aguarda a operacao em curso."
        elif self.send_task and not self.send_task.done():
            self.notice = "Aguarda o envio."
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
            self.notice = status
        except Exception as exc:
            self.notice = "Envio nao confirmado: "+clean(exc)
            # nao repetir automaticamente; texto fica guardado no rascunho
        self.offset = 0

    def form_labels(self):
        return {
            "hashtag":("CANAL HASHTAG",["Nome / #hashtag:"]),
            "private_new":("CRIAR CANAL PRIVADO",["Nome do canal:"]),
            "private_join":("JUNTAR CANAL PRIVADO",["Nome do canal:","Chave (32 hex):"]),
            "channel_link":("LINK DE CANAL",["Link do convite:"]),
            "contact_manual":("ADICIONAR CONTACTO",["Nome do contacto:","Chave publica (64 hex):"]),
            "contact_link":("LINK DE CONTACTO",["Link do contacto:"]),
        }[self.form_kind]

    def idle(self):
        return not any(t and not t.done() for t in (self.working,self.send_task))

    def start_form(self,kind):
        if not self.s.connected or not self.idle():
            self.notice="Liga o radio / aguarda F5."
            return
        self.nav("form")
        self.form_kind=kind
        self.form_step=0

    def form_enter(self):
        steps=self.form_labels()[1]
        if not self.form_text.strip():
            self.notice="Preenche o campo."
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
                    self.notice="Canal criado. ESC abre canais."
                else:
                    self.open(("ch",index))
                    self.notice="Canal adicionado." if wrote else "Canal ja configurado."
            else:
                prefix,wrote=await self.radio.add_chat_contact(*values)
                self.open(("dm",prefix))
                self.notice="Contacto adicionado." if wrote else "Contacto ja existente."
        except Exception as exc:
            self.nav("channel_menu" if kind.startswith(("private","channel","hashtag")) else "contact_menu")
            self.notice="Falha: "+clean(exc)

    async def show_secret(self,index):
        try:
            result=await self.radio.channel_secret(index)
            self.nav("share")
            self.share=result
        except Exception as exc:
            self.nav("channels")
            self.notice="Falha: "+clean(exc)

    async def make_backup(self, include_private):
        try:
            official,meta=await self.radio.backup_snapshot(include_private)
            directory=Path(self.args.backup_dir)
            if self.args.demo:
                directory=directory/"demo"
            main,extra=await asyncio.to_thread(save_backup,directory,official,meta)
            self.backup_result=main
            self.backup_summary=["Backup criado:",str(main),
                                 f"Canais: {len(official['channels'])} / Contactos: {len(official['contacts'])}",
                                 "Identidade privada: "+("SIM" if "private_key" in official else "NAO"),
                                 "Metadados: "+("guardados" if extra else "falha; JSON principal guardado"),
                                 "IMPORTANTE: JSON sem encriptacao."]
            if meta["optional"]["unavailable"]:
                self.backup_summary.append("Omitido: "+", ".join(meta["optional"]["unavailable"]))
            self.nav("backup_result")
        except Exception as exc:
            self.nav("backup_menu")
            self.notice="Falha: "+clean(exc)
            # Avoid dumping any private key from payload or debug logs.

    def verify_file(self):
        try:
            result=inspect_backup(self.form_text.strip().strip('"'))
            self.backup_summary=["Estrutura MeshCore reconhecida.",
                                 "No: "+result["name"],
                                 f"Canais: {result['channels']} / Contactos: {result['contacts']}",
                                 "Radio: "+("SIM" if result["radio"] else "NAO"),
                                 "Identidade privada: "+("SIM" if result["identity"] else "NAO"),
                                 "Verificacao local; nao restaurado."]
            self.nav("backup_result")
        except Exception:
            self.notice="JSON invalido ou inacessivel."

    @staticmethod
    def restore_options():
        return (("radio","Radio RF","radio_settings"),("name","Nome do no","name"),
                ("position","Localizacao","position_settings"),("channels","Canais","channels"),
                ("contacts","Contactos","contacts"))

    def open_restore(self):
        try:
            self.restore_doc=read_document(self.form_text.strip().strip('"'))
            self.restore_selected=set()
            self.nav("restore_select")
        except Exception:
            self.notice="JSON invalido ou inacessivel."

    async def apply_job(self,doc,selected):
        try:
            directory=Path(self.args.backup_dir)
            if self.args.demo:
                directory=directory/"demo"
            result=await self.radio.apply_restore(doc,selected,directory)
            self.backup_summary=[f"Alteracoes confirmadas: {result['changed']}",
                                 f"Entradas ja existentes: {result['skipped']}",
                                 "Identidade mantida."]
            if result["backup"]:
                self.backup_result=result["backup"]
                self.backup_summary+=["Backup de seguranca:",str(result["backup"])]
            else:
                self.backup_summary.append("Sem alteracoes; nao foi necessario backup.")
        except Exception as exc:
            self.backup_summary=["Restauro/configuracao interrompido.",clean(exc)]
            path=getattr(self.radio,"last_safety_backup",None)
            if path:
                self.backup_summary+=["Backup de seguranca:",str(path),"F5 actualiza. Pode haver alteracoes parciais."]
        finally:
            self.restore_doc=None
            self.restore_selected.clear()
            self.nav("backup_result")

    def start_apply(self,doc,selected):
        if not self.idle() or not self.s.connected:
            self.notice="Liga o radio / aguarda F5."
            return
        self.page="backup_busy"
        self.working=asyncio.create_task(self.apply_job(doc,set(selected)))

    def save_preferences(self):
        try:
            path=prefs_file(self.args.demo)
            value={"theme":THEMES[self.theme],"columns":self.args.columns,
                   "port":self.args.port,"baud":self.args.baud,"ascii":self.args.ascii}
            # settings only; no identities or channel keys
            with tempfile.TemporaryDirectory(dir=path.parent,prefix=".meshterm-prefs-") as d:
                tmp=Path(d)/"settings.json"
                write_json_exclusive(tmp,value)
                tmp.replace(path)
            self.notice="Preferencias guardadas."
        except Exception:
            self.notice="Falha ao guardar preferencias."

    async def do_advert(self):
        try:
            await self.radio.advertise()
            self.nav("backup_menu")
            self.notice="Anuncio aceite." if not self.args.demo else "Anuncio simulado."
        except Exception as exc:
            self.nav("backup_menu")
            self.notice="Falha: "+clean(exc)

    def input(self,k):
        c = self.c
        if self.confirm_quit:
            if isinstance(k,str) and k.lower()=="s":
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
        if self.page=="home" and k in ("7","8","9"):
            self.nav({"7":"channel_menu","8":"contact_menu","9":"backup_menu"}[k])
        elif self.page=="backup_menu":
            if k in ("1","2"):
                if not self.idle() or not self.s.connected:
                    self.notice="Liga o radio / aguarda F5."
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
                    self.notice="Liga o radio / aguarda F5."
            elif k=="6":
                if self.idle() and self.s.connected:
                    self.nav("restore_file")
                    if self.backup_result:
                        self.form_text=str(self.backup_result)
                else:
                    self.notice="Liga o radio / aguarda F5."
            elif k=="7":
                if self.idle() and self.s.connected:
                    try:
                        r=current_rf(self.s.info)
                        self.rf_fields=[f"{r['frequency']/1000:g}",f"{r['bandwidth']/1000:g}",
                                        str(r["spreading_factor"]),str(r["coding_rate"]),str(r["tx_power"])]
                        self.rf_index=0
                        self.nav("rf_edit")
                    except Exception:
                        self.notice="Configuracao RF indisponivel."
                else:
                    self.notice="Liga o radio / aguarda F5."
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
                    self.notice="Selecciona pelo menos uma secao."
        elif self.page=="restore_confirm":
            if k in ("s","S"):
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
            if k in ("s","S"):
                self.start_apply({"public_key":self.s.identity,"radio_settings":self.rf_pending},{"radio"})
            elif k in ("n","N"):
                self.nav("backup_menu")
        elif self.page=="backup_confirm":
            if k in ("s","S") and self.idle() and self.s.connected:
                self.page="backup_busy"
                self.working=asyncio.create_task(self.make_backup(self.backup_private))
            elif k in ("n","N"):
                self.nav("backup_menu")
        elif self.page=="advert_confirm":
            if k in ("s","S") and self.idle() and self.s.connected:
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
            if isinstance(k,str) and k.lower()=="s":
                if self.idle() and self.s.connected:
                    values=tuple(self.form_values)
                    self.form_values=[]
                    self.page="busy_add"
                    self.working=asyncio.create_task(self.save_form(self.form_kind,values))
                else:
                    self.notice="Radio indisponivel; aguarda."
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
                    self.notice="Destino indisponivel - somente leitura."
                elif not valid_text(draft):
                    self.notice="Escreve uma mensagem (max. 140 bytes)."
                else:
                    self.notice="A enviar..."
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
    parser=argparse.ArgumentParser(description="MeshTerm BBS para MeshCore USB serie")
    parser.add_argument("--port",help="COM3 ou /dev/ttyUSB0")
    parser.add_argument("--baud",type=int)
    parser.add_argument("--demo",action="store_true",help="simulacao completamente local")
    parser.add_argument("--ports",action="store_true",help="lista portas serie")
    parser.add_argument("--theme",choices=THEMES)
    parser.add_argument("--columns",choices=(40,80),type=int)
    parser.add_argument("--ascii",action="store_true",default=None,help="substituir caracteres nao ASCII")
    parser.add_argument("--unicode",dest="ascii",action="store_false",default=None,help="conservar unicode")
    parser.add_argument("--backup-dir",default="backups",help="pasta local dos backups")
    parser.add_argument("--inspect-backup",help="verifica JSON sem abrir o radio")
    parser.add_argument("--history-file",help="ficheiro SQLite do historico local")
    parser.add_argument("--no-history",action="store_true",help="nao carregar nem guardar mensagens")

    args=parser.parse_args()
    if args.inspect_backup:
        try:
            result=inspect_backup(args.inspect_backup)
            print("Backup MeshCore: estrutura reconhecida")
            print("No:",clean(result["name"]))
            print("Canais:",result["channels"],"Contactos:",result["contacts"])
            print("Radio:",result["radio"],"| Identidade privada:",result["identity"])
        except Exception:
            parser.exit(1,"Backup invalido ou inacessivel. Nenhum dado escrito.\n")
        return
    apply_prefs(args)
    if args.baud<=0:
        parser.error("baud invalido")
    if args.demo and (args.port or args.ports):
        parser.error("--demo nao abre USB; nao combinar com --port ou --ports")
    if not args.demo:
        try:
            import meshcore
            available=ports()
        except ImportError:
            parser.exit(1,"Instala primeiro: python -m pip install -r requirements.txt\n")
        if args.ports:
            for p in available:
                print(f"{p.device}: {p.description}")
            if not available:
                print("Sem portas serie detectadas.")
            return
        if not args.port:
            if not available:
                parser.exit(1,"Nenhuma porta detectada. Liga o radio, indica --port ou usa --demo.\n")
            for i,p in enumerate(available,1):
                print(f"{i}: {p.device} - {p.description}")
            try:
                choice=int(input("Numero da porta: "))
                if not 1<=choice<=len(available):
                    raise ValueError
                args.port=available[choice-1].device
            except (ValueError,EOFError,KeyboardInterrupt):
                parser.exit(1,"Seleccao cancelada ou invalida.\n")
    try:
        import curses
    except ImportError:
        parser.exit(1,"No Windows instala windows-curses: python -m pip install windows-curses\n")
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
        parser.exit(1,f"Executa num terminal interactivo (minimo 40x20): {exc}\n")
    finally:
        if store:
            store.close()


if __name__ == "__main__":
    main()
