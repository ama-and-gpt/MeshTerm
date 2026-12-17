"""MeshCore official-app JSON export + auxiliary MeshTerm metadata.
No network/file writes until explicitly requested by the caller.
"""
from language import tr
from datetime import datetime
import json
import math
import os
from pathlib import Path
import re
import tempfile

LIMIT_FILE = 16*1024*1024

def fixed_hex(value,size):
    if isinstance(value,bytes):
        value=value.hex()
    if not isinstance(value,str) or not re.fullmatch(r"[a-fA-F0-9]{%d}"%(size*2),value):
        raise ValueError(tr('Chave invalida ({0} bytes).', size))
    return value.lower()

def coord(value,limit):
    value=float(value)
    if not math.isfinite(value) or abs(value)>limit:
        raise ValueError(tr('Coordenadas invalidas.'))
    return f"{value:.6f}"

def official_path(contact):
    # The official-app importer expects 2-byte comma-separated hashes.
    # Fall back to an unknown route in the portable file when another
    # hash width is used, rather than invent a route. Full path in sidecar.
    length=contact.get("out_path_len",-1)
    if length==0:
        return ""
    if not isinstance(length,int) or not 1<=length<=32 or contact.get("out_path_hash_mode")!=1:
        return None
    data=contact.get("out_path","")
    if not isinstance(data,str) or not re.fullmatch(r"[0-9a-fA-F]{%d}"%(length*4),data):
        return None
    return ",".join(data[i:i+4] for i in range(0,len(data),4))

def auto_add(settings):
    flags=settings["config"]
    result={"overwrite_oldest":bool(flags&1),
            "auto_add_chat":bool(flags&2),
            "auto_add_repeater":bool(flags&4),
            "auto_add_room_server":bool(flags&8),
            "auto_add_sensor":bool(flags&16)}
    if "max_hops" in settings:
        result["auto_add_max_hops"]=settings["max_hops"] or None
    return result

def build_backup(info,device,contacts,slots,optional,private_key=None,demo=False):
    """Pure conversion: portable document and metadata, not on-air actions."""
    key=fixed_hex(info["public_key"],32)
    if not any(bytes.fromhex(key)) and not demo:
        raise ValueError(tr('Identidade publica nula.'))
    freq=round(float(info["radio_freq"])*1000)
    bw=round(float(info["radio_bw"])*1000)
    if freq<=0 or bw<=0:
        raise ValueError(tr('Parametros radio invalidos.'))
    result={
      "name":str(info["name"]),
      "public_key":key,
      "radio_settings":{"frequency":freq,"bandwidth":bw,
                        "spreading_factor":int(info["radio_sf"]),
                        "coding_rate":int(info["radio_cr"]),
                        "tx_power":int(info["tx_power"])},
      "position_settings":{"latitude":coord(info["adv_lat"],90),
                           "longitude":coord(info["adv_lon"],180)},
      "other_settings":{"manual_add_contacts":int(info["manual_add_contacts"]),
                        "advert_location_policy":int(info["adv_loc_policy"])},
      "channels":[],
      "contacts":[],
    }
    if private_key is not None:
        secret=fixed_hex(private_key,64)
        if not any(bytes.fromhex(secret)):
            raise ValueError(tr('Identidade privada nula.'))
        result["private_key"]=secret
    if "autoadd" in optional:
        result["auto_add_settings"]=auto_add(optional["autoadd"])
    else:
        # older app may read auto_add_settings as absent; do not make up defaults
        pass
    slot_meta=[]
    for idx,(name,secret) in sorted(slots.items()):
        hex_secret=fixed_hex(secret,16)
        # Match Meck's official export, which compacts configured channels
        # and skips empty slots. Keep indices separately.
        slot_meta.append({"slot":idx,"name":name,"export_index":len(result["channels"]) if name else None,
                          "unnamed_nonzero_key":not name and any(secret)})
        if name:
            result["channels"].append({"name":name,"secret":hex_secret})
    path_meta={}
    for pub,c in contacts.items():
        pub=fixed_hex(pub,32)
        if c.get("public_key") and fixed_hex(c["public_key"],32)!=pub:
            raise ValueError(tr('Contacto com chave incoerente.'))
        result["contacts"].append({
            "type":int(c["type"]),"name":str(c["adv_name"]),"custom_name":None,
            "public_key":pub,"flags":int(c["flags"]),
            "latitude":coord(c["adv_lat"],90),"longitude":coord(c["adv_lon"],180),
            "last_advert":int(c["last_advert"]),"last_modified":int(c["lastmod"]),
            "out_path_list":official_path(c)})
        path_meta[pub]={k:c[k] for k in ("out_path","out_path_len","out_path_hash_mode") if k in c}
    # Supplement the official export. Never duplicate secrets or export BLE PIN.
    # Untested/unsupported fields are explicitly listed rather than fabricated.
    metadata={
        "format":"meshterm-backup-metadata","version":1,
        "created":datetime.now().astimezone().isoformat(),
        "demo":demo,"public_key":key,"includes_private_identity":private_key is not None,
        "device":{k:device[k] for k in ("model","ver","fw_build","fw ver","max_contacts",
                                        "max_channels","repeat","path_hash_mode") if k in device},
        "other_radio_parameters":{k:info[k] for k in ("adv_type","max_tx_power","multi_acks",
                            "telemetry_mode_base","telemetry_mode_loc","telemetry_mode_env") if k in info},
        "slot_mapping":slot_meta,"contact_paths":path_meta,
        "optional":optional,
    }
    return result,metadata

