#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
agsync.py — İki Antigravity hesabı arasında UÇTAN UCA eşleme
=============================================================

Tek yapmanız gereken:  python agsync.py   (ya da Esle.bat'a çift tıklayın)

Neyi taşır?
  * ~/.gemini              → konuşmalar (conversations/*.db), brain/ (artifact'ler, transcript'ler),
                             knowledge, annotations, code_tracker, scratch projeleri, skills, plugin
                             ayarları, GEMINI.md, settings.json, projects.json, trustedFolders.json ...
  * ~/.agents              → yüklü skill'ler
  * ~/.antigravity, ~/.antigravity-ide → eklentiler (extensions), argv.json
  * %APPDATA%/Antigravity/User, %APPDATA%/Antigravity IDE/User → editör ayarları, kısayollar,
                             snippet'ler, globalStorage (state.vscdb), workspaceStorage, yerel geçmiş
  * %APPDATA%/gemini
  * .env, .git ve tüm gizli dosyalar dahil. İsterseniz hesap kimlik dosyaları da (--kimlik).

Nasıl taşır?
  İki hesap ortak bir "hub" klasörü üzerinden eşlenir (Google Drive / OneDrive / Dropbox klasörü,
  USB disk, ağ paylaşımı ya da aynı bilgisayarda C:/Users/Public). Her hesapta betik bir kez
  çalıştırılır:  yerel ⇄ hub  iki yönlü eşleme yapılır.

      [Hesap 1] ⇄ [HUB klasörü] ⇄ [Hesap 2]

  * Son eşlemenin durumu her makinede yerel olarak tutulur (3 yönlü karşılaştırma):
    sadece bir tarafta değişen dosya diğerine kopyalanır, silinen silinir.
  * İki tarafta da değişen dosyada yeni olan kazanır; eskisi çöp kutusuna gider (kaybolmaz).
  * conversation_summaries.db (konuşma listesi/arama) ve state.vscdb satır bazında BİRLEŞTİRİLİR,
    böylece iki hesabın konuşmaları birlikte görünür.
  * SQLite veritabanları (konuşmalar) SQLite yedekleme API'siyle tutarlı kopyalanır; WAL içeriği
    kaybolmaz. Yerel veriye yazmadan önce Antigravity kapatılır, iş bitince yeniden açılır.
  * Silinen/üzerine yazılan her şey  %LOCALAPPDATA%/agsync/trash/  altına taşınır (30 gün saklanır).

Seçenekler
  python agsync.py --deneme          ne yapılacağını gösterir, hiçbir şeye dokunmaz
  python agsync.py --kurulum         hub klasörünü / ayarları yeniden seç
  python agsync.py --hub "G:/My Drive" --evet      soru sormadan çalış
  python agsync.py --kimlik          oauth_creds.json, google_accounts.json da eşlensin
  python agsync.py --izle 300        5 dakikada bir eşle (açıkken sadece hub'a gönderir)

Yalnızca Python standart kütüphanesi (3.9+) kullanılır.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

VERSION = "2.0.0"
IS_WIN = os.name == "nt"
IS_MAC = sys.platform == "darwin"
HUB_DIRNAME = "AntigravitySync"
HUB_MARKER = "agsync-hub.json"
HUB_LOCK = ".agsync-hub-lock.json"
HOST = socket.gethostname()
USER = os.environ.get("USERNAME") or os.environ.get("USER") or "kullanici"
MACHINE_ID = f"{HOST}/{USER}"
TRASH_DAYS = 30

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Makineye/çalışma anına özel, içerik olmayan dosyalar: eşlenmesi bozulmaya yol açar.
RUNTIME_EXCLUDE = [
    "*.db-wal", "*.db-shm", "*.sqlite-wal", "*.sqlite-shm", "*.vscdb-wal", "*.vscdb-shm",
    "*-journal", "*.lock", "*.pid", "*.agsync-tmp", "*.tmp",
    "installation_id", "Thumbs.db", "desktop.ini", ".DS_Store",
]
# Platforma göre yeniden üretilen derleme klasörleri (sadece kod profillerinde, --derleme ile dahil)
BUILD_EXCLUDE = ["node_modules", ".venv", "venv", "__pycache__", "*.pyc"]
# Hesap kimliği: eşlenirse iki kurulum aynı Google hesabıyla açılır (--kimlik ile dahil)
IDENTITY_FILES = ["oauth_creds.json", "google_accounts.json"]

SQLITE_EXT = {".db", ".sqlite", ".sqlite3", ".vscdb"}
SQLITE_MAGIC = b"SQLite format 3\x00"
# Çakışmada üzerine yazmak yerine satır bazında birleştirilen veritabanları
MERGEABLE_DB = {"conversation_summaries.db", "state.vscdb"}


# --------------------------------------------------------------------------- #
# Genel yardımcılar
# --------------------------------------------------------------------------- #
def log(msg: str = "") -> None:
    print(msg, flush=True)


def info(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def interactive() -> bool:
    return bool(sys.stdin) and sys.stdin.isatty()


def ask(prompt: str, default: str = "", choices: list[str] | None = None,
        auto: str | None = None, fallback: str | None = None) -> str:
    """auto: --evet modunda verilecek cevap; fallback: terminal yoksa verilecek cevap."""
    if auto is not None:
        log(f"{prompt} {auto}  (otomatik)")
        return auto
    if not interactive():
        ans = fallback if fallback is not None else default
        log(f"{prompt} {ans}  (etkileşimsiz)")
        return ans
    while True:
        try:
            ans = input(f"{prompt} ").strip() or default
        except EOFError:
            return fallback if fallback is not None else default
        if not choices or ans.lower() in choices:
            return ans
        log(f"  Geçerli seçenekler: {', '.join(choices)}")


def home() -> Path:
    return Path(os.environ.get("AGSYNC_HOME") or Path.home())


def appdata() -> Path:
    if os.environ.get("AGSYNC_HOME"):
        return home() / "AppData" / "Roaming"
    if IS_WIN:
        return Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
    if IS_MAC:
        return Path.home() / "Library" / "Application Support"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))


def data_dir() -> Path:
    if os.environ.get("AGSYNC_DATA"):
        d = Path(os.environ["AGSYNC_DATA"])
    elif IS_WIN:
        d = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "agsync"
    elif IS_MAC:
        d = Path.home() / "Library" / "Application Support" / "agsync"
    else:
        d = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "agsync"
    d.mkdir(parents=True, exist_ok=True)
    return d


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def is_excluded(rel: str, patterns: list[str]) -> bool:
    """'/' içeren desen kök-göreli yola, içermeyen desen yolun her parçasına uygulanır."""
    rl = rel.lower()
    parts = rl.split("/")
    for pat in patterns:
        p = pat.lower()
        if "/" in p:
            p = p.strip("/")
            if fnmatch.fnmatchcase(rl, p) or fnmatch.fnmatchcase(rl, p + "/*"):
                return True
        elif any(fnmatch.fnmatchcase(x, p) for x in parts):
            return True
    return False


# --------------------------------------------------------------------------- #
# Profiller (eşlenecek klasörler)
# --------------------------------------------------------------------------- #
@dataclass
class Profile:
    name: str
    local: Path
    hub: Path
    exclude: list[str] = field(default_factory=list)
    max_bytes: int = 0  # 0 = sınırsız


def profile_specs() -> list[dict]:
    h, ad = home(), appdata()
    runtime_dirs = [f"{d}/{x}" for d in ("antigravity", "antigravity-ide")
                    for x in ("cache", "daemon", "presence", "crashes", "bin")]
    return [
        {"name": "gemini", "path": h / ".gemini", "code": True,
         "exclude": ["tmp/", *runtime_dirs]},
        {"name": "agents", "path": h / ".agents", "code": True},
        {"name": "antigravity-home", "path": h / ".antigravity"},
        {"name": "antigravity-ide-home", "path": h / ".antigravity-ide"},
        {"name": "app-antigravity-user", "path": ad / "Antigravity" / "User"},
        {"name": "app-antigravity-ide-user", "path": ad / "Antigravity IDE" / "User"},
        {"name": "app-gemini", "path": ad / "gemini"},
    ]


def build_profiles(cfg: dict, only: list[str] | None) -> list[Profile]:
    hub = Path(cfg["hub"])
    out = []
    for spec in profile_specs():
        if only and spec["name"] not in only:
            continue
        local, hub_dir = Path(spec["path"]), hub / spec["name"]
        if not local.exists() and not hub_dir.exists():
            continue
        ex = RUNTIME_EXCLUDE + spec.get("exclude", []) + cfg.get("ekstra_haric", [])
        if spec.get("code") and not cfg.get("derleme_klasorleri"):
            ex += BUILD_EXCLUDE
        if not cfg.get("kimlik"):
            ex += IDENTITY_FILES
        out.append(Profile(spec["name"], local, hub_dir, ex,
                           int(float(cfg.get("max_dosya_mb", 0)) * 1048576)))
    for p in out:
        lr, hr = p.local.resolve(), hub.resolve()
        if lr == hr or lr in hr.parents or hr in lr.parents:
            sys.exit(f"HATA: Hub klasörü ({hub}) eşlenen bir klasörün içinde olamaz: {p.local}")
    return out


# --------------------------------------------------------------------------- #
# Tarama ve parmak izi
# --------------------------------------------------------------------------- #
@dataclass
class FileInfo:
    sig: str
    hash: str
    mtime: float
    sqlite: bool = False


def _wal(p: Path) -> Path:
    return p.with_name(p.name + "-wal")


def is_sqlite(p: Path) -> bool:
    if p.suffix.lower() not in SQLITE_EXT:
        return False
    try:
        with p.open("rb") as f:
            return f.read(16) == SQLITE_MAGIC
    except OSError:
        return False


def fingerprint(files: list[Path]) -> str:
    h = hashlib.sha256()
    for f in files:
        with f.open("rb") as fh:
            while block := fh.read(1 << 20):
                h.update(block)
    return h.hexdigest()


def scan(root: Path, prof: Profile, cache: dict) -> dict[str, FileInfo]:
    out: dict[str, FileInfo] = {}
    if not root.is_dir():
        return out
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        d = Path(dirpath)
        rel_dir = d.relative_to(root).as_posix()
        rel_dir = "" if rel_dir == "." else rel_dir + "/"
        dirnames[:] = [x for x in dirnames
                       if not (d / x).is_symlink() and not is_excluded(rel_dir + x, prof.exclude)]
        for fn in filenames:
            rel = rel_dir + fn
            if is_excluded(rel, prof.exclude):
                continue
            fp = d / fn
            try:
                if fp.is_symlink():
                    continue
                st = fp.stat()
                if prof.max_bytes and st.st_size > prof.max_bytes:
                    info(f"  ! atlandı (sınırdan büyük, {human(st.st_size)}): {rel}")
                    continue
                sq = is_sqlite(fp)
                files, mtime, walsig = [fp], st.st_mtime, ""
                if sq:
                    w = _wal(fp)
                    if w.exists() and (wst := w.stat()).st_size:
                        files.append(w)
                        mtime = max(mtime, wst.st_mtime)
                        walsig = f"{wst.st_size}:{wst.st_mtime_ns}"
                sig = f"{st.st_size}:{st.st_mtime_ns}:{walsig}"
                old = cache.get(rel)
                h = old["hash"] if old and old.get("sig") == sig else fingerprint(files)
                out[rel] = FileInfo(sig, h, mtime, sq)
            except OSError as e:
                info(f"  ! okunamadı: {rel} ({e})")
    return out


# --------------------------------------------------------------------------- #
# SQLite: tutarlı kopya ve birleştirme
# --------------------------------------------------------------------------- #
def snapshot_sqlite(src: Path, out: Path) -> None:
    """Açık/WAL modundaki veritabanını bile tutarlı tek dosya olarak kopyalar."""
    if out.exists():
        out.unlink()
    last_err: Exception | None = None
    for uri in (f"{src.resolve().as_uri()}?mode=ro", None):
        try:
            s = (sqlite3.connect(uri, uri=True, timeout=30) if uri
                 else sqlite3.connect(str(src), timeout=30))
            try:
                d = sqlite3.connect(str(out))
                try:
                    s.backup(d)
                    d.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                finally:
                    d.close()
            finally:
                s.close()
            last_err = None
            break
        except sqlite3.Error as e:
            last_err = e
    if last_err:
        w = _wal(src)
        if w.exists() and w.stat().st_size:
            raise OSError(f"SQLite kopyalanamadı: {last_err}")
        shutil.copy2(src, out)  # WAL yoksa ham kopya güvenli
    for sfx in ("-wal", "-shm"):
        leftover = out.with_name(out.name + sfx)
        if leftover.exists():
            leftover.unlink()
    w = _wal(src)
    mt = max(src.stat().st_mtime, w.stat().st_mtime if w.exists() else 0)
    os.utime(out, (time.time(), mt))


def _tables(c: sqlite3.Connection, schema: str) -> tuple[list[str], list[str]]:
    rows = c.execute(f"SELECT name, sql FROM {schema}.sqlite_master WHERE type='table'").fetchall()
    virtual = [n for n, s in rows if (s or "").upper().startswith("CREATE VIRTUAL")]
    normal = [n for n, _ in rows if not n.startswith("sqlite_") and n not in virtual
              and not any(n.startswith(v + "_") for v in virtual)]
    return normal, virtual


def _cols(c: sqlite3.Connection, schema: str, t: str) -> list[str]:
    return [r[1] for r in c.execute(f'PRAGMA {schema}.table_info("{t}")')]


def _key_cols(c: sqlite3.Connection, schema: str, t: str) -> list[str]:
    pk = [r[1] for r in sorted(c.execute(f'PRAGMA {schema}.table_info("{t}")'), key=lambda r: r[5]) if r[5]]
    if pk:
        return pk
    for idx in c.execute(f'PRAGMA {schema}.index_list("{t}")'):
        if idx[2]:  # unique
            return [r[2] for r in c.execute(f'PRAGMA {schema}.index_info("{idx[1]}")')]
    return []


def merge_sqlite(newer: Path, older: Path, out: Path) -> str:
    """newer'ı temel alır; older'daki eksik satırları (ve daha yeni konuşma satırlarını) ekler."""
    with tempfile.TemporaryDirectory() as td:
        old_copy = Path(td) / "older.db"
        snapshot_sqlite(newer, out)
        snapshot_sqlite(older, old_copy)
        c = sqlite3.connect(str(out))
        try:
            c.execute("ATTACH DATABASE ? AS o", (str(old_copy),))
            main_t, main_v = _tables(c, "main")
            old_t, old_v = _tables(c, "o")
            before = c.total_changes
            changed_ids: set[str] = set()
            for t in main_t:
                cols = _cols(c, "main", t)
                if t not in old_t or cols != _cols(c, "o", t):
                    continue
                keys = _key_cols(c, "main", t)
                if not keys:
                    continue
                q = f'"{t}"'
                if len(keys) == 1 and "last_modified_time" in cols:
                    k = keys[0]
                    ids = [r[0] for r in c.execute(
                        f'SELECT x."{k}" FROM o.{q} x LEFT JOIN main.{q} m ON m."{k}" = x."{k}" '
                        f'WHERE m."{k}" IS NULL OR x.last_modified_time > m.last_modified_time')]
                    for i in ids:
                        c.execute(f'INSERT OR REPLACE INTO main.{q} SELECT * FROM o.{q} WHERE "{k}" = ?', (i,))
                    if k == "conversation_id":
                        changed_ids.update(ids)
                else:
                    c.execute(f"INSERT OR IGNORE INTO main.{q} SELECT * FROM o.{q}")
            # Arama dizini (FTS) — taşınan konuşmaların satırlarını da getir
            for v in main_v:
                if v not in old_v or not changed_ids:
                    continue
                vcols = _cols(c, "main", v)
                if "conversation_id" not in vcols or vcols != _cols(c, "o", v):
                    continue
                cl = ", ".join(f'"{x}"' for x in vcols)
                for cid in changed_ids:
                    c.execute(f'DELETE FROM main."{v}" WHERE conversation_id = ?', (cid,))
                    c.execute(f'INSERT INTO main."{v}" ({cl}) SELECT {cl} FROM o."{v}" WHERE conversation_id = ?', (cid,))
            c.commit()
            n = c.total_changes - before
            c.execute("DETACH DATABASE o")
            c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            c.close()
    for sfx in ("-wal", "-shm"):
        leftover = out.with_name(out.name + sfx)
        if leftover.exists():
            leftover.unlink()
    return f"{n} satır birleştirildi"


# --------------------------------------------------------------------------- #
# Planlama (3 yönlü karşılaştırma)
# --------------------------------------------------------------------------- #
@dataclass
class Action:
    kind: str   # copy_ab (yerel→hub), copy_ba (hub→yerel), del_a, del_b, merge
    rel: str
    note: str = ""


LOCAL_WRITE = {"copy_ba", "del_a", "merge"}
LABEL = {"copy_ab": "yerel → hub", "copy_ba": "hub → yerel", "del_a": "sil (yerel)",
         "del_b": "sil (hub)", "merge": "birleştir"}


@dataclass
class Plan:
    prof: Profile
    fa: dict
    fb: dict
    base: dict
    actions: list[Action]


def plan_profile(prof: Profile, state: dict) -> Plan:
    fa = scan(prof.local, prof, state.get("a", {}))
    fb = scan(prof.hub, prof, state.get("b", {}))
    base = state.get("base", {})
    actions: list[Action] = []
    for rel in sorted(set(fa) | set(fb) | set(base)):
        a, b = fa.get(rel), fb.get(rel)
        ha, hb = (a.hash if a else None), (b.hash if b else None)
        oa, ob = base.get(rel, (None, None))
        if a and b and ha == hb:
            continue
        a_ch, b_ch = ha != oa, hb != ob
        if not a_ch and not b_ch:
            continue
        if a_ch and not b_ch:
            actions.append(Action("copy_ab", rel) if a else Action("del_b", rel) if b else None)
        elif b_ch and not a_ch:
            actions.append(Action("copy_ba", rel) if b else Action("del_a", rel) if a else None)
        elif a and b:
            if Path(rel).name.lower() in MERGEABLE_DB and a.sqlite and b.sqlite:
                actions.append(Action("merge", rel, "iki tarafta da değişti"))
            else:
                actions.append(Action("copy_ab" if a.mtime >= b.mtime else "copy_ba", rel,
                                      "çakışma: yeni olan kazandı, eskisi çöpte"))
        elif a or b:
            actions.append(Action("copy_ab" if a else "copy_ba", rel,
                                  "çakışma: silme yerine değişiklik korundu"))
    return Plan(prof, fa, fb, base, [x for x in actions if x])


# --------------------------------------------------------------------------- #
# Uygulama
# --------------------------------------------------------------------------- #
class Executor:
    def __init__(self, prof: Profile, trash: Path, dry: bool):
        self.p, self.trash, self.dry = prof, trash, dry

    def _root(self, side: str) -> Path:
        return self.p.local if side == "a" else self.p.hub

    def _to_trash(self, side: str, rel: str) -> None:
        src = self._root(side) / rel
        if not (src.exists() or src.is_symlink()):
            return
        dst = self.trash / ("yerel" if side == "a" else "hub") / rel
        i = 1
        while dst.exists():
            dst = dst.with_name(f"{dst.name}.{i}")
            i += 1
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))

    def _prune(self, side: str, rel: str) -> None:
        root = self._root(side)
        d = (root / rel).parent
        while d != root and d.is_dir() and not any(d.iterdir()):
            d.rmdir()
            d = d.parent

    def _install(self, src: Path, side: str, rel: str, sqlite_src: bool) -> None:
        dst = self._root(side) / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".agsync-tmp")
        if tmp.exists():
            tmp.unlink()
        if sqlite_src:
            snapshot_sqlite(src, tmp)
        else:
            shutil.copy2(src, tmp)
        self._to_trash(side, rel)               # eski sürüm yedeklenir
        for sfx in ("-wal", "-shm", "-journal"):  # eski WAL yeni veritabanını bozmasın
            self._to_trash(side, rel + sfx)
        os.replace(tmp, dst)

    def run(self, act: Action, fa: dict, fb: dict) -> None:
        note = f"  ({act.note})" if act.note else ""
        info(f"  {'[deneme] ' if self.dry else ''}{LABEL[act.kind]:<12} {act.rel}{note}")
        if self.dry:
            return
        p, rel = self.p, act.rel
        if act.kind == "copy_ab":
            self._install(p.local / rel, "b", rel, fa[rel].sqlite)
        elif act.kind == "copy_ba":
            self._install(p.hub / rel, "a", rel, fb[rel].sqlite)
        elif act.kind in ("del_a", "del_b"):
            side = act.kind[-1]
            self._to_trash(side, rel)
            for sfx in ("-wal", "-shm"):
                self._to_trash(side, rel + sfx)
            self._prune(side, rel)
        elif act.kind == "merge":
            a_new = fa[rel].mtime >= fb[rel].mtime
            newer, older = (p.local / rel, p.hub / rel) if a_new else (p.hub / rel, p.local / rel)
            with tempfile.TemporaryDirectory() as td:
                merged = Path(td) / "merged.db"
                try:
                    msg = merge_sqlite(newer, older, merged)
                except (sqlite3.Error, OSError) as e:
                    info(f"    birleştirilemedi ({e}); yeni olan kullanılıyor")
                    snapshot_sqlite(newer, merged)
                    msg = "yeni olan kullanıldı"
                self._install(merged, "a", rel, False)
                self._install(merged, "b", rel, False)
            info(f"    {msg}")


class StateStore:
    def __init__(self):
        self.dir = data_dir() / "state"
        self.dir.mkdir(parents=True, exist_ok=True)

    def _f(self, name: str, hub: Path) -> Path:
        tag = hashlib.sha1(str(hub.resolve()).lower().encode()).hexdigest()[:8]
        return self.dir / f"{name}-{tag}.json"

    def load(self, prof: Profile) -> dict:
        f = self._f(prof.name, prof.hub)
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def save(self, prof: Profile, data: dict) -> None:
        f = self._f(prof.name, prof.hub)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, f)


def execute_plan(plan: Plan, store: StateStore, trash: Path, dry: bool,
                 hub_only: bool) -> dict[str, int]:
    prof = plan.prof
    stats = {"kopya": 0, "silme": 0, "birleştirme": 0, "atlanan": 0, "hata": 0}
    ex = Executor(prof, trash / prof.name, dry)
    skipped: set[str] = set()
    for act in plan.actions:
        if hub_only and act.kind in LOCAL_WRITE:
            skipped.add(act.rel)
            stats["atlanan"] += 1
            continue
        try:
            ex.run(act, plan.fa, plan.fb)
            key = {"merge": "birleştirme", "del_a": "silme", "del_b": "silme"}.get(act.kind, "kopya")
            stats[key] += 1
        except (OSError, sqlite3.Error) as e:
            skipped.add(act.rel)
            stats["hata"] += 1
            info(f"  ! HATA {act.rel}: {e}")
    if dry:
        return stats
    # Son durumu kaydet (hash önbelleği sayesinde hızlıdır)
    cache_a = {k: vars(v) for k, v in plan.fa.items()}
    cache_b = {k: vars(v) for k, v in plan.fb.items()}
    fa, fb = scan(prof.local, prof, cache_a), scan(prof.hub, prof, cache_b)
    base = {r: v for r, v in plan.base.items() if r in skipped}
    for r in set(fa) & set(fb):
        if r not in skipped:
            base[r] = [fa[r].hash, fb[r].hash]
    store.save(prof, {
        "version": VERSION, "updated": datetime.now().isoformat(timespec="seconds"),
        "base": base,
        "a": {k: vars(v) for k, v in fa.items()},
        "b": {k: vars(v) for k, v in fb.items()},
    })
    return stats


# --------------------------------------------------------------------------- #
# Antigravity uygulamasını algılama / kapatma / açma
# --------------------------------------------------------------------------- #
def list_processes() -> list[tuple[int, int, str, str]]:
    try:
        if IS_WIN:
            ps = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-CimInstance Win32_Process | "
                  "ForEach-Object { \"$($_.ProcessId)|$($_.ParentProcessId)|$($_.Name)|$($_.ExecutablePath)\" }")
            out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                                 capture_output=True, text=True, encoding="utf-8",
                                 errors="replace", timeout=120).stdout
            rows = []
            for line in out.splitlines():
                parts = line.strip().split("|", 3)
                if len(parts) == 4 and parts[0].isdigit():
                    rows.append((int(parts[0]), int(parts[1] or 0), parts[2], parts[3]))
            return rows
        out = subprocess.run(["ps", "-axo", "pid=,ppid=,comm="], capture_output=True,
                             text=True, timeout=30).stdout
        rows = []
        for line in out.splitlines():
            bits = line.split(None, 2)
            if len(bits) == 3 and bits[0].isdigit():
                rows.append((int(bits[0]), int(bits[1]), Path(bits[2]).name, bits[2]))
        return rows
    except (OSError, subprocess.SubprocessError):
        return []


SHELLS = ("python", "py.exe", "pythonw", "powershell", "pwsh", "cmd.exe", "conhost", "bash", "zsh")


def app_processes(rows=None) -> list[tuple[int, int, str, str]]:
    rows = list_processes() if rows is None else rows
    me = os.getpid()
    return [r for r in rows if r[0] != me and "antigravity" in (r[3] or r[2]).lower()
            and not r[2].lower().startswith(SHELLS)]


def running_inside_app(rows) -> bool:
    parent = {pid: (ppid, path or name) for pid, ppid, name, path in rows}
    pid, seen = os.getpid(), set()
    while pid in parent and pid not in seen:
        seen.add(pid)
        pid, path = parent[pid]
        if pid in parent and "antigravity" in (parent[pid][1] or "").lower():
            return True
    return False


def close_app(procs, force_auto: bool | None) -> list[str]:
    mains: dict[str, str] = {}
    for _pid, _ppid, name, path in procs:
        if name.lower().startswith("antigravity") and path:
            mains.setdefault(name, path)
    info("Antigravity kapatılıyor (kaydedilmemiş işiniz varsa pencerede onaylayın)...")
    if IS_WIN:
        for name in mains:
            subprocess.run(["taskkill", "/IM", name], capture_output=True)
    else:
        import signal
        for pid, *_ in procs:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
    deadline = time.time() + 45
    while time.time() < deadline:
        if not app_processes():
            info("Antigravity kapandı.")
            return list(mains.values())
        time.sleep(2)
    remaining = app_processes()
    ans = "e" if force_auto else ask("Antigravity 45 sn'de kapanmadı. Zorla kapatılsın mı? [e/H]:",
                                     "h", ["e", "h"], fallback="h")
    if ans.lower() != "e":
        sys.exit("İptal edildi: Antigravity açıkken yerel veriye yazılamaz.")
    for pid, *_ in remaining:
        if IS_WIN:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
        else:
            try:
                os.kill(pid, 9)
            except OSError:
                pass
    time.sleep(3)
    if app_processes():
        sys.exit("Antigravity kapatılamadı. Elle kapatıp tekrar deneyin.")
    return list(mains.values())


def launch_app(paths: list[str]) -> None:
    for p in paths:
        try:
            if IS_WIN:
                subprocess.Popen([p], creationflags=0x00000008 | 0x00000200, close_fds=True,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
            elif IS_MAC:
                subprocess.Popen(["open", "-a", "Antigravity"])
            else:
                subprocess.Popen([p], start_new_session=True)
            info(f"Antigravity yeniden açıldı: {p}")
        except OSError as e:
            info(f"  ! Antigravity açılamadı ({e}); elle açabilirsiniz.")


def relaunch_outside_app() -> None:
    """Antigravity terminalinden çalıştırıldıysa, uygulama kapanınca ölmemek için bağımsız pencerede devam et."""
    args = [sys.executable, str(Path(__file__).resolve()), *sys.argv[1:], "--bagimsiz"]
    if IS_WIN:
        try:
            subprocess.Popen(args, creationflags=0x00000010 | 0x01000000, close_fds=True)
        except OSError:
            bat = data_dir() / "agsync-devam.bat"
            bat.write_text("@echo off\r\nchcp 65001 >nul\r\n" + subprocess.list2cmdline(args)
                           + "\r\npause\r\n", encoding="utf-8")
            subprocess.Popen(["explorer.exe", str(bat)])
        log("\nAntigravity kapatılacağı için eşleme YENİ BİR PENCEREDE devam ediyor. Bu pencereyi kapatabilirsiniz.")
        sys.exit(0)
    log("Lütfen betiği Antigravity dışındaki bir terminalden çalıştırın.")
    sys.exit(1)


# --------------------------------------------------------------------------- #
# Hub ve yapılandırma
# --------------------------------------------------------------------------- #
def config_path() -> Path:
    return data_dir() / "config.json"


def load_config() -> dict | None:
    try:
        return json.loads(config_path().read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return None


def save_config(cfg: dict) -> None:
    config_path().write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def hub_candidates() -> list[tuple[Path, str]]:
    c: list[tuple[Path, str]] = []
    here = Path(__file__).resolve().parent
    if (here / HUB_MARKER).exists():
        c.append((here, "bu betiğin bulunduğu hub (diğer hesap burayı kullanıyor)"))
    for env in ("OneDriveConsumer", "OneDriveCommercial", "OneDrive"):
        if os.environ.get(env):
            c.append((Path(os.environ[env]), "OneDrive"))
    for p, label in ((Path.home() / "Google Drive", "Google Drive"), (Path.home() / "My Drive", "Google Drive"),
                     (Path.home() / "Dropbox", "Dropbox"), (Path.home() / "iCloudDrive", "iCloud")):
        c.append((p, label))
    if IS_WIN:
        for letter in "DEFGHIJKLMNOPQRSTUVWXYZ":
            root = Path(f"{letter}:/")
            if not os.path.exists(f"{letter}:\\"):
                continue
            for name in ("My Drive", "Drive'ım", "Drive’ım", "Mi unidad", "Meine Ablage", "Mon Drive"):
                c.append((root / name, "Google Drive"))
        c.append((Path("C:/Users/Public"), "aynı bilgisayardaki diğer Windows kullanıcısı için"))
    seen, out = set(), []
    for p, label in c:
        try:
            ok = p.is_dir()
        except OSError:
            ok = False
        key = str(p).lower()
        if ok and key not in seen:
            seen.add(key)
            out.append((p, label))
    return out


def hub_root_for(p: Path) -> Path:
    if (p / HUB_MARKER).exists() or p.name == HUB_DIRNAME:
        return p
    return p / HUB_DIRNAME


def dir_size(p: Path) -> int:
    total = 0
    for dp, _dn, fns in os.walk(p):
        for f in fns:
            try:
                total += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return total


def wizard(args) -> dict:
    log("=" * 64)
    log(" Antigravity Hesap Eşleme — ilk kurulum")
    log("=" * 64)
    log(f"Bu hesap: {MACHINE_ID}\n\nBu hesapta bulunan Antigravity verileri:")
    for spec in profile_specs():
        if spec["path"].exists():
            log(f"  • {spec['name']:<26} {human(dir_size(spec['path'])):>10}  {spec['path']}")
    if args.hub:
        hub = hub_root_for(Path(os.path.expandvars(os.path.expanduser(args.hub))))
    else:
        cands = hub_candidates()
        log("\nİki hesabın buluşacağı ortak HUB klasörünü seçin.\n"
            "  - İki ayrı bilgisayar: Google Drive / OneDrive / Dropbox klasörü, USB disk veya ağ paylaşımı\n"
            "  - Aynı bilgisayarda iki Windows kullanıcısı: C:/Users/Public\n")
        for i, (p, label) in enumerate(cands, 1):
            mark = "  [hub mevcut]" if (hub_root_for(p) / HUB_MARKER).exists() else ""
            log(f"  [{i}] {hub_root_for(p)}   — {label}{mark}")
        log("  ya da tam bir klasör yolu yazın.")
        default = "1" if cands else ""
        while True:
            ans = ask(f"Seçiminiz{' [1]' if default else ''}:", default)
            if ans.isdigit() and 1 <= int(ans) <= len(cands):
                hub = hub_root_for(cands[int(ans) - 1][0])
                break
            if ans and not ans.isdigit():
                hub = hub_root_for(Path(os.path.expandvars(os.path.expanduser(ans.strip('"')))))
                break
            if not interactive():
                sys.exit("Hub klasörü belirtilmedi. --hub \"KLASÖR\" ile çalıştırın.")
    if args.kimlik is None:
        log("\nHesap kimlik dosyaları (oauth_creds.json, google_accounts.json) da eşlensin mi?\n"
            "  EVET : diğer hesap da BU Google hesabıyla oturum açmış olur (iki kurulum tek hesap).\n"
            "  HAYIR: her kurulum kendi hesabında kalır, geri kalan HER ŞEY yine taşınır.")
        kimlik = ask("Kimlik dosyaları eşlensin mi? [e/H]:", "h", ["e", "h", "evet", "hayir", "hayır"],
                     auto="h" if args.evet else None).lower().startswith("e")
    else:
        kimlik = args.kimlik
    cfg = {"version": VERSION, "hub": str(hub), "kimlik": kimlik,
           "derleme_klasorleri": bool(args.derleme), "ekstra_haric": [], "max_dosya_mb": 0}
    save_config(cfg)
    log(f"\nAyarlar kaydedildi: {config_path()}\nHub: {hub}\n")
    return cfg


def prepare_hub(hub: Path, dry: bool) -> None:
    if dry:
        return
    hub.mkdir(parents=True, exist_ok=True)
    me = Path(__file__).resolve()
    target = hub / "agsync.py"
    if me != target.resolve() and (not target.exists() or target.stat().st_mtime < me.stat().st_mtime):
        shutil.copy2(me, target)
    bat = hub / "Esle.bat"
    if not bat.exists():
        bat.write_text(ESLE_BAT, encoding="utf-8")


def update_marker(hub: Path, cfg: dict) -> dict:
    f = hub / HUB_MARKER
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {"machines": {}}
    data["version"] = VERSION
    data.setdefault("machines", {})[MACHINE_ID] = {
        "last_sync": datetime.now().isoformat(timespec="seconds"), "kimlik": cfg.get("kimlik")}
    f.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


class HubLock:
    def __init__(self, hub: Path, auto: bool):
        self.f, self.auto = hub / HUB_LOCK, auto

    def __enter__(self):
        try:
            d = json.loads(self.f.read_text(encoding="utf-8"))
            age = time.time() - d.get("t", 0)
            if d.get("owner") != MACHINE_ID and age < 7200:
                log(f"\nUYARI: {d.get('owner')} {int(age / 60)} dk önce bu hub'da eşleme başlattı ve henüz bitmemiş görünüyor.")
                if ask("Yine de devam edilsin mi? [e/H]:", "h", ["e", "h"],
                       auto="h" if self.auto else None, fallback="h") != "e":
                    sys.exit("İptal edildi. Diğer hesaptaki eşleme bitince tekrar deneyin.")
        except (OSError, json.JSONDecodeError):
            pass
        self.f.write_text(json.dumps({"owner": MACHINE_ID, "t": time.time()}), encoding="utf-8")
        return self

    def __exit__(self, *exc):
        try:
            self.f.unlink()
        except OSError:
            pass


def purge_trash() -> None:
    root = data_dir() / "trash"
    if not root.exists():
        return
    limit = time.time() - TRASH_DAYS * 86400
    for d in root.iterdir():
        try:
            if d.is_dir() and d.stat().st_mtime < limit:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


# --------------------------------------------------------------------------- #
# Ana akış
# --------------------------------------------------------------------------- #
def run_once(cfg: dict, args, watch: bool = False) -> int:
    hub = Path(cfg["hub"])
    profiles = build_profiles(cfg, args.profil)
    store = StateStore()
    dry = args.deneme
    log(f"\n{'[DENEME — hiçbir dosya değişmeyecek] ' if dry else ''}Hub: {hub}")
    if not hub.exists() and not dry:
        hub.mkdir(parents=True, exist_ok=True)
    try:
        others = json.loads((hub / HUB_MARKER).read_text(encoding="utf-8")).get("machines", {})
        for mid, m in others.items():
            if mid != MACHINE_ID:
                log(f"Diğer hesap: {mid} — son eşleme {m.get('last_sync')}")
    except (OSError, json.JSONDecodeError):
        log("Hub ilk kez kullanılıyor.")

    def make_plans() -> list[Plan]:
        plans = []
        for prof in profiles:
            info(f"Taranıyor: {prof.name}  ({prof.local})")
            plans.append(plan_profile(prof, store.load(prof)))
        return plans

    lock = HubLock(hub, args.evet) if not dry else None
    if lock:
        lock.__enter__()
    try:
        prepare_hub(hub, dry)
        plans = make_plans()
        needs_local = any(a.kind in LOCAL_WRITE for p in plans for a in p.actions)
        hub_only, reopen = False, []

        if needs_local and not dry and not args.uygulama_kontrolu_yok:
            rows = list_processes()
            procs = app_processes(rows)
            if procs:
                n_local = sum(a.kind in LOCAL_WRITE for p in plans for a in p.actions)
                log(f"\nAntigravity şu an AÇIK ve bu hesaba {n_local} değişiklik yazılacak.\n"
                    "Konuşma veritabanlarının bozulmaması için yazmadan önce kapatılması gerekiyor.\n"
                    "  [1] Antigravity'yi kapat, eşle, sonra yeniden aç  (önerilen)\n"
                    "  [2] Ben kapatacağım, bekle\n"
                    "  [3] Şimdilik sadece bu hesaptaki değişiklikleri hub'a gönder\n"
                    "  [4] İptal")
                choice = "3" if watch else ask("Seçiminiz [1]:", "1", ["1", "2", "3", "4"],
                                               auto="1" if args.evet else None, fallback="3")
                if choice == "4":
                    sys.exit("İptal edildi.")
                if choice == "3":
                    hub_only = True
                else:
                    if choice == "1":
                        if running_inside_app(rows) and not args.bagimsiz:
                            relaunch_outside_app()
                        reopen = close_app(procs, args.evet or None)
                    else:
                        info("Antigravity'nin kapanması bekleniyor (Ctrl+C ile iptal)...")
                        while app_processes():
                            time.sleep(3)
                    time.sleep(2)
                    info("Uygulama kapalı; son durum için yeniden taranıyor.")
                    plans = make_plans()

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        trash = data_dir() / "trash" / stamp
        total = {"kopya": 0, "silme": 0, "birleştirme": 0, "atlanan": 0, "hata": 0}
        for plan in plans:
            log(f"\n== {plan.prof.name}:  yerel {len(plan.fa)} dosya | hub {len(plan.fb)} dosya | "
                f"{len(plan.actions)} işlem")
            st = execute_plan(plan, store, trash, dry, hub_only)
            for k in total:
                total[k] += st[k]
        if not dry:
            update_marker(hub, cfg)
    finally:
        if lock:
            lock.__exit__(None, None, None)

    log("\n" + "=" * 64)
    log(f"ÖZET: {total['kopya']} kopya, {total['silme']} silme, {total['birleştirme']} birleştirme, "
        f"{total['atlanan']} ertelenen, {total['hata']} hata")
    if total["atlanan"]:
        log("Ertelenen değişiklikler Antigravity kapalıyken bir sonraki çalıştırmada uygulanır.")
    if not dry and (total["kopya"] or total["silme"]):
        log(f"Üzerine yazılan/silinen dosyaların yedeği: {trash}")
    if not dry:
        log("İpucu: Diğer hesapta da betiği çalıştırın; o hesaptaki yeni içerikler için sonra burada bir kez daha.")
    log("=" * 64)
    if reopen:
        launch_app(reopen)
    return 1 if total["hata"] else 0


def main() -> None:
    ap = argparse.ArgumentParser(description="İki Antigravity hesabı arasında uçtan uca eşleme")
    ap.add_argument("-n", "--deneme", action="store_true", help="sadece göster, değişiklik yapma")
    ap.add_argument("--kurulum", action="store_true", help="hub ve ayarları yeniden seç")
    ap.add_argument("--hub", help="ortak hub klasörü (Drive/OneDrive/USB/ağ yolu)")
    k = ap.add_mutually_exclusive_group()
    k.add_argument("--kimlik", dest="kimlik", action="store_true", default=None,
                   help="oauth_creds.json ve google_accounts.json da eşlensin")
    k.add_argument("--kimlik-yok", dest="kimlik", action="store_false",
                   help="hesap kimlik dosyaları eşlenmesin")
    ap.add_argument("--derleme", action="store_true", help="node_modules/.venv da eşlensin")
    ap.add_argument("-y", "--evet", action="store_true", help="soru sorma, önerilen seçenekle devam et")
    ap.add_argument("--izle", type=int, metavar="SN", help="her SN saniyede bir tekrarla")
    ap.add_argument("-p", "--profil", action="append", help="sadece bu profil(ler)")
    ap.add_argument("--uygulama-kontrolu-yok", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--bagimsiz", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--version", action="version", version=VERSION)
    args = ap.parse_args()

    cfg = load_config()
    if cfg is None or args.kurulum or (args.hub and hub_root_for(Path(args.hub)) != Path(cfg["hub"])):
        cfg = wizard(args)
    else:
        changed = False
        if args.kimlik is not None and cfg.get("kimlik") != args.kimlik:
            cfg["kimlik"], changed = args.kimlik, True
        if args.derleme and not cfg.get("derleme_klasorleri"):
            cfg["derleme_klasorleri"], changed = True, True
        if changed:
            save_config(cfg)
    purge_trash()

    lock = data_dir() / "agsync.lock"
    if lock.exists() and time.time() - lock.stat().st_mtime < 7200 and not args.bagimsiz:
        sys.exit(f"Bu hesapta başka bir agsync çalışıyor görünüyor. Emin değilseniz silin: {lock}")
    lock.write_text(str(os.getpid()), encoding="utf-8")
    try:
        if args.izle:
            info(f"İzleme modu: her {args.izle} sn'de bir eşleme. Durdurmak için Ctrl+C.")
            while True:
                run_once(cfg, args, watch=True)
                time.sleep(args.izle)
        code = run_once(cfg, args)
    except KeyboardInterrupt:
        code = 130
        log("\nDurduruldu.")
    finally:
        lock.unlink(missing_ok=True)
    sys.exit(code)


ESLE_BAT = r"""@echo off
chcp 65001 >nul
title Antigravity Hesap Esleme
cd /d "%~dp0"
where python >nul 2>nul && (python "%~dp0agsync.py" %*) || (py -3 "%~dp0agsync.py" %*)
echo.
pause
"""

if __name__ == "__main__":
    main()
