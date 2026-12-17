"""Pure validation and non-destructive restore planning."""
from language import tr
from pathlib import Path
import json
import math
from decimal import Decimal, InvalidOperation
from backup_tools import LIMIT_FILE, fixed_hex
from channel_tools import hashtag

def read_document(path):
    path=Path(path).expanduser()
    if path.stat().st_size>LIMIT_FILE:
        raise ValueError(tr('Backup demasiado grande.'))
    doc=json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(doc,dict):
        raise ValueError(tr('Backup nao e um objecto JSON.'))
    fixed_hex(doc["public_key"],32)
    return doc

def integer(value,lo,hi,label):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or int(value)!=value or not lo<=value<=hi:
        raise ValueError(tr('{0} fora do intervalo permitido.', label))
    return int(value)

def valid_name(value,allow_empty=False):
    if not isinstance(value,str) or not (value or allow_empty) or (value and not value.isprintable()) or len(value.encode("utf-8"))>31:
        raise ValueError(tr('Nome invalido ou demasiado longo (31 bytes).'))
    return value

def current_rf(info):
    return {"frequency":round(info["radio_freq"]*1000),
            "bandwidth":round(info["radio_bw"]*1000),
            "spreading_factor":info["radio_sf"],"coding_rate":info["radio_cr"],
            "tx_power":info["tx_power"]}

def validate_rf(radio,info):
    if not isinstance(radio,dict):
        raise ValueError(tr('Parametros RF ausentes.'))
    old=current_rf(info)
    freq=integer(radio.get("frequency"),150000,960000,tr('Frequencia em kHz'))
    # Conservative guard: not a regulatory-compliance check. Do not shift
    # a 433 MHz radio into an 868/915 MHz band or vice versa.
    if (freq<600000)!=(old["frequency"]<600000):
        raise ValueError(tr('Mudanca de banda RF bloqueada.'))
    bw=integer(radio.get("bandwidth"),7800,500000,tr('Largura de banda Hz'))
    sf=integer(radio.get("spreading_factor"),5,12,"SF")
    cr=integer(radio.get("coding_rate"),5,8,"CR")
    max_power=integer(info.get("max_tx_power"),0,40,tr('Potencia maxima da placa'))
    power=integer(radio.get("tx_power"),0,max_power,tr('Potencia TX'))
    return {"frequency":freq,"bandwidth":bw,"spreading_factor":sf,
            "coding_rate":cr,"tx_power":power}

def parse_rf_fields(fields):
    def milli(v):
        try:
            n=Decimal(v.replace(",", "."))*1000
            if not n.is_finite() or n!=n.to_integral_value():
                raise ValueError
            return int(n)
        except (InvalidOperation,ValueError,OverflowError):
            raise ValueError(tr('Usa MHz/kHz com ate tres casas decimais.'))
    try:
        return {"frequency":milli(fields[0]),"bandwidth":milli(fields[1]),
                "spreading_factor":int(fields[2]),"coding_rate":int(fields[3]),
                "tx_power":int(fields[4])}
    except (ValueError,IndexError):
        raise ValueError(tr('Parametros RF invalidos.'))

def coords(lat,lon):
    lat,lon=float(lat),float(lon)
    if not math.isfinite(lat) or not math.isfinite(lon) or not -90<=lat<=90 or not -180<=lon<=180:
        raise ValueError(tr('Coordenadas invalidas.'))
    return round(lat,6),round(lon,6)

def plan_restore(doc,selected,info,device,contacts,slots):
    """Plan all writes before any mutation. Existing entries are never overwritten."""
    if not selected or not set(selected)<= {"radio","name","position","channels","contacts"}:
        raise ValueError(tr('Selecciona as secoes a restaurar.'))
    plan={"radio":None,"name":None,"position":None,"channels":[],"contacts":[],"skipped":0}
    fixed_hex(doc.get("public_key"),32)
    if "radio" in selected:
        plan["radio"]=validate_rf(doc.get("radio_settings"),info)
        if plan["radio"]==current_rf(info):
            plan["radio"]=None
    if "name" in selected:
        name=valid_name(doc.get("name"))
        if name!=info.get("name"):
            plan["name"]=name
    if "position" in selected:
        position=doc.get("position_settings")
        if not isinstance(position,dict):
            raise ValueError(tr('Posicao ausente.'))
        lat,lon=coords(position.get("latitude"),position.get("longitude"))
        if (lat,lon)!=coords(info["adv_lat"],info["adv_lon"]):
            plan["position"]=(lat,lon)
    if "channels" in selected:
        entries=doc.get("channels")
        if not isinstance(entries,list):
            raise ValueError(tr('Canais ausentes.'))
        simulated=dict(slots)
        for e in entries:
            if not isinstance(e,dict):
                raise ValueError(tr('Canal invalido.'))
            name=valid_name(e.get("name"),allow_empty=True)
            secret=bytes.fromhex(fixed_hex(e.get("secret"),16))
            if not name and secret==bytes(16):
                continue
            if not name or not any(secret):
                raise ValueError(tr('Canal sem nome ou chave nula.'))
            if name.startswith("#") and hashtag(name)!=(name,secret):
                raise ValueError(tr('Chave de hashtag inconsistente.'))
            if any(n==name and k==secret for n,k in simulated.values()):
                plan["skipped"]+=1
                continue
            if any(n and (n==name or k==secret) for n,k in simulated.values()):
                raise ValueError(tr('Conflito em canal; nada restaurado.'))
            if name.casefold()=="public":
                raise ValueError(tr('Canal Public diferente; slot 0 protegido.'))
            free=next((i for i,(n,k) in sorted(simulated.items()) if i>0 and not n and k==bytes(16)),None)
            if free is None:
                raise ValueError(tr('Sem lugares suficientes para canais.'))
            simulated[free]=(name,secret)
            plan["channels"].append((free,name,secret))
    if "contacts" in selected:
        entries=doc.get("contacts")
        if not isinstance(entries,list):
            raise ValueError(tr('Contactos ausentes.'))
        known=set(contacts)
        for e in entries:
            if not isinstance(e,dict):
                raise ValueError(tr('Contacto invalido.'))
            pub=fixed_hex(e.get("public_key"),32)
            if not any(bytes.fromhex(pub)) or pub==info.get("public_key"):
                plan["skipped"]+=1
                continue
            if pub in known:
                plan["skipped"]+=1
                continue
            if any(k.startswith(pub[:12]) for k in known):
                raise ValueError(tr('Prefixo de contacto ambiguo.'))
            name=valid_name(e.get("custom_name") or e.get("name"))
            typ=integer(e.get("type"),1,4,tr('Tipo de contacto'))
            flags=integer(e.get("flags",0),0,255,"Flags")
            lat,lon=coords(e.get("latitude",0),e.get("longitude",0))
            last=integer(e.get("last_advert",0),0,0xffffffff,tr('Ultimo anuncio'))
            # A learned route belongs to the source device. Keep flood
            # (unknown) for added contacts; preserve existing ones unchanged.
            plan["contacts"].append({"public_key":pub,"adv_name":name,"type":typ,"flags":flags,
                                     "adv_lat":lat,"adv_lon":lon,"last_advert":last,
                                     "out_path":"","out_path_len":-1,"out_path_hash_mode":0})
            known.add(pub)
        cap=device.get("max_contacts")
        if plan["contacts"] and (not isinstance(cap,int) or len(known)>cap):
            raise ValueError(tr('Limite de contactos desconhecido ou excedido.'))
    return plan

def change_count(plan):
    return sum(plan[x] is not None for x in ("radio","name","position"))+len(plan["channels"])+len(plan["contacts"])
