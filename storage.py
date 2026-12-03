"""SQLite persistence for uploaded source records and citizen submissions."""
import json, sqlite3
from pathlib import Path

class Store:
    def __init__(self,path='data/satarka.sqlite3'):
        self.path=Path(path); self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS records (kind TEXT NOT NULL, record_id TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(kind,record_id))')
            db.execute('CREATE TABLE IF NOT EXISTS audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT NOT NULL, record_id TEXT, source_file TEXT, location TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
            db.execute('CREATE TABLE IF NOT EXISTS app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
    def connect(self): return sqlite3.connect(self.path)
    def _record_id(self,kind,record,record_id=None):
        if record_id is None:
            if kind=='bid': record_id=f"{record.get('tender_id')}::{record.get('vendor')}"
            elif kind=='amendment': record_id=record.get('amendment_id') or f"{record.get('tender_id')}::amendment"
            elif kind=='payment': record_id=record.get('payment_id') or f"{record.get('tender_id')}::payment"
            else: record_id=record.get('report_id') or record.get('tender_id') or record.get('name') or record.get('id')
        record_id=str(record_id)
        if record_id=='None': raise ValueError('A stable record ID is required')
        return record_id
    def save(self,kind,record,record_id=None):
        return self.save_many(kind,[record],[record_id])[0]
    def save_many(self,kind,records,record_ids=None):
        rows=list(records); ids=list(record_ids) if record_ids else [None]*len(rows)
        if len(ids)!=len(rows): raise ValueError('record_ids and records must have matching lengths')
        values=[]; logs=[]; returned=[]
        for row,record_id in zip(rows,ids):
            key=self._record_id(kind,row,record_id); returned.append(key)
            values.append((kind,key,json.dumps(row,ensure_ascii=False,default=str)))
            ref=row.get('source_ref') or {}; logs.append(('upsert',key,ref.get('file'),ref.get('location')))
        with self.connect() as db:
            db.executemany('INSERT INTO records(kind,record_id,payload) VALUES(?,?,?) ON CONFLICT(kind,record_id) DO UPDATE SET payload=excluded.payload',values)
            db.executemany('INSERT INTO audit_log(action,record_id,source_file,location) VALUES(?,?,?,?)',logs)
        return returned
    def seed_if_version(self,kind,records,version):
        key=f'dataset_seed:{kind}'
        with self.connect() as db:
            current=db.execute('SELECT value FROM app_meta WHERE key=?',(key,)).fetchone()
            if current and current[0]==str(version):return False
            seeded_key=f'dataset_seed_ids:{kind}'
            seeded_row=db.execute('SELECT value FROM app_meta WHERE key=?',(seeded_key,)).fetchone()
            if current:
                if seeded_row:
                    old_ids=json.loads(seeded_row[0])
                    db.executemany('DELETE FROM records WHERE kind=? AND record_id=?',[(kind,item) for item in old_ids])
                else:
                    legacy_files={'tender':'awards.csv','company':'company_registry.csv','bid':'bids.csv','amendment':'amendments.csv','payment':'payments.csv'}
                    if kind in legacy_files:
                        for old_id,payload in db.execute('SELECT record_id,payload FROM records WHERE kind=?',(kind,)).fetchall():
                            row=json.loads(payload); ref=row.get('source_ref') or {}
                            if ref.get('file')==legacy_files[kind] and str(ref.get('location','')).startswith('row '):
                                db.execute('DELETE FROM records WHERE kind=? AND record_id=?',(kind,old_id))
            rows=list(records); values=[]; logs=[]
            seeded_ids=[]
            for row in rows:
                record_id=self._record_id(kind,row); seeded_ids.append(record_id); values.append((kind,record_id,json.dumps(row,ensure_ascii=False,default=str)))
                ref=row.get('source_ref') or {}; logs.append(('seed',record_id,ref.get('file'),ref.get('location')))
            db.executemany('INSERT INTO records(kind,record_id,payload) VALUES(?,?,?) ON CONFLICT(kind,record_id) DO UPDATE SET payload=excluded.payload',values)
            db.executemany('INSERT INTO audit_log(action,record_id,source_file,location) VALUES(?,?,?,?)',logs)
            db.execute('INSERT INTO app_meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,str(version)))
            db.execute('INSERT INTO app_meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(seeded_key,json.dumps(seeded_ids)))
        return True
    def all(self,kind):
        with self.connect() as db: rows=db.execute('SELECT payload FROM records WHERE kind=? ORDER BY record_id',(kind,)).fetchall()
        return [json.loads(row[0]) for row in rows]
    def log(self,limit=100):
        with self.connect() as db:
            db.row_factory=sqlite3.Row
            rows=db.execute('SELECT * FROM audit_log ORDER BY id DESC LIMIT ?',(limit,)).fetchall()
        return [dict(r) for r in rows]