def backup_name(name,demo):
    safe=re.sub(r"[^a-zA-Z0-9_-]+","_",name).strip("_")[:35] or "node"
    stamp=datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    return ("DEMO_" if demo else "")+f"meshcore_{safe}_{stamp}"

def write_json_exclusive(path,data):
    # Reserve the destination without replacing a pre-existing backup.
    # Write a complete temp file and commit to the exclusively reserved path.
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd,tmp=tempfile.mkstemp(prefix=".meshterm-",suffix=".tmp",dir=path.parent)
    reserved=False
    try:
        with os.fdopen(fd,"w",encoding="utf-8",newline="\n") as f:
            json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        out=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        reserved=True
        os.close(out)
        os.replace(tmp,path)
        reserved=False
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
        if reserved:
            path.unlink(missing_ok=True)

def save_backup(directory,official,metadata):
    directory=Path(directory).expanduser().resolve()
    stem=backup_name(official["name"],metadata["demo"])
    main=directory/(stem+".json")
    extra=directory/(stem+".meshterm.json")
    metadata=dict(metadata,official_filename=main.name)
    # No key, channel name, or contact is exposed in console output.
    write_json_exclusive(main,official)
    try:
        write_json_exclusive(extra,metadata)
    except Exception:
        # Main is valid and valuable; report the partial result explicitly.
        return main,None
    return main,extra

def inspect_backup(path):
    path=Path(path).expanduser()
    if path.stat().st_size>LIMIT_FILE:
        raise ValueError(tr('Ficheiro demasiado grande.'))
    data=json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data,dict):
        raise ValueError(tr('Esperado objecto JSON.'))
    fixed_hex(data["public_key"],32)
    if not any(x in data for x in ("private_key","radio_settings","channels","contacts")):
        raise ValueError(tr('Nao e um backup MeshCore oficial.'))
    if "private_key" in data:
        fixed_hex(data["private_key"],64)
    channels=data.get("channels",[])
    contacts=data.get("contacts",[])
    if not isinstance(channels,list) or not isinstance(contacts,list):
        raise ValueError(tr('Listas invalidas.'))
    for ch in channels:
        if not isinstance(ch["name"],str):
            raise ValueError(tr('Nome de canal invalido.'))
        fixed_hex(ch["secret"],16)
    for c in contacts:
        fixed_hex(c["public_key"],32)
    radio=data.get("radio_settings")
    if radio is not None:
        if not isinstance(radio,dict):
            raise ValueError(tr('Parametros radio invalidos.'))
        for k in ("frequency","bandwidth","spreading_factor","coding_rate","tx_power"):
            if k not in radio or not isinstance(radio[k],(int,float)) or not math.isfinite(radio[k]):
                raise ValueError(tr('Parametros radio incompletos.'))
    return {"name":str(data.get("name","")), "identity":("private_key" in data),
            "radio":radio is not None,"channels":len(channels),"contacts":len(contacts)}
