"""Local SQLite archive; no stored private keys/PSKs. One radio+conversation per index."""
import hashlib
import os
from pathlib import Path
import sqlite3

def channel_token(name,secret):
    if not isinstance(secret,bytes) or len(secret)!=16 or not name:
        return None
    return "ch:"+hashlib.sha256(secret+name.encode("utf-8")).hexdigest()

class HistoryStore:
    def __init__(self,path):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        if not self.path.exists():
            try:
                fd=os.open(self.path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
                os.close(fd)
            except FileExistsError:
                pass
        self.db=sqlite3.connect(self.path,timeout=2)
        self.db.execute("""CREATE TABLE IF NOT EXISTS messages(
            id INTEGER PRIMARY KEY, radio TEXT NOT NULL, conversation TEXT NOT NULL,
            stamp TEXT NOT NULL, sender TEXT NOT NULL, text TEXT NOT NULL,
            meta TEXT NOT NULL, status TEXT NOT NULL)""")
        self.db.execute("CREATE INDEX IF NOT EXISTS messages_conv ON messages(radio,conversation,id)")
        self.db.commit()
    def append(self,identity,token,msg):
        row=self.db.execute("INSERT INTO messages(radio,conversation,stamp,sender,text,meta,status) VALUES(?,?,?,?,?,?,?)",
             (identity,token,msg.stamp,msg.sender,msg.text,msg.meta,msg.status))
        self.db.execute("""DELETE FROM messages WHERE radio=? AND conversation=? AND id NOT IN
            (SELECT id FROM messages WHERE radio=? AND conversation=? ORDER BY id DESC LIMIT 200)""",
            (identity,token,identity,token))
        self.db.commit()
        return row.lastrowid
    def update(self,id,status):
        if id is not None:
            self.db.execute("UPDATE messages SET status=? WHERE id=?",(status,id))
            self.db.commit()
    def load(self,identity,token):
        rows=self.db.execute("SELECT id,stamp,sender,text,meta,status FROM messages WHERE radio=? AND conversation=? ORDER BY id DESC LIMIT 200",
                             (identity,token)).fetchall()
        return list(reversed(rows))
    def dm_tokens(self,identity):
        return [r[0] for r in self.db.execute("SELECT DISTINCT conversation FROM messages WHERE radio=? AND conversation LIKE 'dm:%'",(identity,))]
    def close(self):
        self.db.close()
