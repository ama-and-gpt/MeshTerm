"""Validacao de canais e contactos. Sem IO, sem gravar segredos em disco."""
from language import tr
import hashlib
import secrets
from urllib.parse import urlsplit, parse_qs

PUBLIC_KEY = bytes.fromhex("8b3387e9c5cdea6ac9e5edbaa115cd72")

def name_ok(name):
    name = name.strip()
    if not name or not name.isprintable() or len(name.encode("utf-8")) > 31:
        raise ValueError(tr('Nome: 1 a 31 bytes UTF-8.'))
    return name

def hex_key(text, size):
    text = "".join(text.split())
    if len(text) != size * 2 or any(c not in "0123456789abcdefABCDEF" for c in text):
        raise ValueError(tr('Chave: {0} caracteres hexadecimais.', size*2))
    value = bytes.fromhex(text)
    if not any(value):
        raise ValueError(tr('Chave nula nao permitida.'))
    return value

def hashtag(topic):
    topic = topic.strip()
    if not topic.startswith("#"):
        topic = "#" + topic
    topic = name_ok(topic)
    if len(topic) < 2 or any(c.isspace() for c in topic):
        raise ValueError(tr('Indica um #hashtag sem espacos.'))
    return topic, hashlib.sha256(topic.encode("utf-8")).digest()[:16]

def named_channel(name, secret=None):
    name = name_ok(name)
    if name.startswith("#") or name.casefold() == "public":
        raise ValueError(tr('Usa o menu de hashtag ou o canal Public.'))
    if secret is None:
        secret = secrets.token_bytes(16)
        while not any(secret) or secret == PUBLIC_KEY:
            secret = secrets.token_bytes(16)
    if len(secret) != 16 or not any(secret) or secret == PUBLIC_KEY:
        raise ValueError(tr('Chave privada invalida.'))
    return name, secret

def uri_fields(uri, kind):
    url = urlsplit(uri.strip())
    if url.scheme != "meshcore" or url.netloc != kind or url.path != "/add" or url.fragment:
        raise ValueError(tr('Esperado link meshcore://{0}/add?...', kind))
    values = parse_qs(url.query, strict_parsing=True)
    if any(len(v) != 1 for v in values.values()):
        raise ValueError(tr('Link com parametros repetidos.'))
    return {k:v[0] for k,v in values.items()}

def channel_uri(uri):
    fields = uri_fields(uri, "channel")
    if fields.get("region_scope"):
        raise ValueError(tr('Canais regionais ainda nao suportados.'))
    name = name_ok(fields.get("name", ""))
    secret = hex_key(fields.get("secret", ""), 16)
    if name.startswith("#"):
        if (name,secret) != hashtag(name):
            raise ValueError(tr('Chave nao corresponde ao hashtag.'))
    elif name.casefold() == "public":
        if secret != PUBLIC_KEY:
            raise ValueError(tr('Chave Public incorrecta.'))
    else:
        named_channel(name,secret)
    return name,secret

def contact_uri(uri):
    fields = uri_fields(uri, "contact")
    if fields.get("type") != "1":
        raise ValueError(tr('Apenas contactos Companion (tipo 1).'))
    return name_ok(fields.get("name","")), hex_key(fields.get("public_key",""),32).hex()

def contact_record(name, key):
    name = name_ok(name)
    key = hex_key(key,32).hex()
    # Sem um anuncio recebido, nao inventar coordenadas, data ou rota.
    return {"public_key":key,"type":1,"flags":0,"out_path_len":-1,
            "out_path_hash_mode":0,"out_path":"","adv_name":name,
            "last_advert":0,"adv_lat":0.0,"adv_lon":0.0}

def choose_slot(slots,name,secret):
    """slots: {idx:(nome, bytes)} frescos. Nunca usar slot 0 ou ocupado."""
    for idx,(old_name,old_secret) in slots.items():
        if old_name == name and old_secret == secret:
            return idx,False
        if old_name == name or (old_name and old_secret == secret):
            raise ValueError(tr('Ja existe canal com esse nome ou chave.'))
    if name.casefold()=="public":
        raise ValueError(tr('Public nao encontrado. Slot 0 protegido.'))
    for idx,(old_name,old_secret) in sorted(slots.items()):
        if idx > 0 and not old_name and old_secret == bytes(16):
            return idx,True
    raise ValueError(tr('Sem posicao livre confirmada no radio.'))
