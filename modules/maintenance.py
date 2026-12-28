"""Local backup catalogue, schedules and current-schema recovery."""
from contextlib import contextmanager, closing
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import secrets
import sqlite3
import threading

from database import database as storage
from modules.authentication import check_attempt
from modules.password_manager import Denied

PAGE = "Reports"
MODES = ("Disabled","Daily","Weekly","On application startup","Before database migration")
LOCK = threading.Lock()
WARNING = "Local databases and backups are unencrypted. Restrict folder access. SHA-256 checks integrity only."


def home(path):
    parent = Path(path).resolve().parent
    return parent.parent if parent.name=="database" else parent


def folder(path):
    return home(path)/"backups"


def fingerprint(path):
    digest = sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b""):
            digest.update(chunk)
    return digest.hexdigest()


@contextmanager
def catalogue(path,exclusive=False):
    target = Path(path).resolve().with_suffix(".reports.sqlite")
    if target.is_symlink() or target.resolve()!=target:
        raise Denied("Invalid report catalogue location.")
    with closing(sqlite3.connect(target,timeout=1)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS exports(id INTEGER PRIMARY KEY, title TEXT, filters TEXT,
          format TEXT, name TEXT, period TEXT, generated TEXT, status TEXT, charts INTEGER);
        CREATE TABLE IF NOT EXISTS copies(name TEXT PRIMARY KEY, created TEXT, size INTEGER,
          digest TEXT, status TEXT, purpose TEXT);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
        """)
        if exclusive:
            db.execute("BEGIN IMMEDIATE")
        with db:
            yield db


@contextmanager
def operation(path):
    if not LOCK.acquire(False):
        raise Denied("A backup or recovery is already in progress.")
    try:
        with catalogue(path,True) as db:
            yield db
    finally:
        LOCK.release()


def clean(path):
    if any(Path(str(path)+suffix).exists() for suffix in ("-wal","-shm","-journal")):
        raise Denied("Database sidecar detected. Close other applications and use a completed SQLite backup.")


def counts(db):
    return {t:db.execute("SELECT count(*) FROM "+t).fetchone()[0] for t in storage.TABLES}


def inspect_file(path,restore=False):
    path=Path(path)
    if path.is_symlink() or not path.is_file() or path.suffix.lower()!=".db":
        raise Denied("Select a regular SQLite .db backup.")
    clean(path)
    try:
        with storage.connection(path,"ro") as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN")
            storage.verify(db)
            version=db.execute("PRAGMA user_version").fetchone()[0]
            if restore and version!=storage.VERSION:
                raise Denied("Restoration requires the current schema version.")
            if restore and not db.execute("SELECT 1 FROM users WHERE role='admin' AND is_active=1").fetchone():
                raise Denied("The backup has no active administrator.")
            numbers=counts(db) if version==storage.VERSION else {}
            if db.execute("PRAGMA journal_mode").fetchone()[0].lower()=="wal" and restore:
                raise Denied("Use a standalone backup in rollback journal mode.")
    except sqlite3.Error as error:
        raise Denied("Backup rejected. Invalid schema, damaged file or integrity check failure.") from error
    return dict(path=str(path.resolve()),version=version,size=path.stat().st_size,
                date=datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat(timespec="seconds"),
                digest=fingerprint(path),counts=numbers)


def remember(db,info,purpose):
    db.execute("INSERT INTO copies VALUES(?,?,?,?,?,?)",
               (info["path"],info["date"],info["size"],info["digest"],"Verified",purpose))


def _create(path,db,purpose):
    location=folder(path)
    if location.is_symlink() or location.resolve()!=location:
        raise Denied("Use a private local backup folder.")
    location.mkdir(mode=0o700,exist_ok=True)
    copy=storage.backup(path)
    info=inspect_file(copy)
    remember(db,info,purpose)
    return info


def create(auth):
    auth.authorize(PAGE)
    with operation(auth.path) as db:
        auth.authorize(PAGE)
        return _create(auth.path,db,"Manual")


def _check_file(path,db,restore=False):
    info=inspect_file(path,restore)
    known=db.execute("SELECT digest FROM copies WHERE name=?",(info["path"],)).fetchone()
    if known and known[0]!=info["digest"]:
        raise Denied("Fingerprint mismatch. Do not restore this file.")
    info["known"]=bool(known)
    return info


def verify_backup(auth,path):
    auth.authorize(PAGE)
    with operation(auth.path) as db:
        try:
            info=_check_file(path,db)
        except Denied as exc:
            db.execute("UPDATE copies SET status='Failed' WHERE name=?",(str(Path(path).resolve()),))
            db.commit()
            raise exc
        if info["known"]:
            db.execute("UPDATE copies SET status='Verified' WHERE name=?",(info["path"],))
        elif Path(path).resolve().parent==folder(auth.path):
            remember(db,info,"First verification")
        return info


def setting(db,key,default=""):
    row=db.execute("SELECT value FROM settings WHERE key=?",(key,)).fetchone()
    return row[0] if row else default


def put(db,key,value):
    db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)",(key,value))


def configure(auth,mode):
    auth.authorize(PAGE)
    if mode not in MODES:
        raise Denied("Choose a valid schedule.")
    with operation(auth.path) as db:
        put(db,"mode",mode)
        put(db,"failure","")


def scheduled(path,now,startup=False,launch_id=""):
    """Internal application timer. It never accepts an export destination."""
    with operation(path) as db:
        mode=setting(db,"mode","Disabled")
        if mode in (MODES[0],MODES[4]) or mode==MODES[3] and not startup:
            return
        token={MODES[1]:now.strftime("%Y-%m-%d"),MODES[2]:now.strftime("%G-W%V"),
               MODES[3]:launch_id or now.isoformat()}[mode]
        if setting(db,mode)==token or setting(db,"failure")==mode+token:
            return
        try:
            info=_create(path,db,mode)
        except (OSError,sqlite3.Error,Denied):
            put(db,"failure",mode+token)
            db.commit()
            raise Denied("Automatic backup failed. Check disk space and folder access.")
        put(db,mode,token)
        put(db,"failure","")
        return info


def status(auth):
    auth.authorize(PAGE)
    with catalogue(auth.path) as db:
        known={r["name"]:dict(r) for r in db.execute("SELECT * FROM copies")}
        mode=setting(db,"mode","Disabled")
        failure=setting(db,"failure")
    files=[]
    for f in folder(auth.path).glob("*.db"):
        if not f.is_file() or f.is_symlink():
            continue
        record=known.get(str(f.resolve()),{})
        files.append(dict(path=str(f),name=f.name,size=f.stat().st_size,stamp=f.stat().st_mtime,
                          status=record.get("status","Unchecked"),digest=record.get("digest","")))
    files.sort(key=lambda r:r["stamp"],reverse=True)
    return dict(files=files,mode=mode,size=Path(auth.path).stat().st_size,version=storage.VERSION,
                folder=folder(auth.path),failure=failure)


def review(auth,source):
    auth.authorize(PAGE)
    source=Path(source)
    if source.samefile(auth.path):
        raise Denied("Select a separate backup.")
    with operation(auth.path) as db:
        info=_check_file(source,db,True)
        with storage.connection(auth.path,"ro") as live:
            live.execute("BEGIN")
            auth._check(live,PAGE)
            info["current"]=counts(live)
            info["live_digest"]=fingerprint(auth.path)
    return info


def _replace(stage,live,safety,original):
    # Allocate and verify rollback space before touching the live file.
    rollback=stage.with_name("rollback.db")
    storage.recover_copy(safety,rollback)
    clean(live)
    if fingerprint(live)!=original:
        raise Denied("Database changed. Recovery stopped.")
    os.replace(stage,live)
    try:
        inspect_file(live,True)
    except BaseException:
        os.replace(rollback,live)
        with storage.connection(live,"ro") as db:
            storage.verify(db)
        raise


def restore(auth,reviewed,password,confirm=False):
    auth.authorize(PAGE)
    if confirm is not True or not password or len(password.encode())>72:
        raise Denied("Enter your administrator password and confirm replacement.")
    live=Path(auth.path)
    if live.is_symlink() or live.suffix.lower()!=".db" or not live.is_file():
        raise Denied("Unsafe recovery target.")
    live=live.resolve()
    source=Path(reviewed["path"])
    with operation(live) as db:
        clean(live)
        if source.samefile(live) or fingerprint(live)!=reviewed["live_digest"]:
            raise Denied("Database changed. Review the comparison again.")
        verified=_check_file(source,db,True)
        if verified["digest"]!=reviewed["digest"]:
            raise Denied("Backup changed. Verify the backup again.")
        with storage.transaction(live) as current:
            row=auth._check(current,PAGE)
            if current.execute("PRAGMA journal_mode").fetchone()[0].lower()!="delete":
                raise Denied("Close all connections and use rollback journal mode.")
            valid=check_attempt(current,row,password,auth.clock())
        if not valid:
            raise Denied("Administrator verification failed. Review again before retrying.")
        original=fingerprint(live)
        safety=_create(live,db,"Pre-restore safety")
        with TemporaryDirectory(dir=live.parent) as temp:
            stage=Path(temp)/"staged.db"
            storage.recover_copy(source,stage)
            if fingerprint(source)!=verified["digest"]:
                raise Denied("Backup changed during staging.")
            with storage.transaction(stage) as staged:
                staged.execute("UPDATE users SET session_version=?",(secrets.randbits(60)+1,))
            inspect_file(stage,True)
            auth.authorize(PAGE)
            _replace(stage,live,safety["path"],original)
            auth.logout()
        return safety



def archive(auth,path,confirm=False):
    auth.authorize(PAGE)
    path=Path(path)
    if confirm is not True or path.resolve().parent!=folder(auth.path) or path.samefile(auth.path):
        raise Denied("Select and confirm a local backup.")
    with operation(auth.path) as db:
        _check_file(path,db)
        target=path.parent/"archive"/path.name
        target.parent.mkdir(mode=0o700,exist_ok=True)
        if target.exists() or target.parent.is_symlink():
            raise Denied("Choose another archive location.")
        path.rename(target)
        db.execute("UPDATE copies SET name=? WHERE name=?",(str(target),str(path.resolve())))
