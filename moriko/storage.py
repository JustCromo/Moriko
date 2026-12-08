"""Lettura e scrittura sicure dei file di Moriko in ~/.local/share/moriko (XDG).

- cartella 0700, file 0600, mai seguire collegamenti simbolici (O_NOFOLLOW);
- solo file regolari, dell'utente, non più grandi di MAX_FILE_BYTES;
- scrittura atomica (file temporaneo + fsync + rename) e copia .bak dell'ultimo stato valido;
- un lock (flock) perché palco, isola e CLI non scrivano insieme.
"""

from __future__ import annotations

import errno
import fcntl
import json
import math
import os
import secrets
import stat
import time
from contextlib import contextmanager
from pathlib import Path

from . import state as st
from .errors import MorikoError

MAX_FILE_BYTES = 256 * 1024
MAX_BACKUP_BYTES = 4 * 1024 * 1024
BACKUP_FORMAT = "moriko-backup"
BACKUP_VERSION = 1
MAX_ALBUM_ENTRIES = 1000
ALBUM_VERSION = 1
LOCK_TIMEOUT = 5.0


def data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(Path.home(), ".local", "share")
    return Path(base) / "moriko"


class UnsafeFile(Exception):
    pass


class BadContent(ValueError):
    pass


def _reject_constant(name: str) -> None:
    raise BadContent(f"constant {name}")


def parse_json(data: bytes) -> object:
    try:
        return json.loads(data.decode("utf-8"), parse_constant=_reject_constant)
    except (ValueError, RecursionError, UnicodeDecodeError) as exc:
        raise BadContent(str(exc)) from None


def dump_json(obj: object) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, indent=1, allow_nan=False) + "\n").encode()


class Store:
    def __init__(self, directory: Path | None = None) -> None:
        self.dir = Path(directory) if directory is not None else data_dir()
        self.state_path = self.dir / "state.json"
        self.bak_path = self.dir / "state.json.bak"
        self.album_path = self.dir / "album.json"
        self.album_bak_path = self.dir / "album.json.bak"
        self.treasures_path = self.dir / "treasures.json"
        self.lock_path = self.dir / "lock"
        self.stage_lock_path = self.dir / "stage.lock"

    # --- cartella e lock ------------------------------------------------------

    def ensure_dir(self) -> None:
        try:
            info = os.lstat(self.dir)
        except FileNotFoundError:
            self.dir.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.mkdir(self.dir, 0o700)
            except FileExistsError:
                pass
            info = os.lstat(self.dir)
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise MorikoError("unsafe_path", path=str(self.dir))
        if info.st_uid != os.getuid():
            raise MorikoError("unsafe_path", path=str(self.dir))
        if stat.S_IMODE(info.st_mode) & 0o077:
            os.chmod(self.dir, 0o700)

    @contextmanager
    def locked(self):
        self.ensure_dir()
        try:
            fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC,
                         0o600)
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise MorikoError("unsafe_path", path=str(self.lock_path)) from None
            raise MorikoError("state_unreadable", path=str(self.lock_path),
                              detail=exc.strerror) from None
        try:
            deadline = time.monotonic() + LOCK_TIMEOUT
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise MorikoError("busy") from None
                    time.sleep(0.02)
            yield
        finally:
            os.close(fd)  # chiudere rilascia anche il lock

    # --- presenza del palco ---------------------------------------------------
    # Il palco tiene questo lock finché è aperto: se si chiude o va in crash il sistema lo
    # rilascia da solo. Così CLI e app sanno se possono mostrare il soffione della doccia.

    def _open_stage_lock(self, create: bool) -> int | None:
        flags = os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC | (os.O_CREAT if create else 0)
        try:
            return os.open(self.stage_lock_path, flags, 0o600)
        except FileNotFoundError:
            return None
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise MorikoError("unsafe_path", path=str(self.stage_lock_path)) from None
            raise

    def hold_stage_lock(self) -> int | None:
        """Per il palco: prende il lock e restituisce il descrittore (None se già preso)."""
        self.ensure_dir()
        fd = self._open_stage_lock(create=True)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            return None
        return fd

    def stage_running(self) -> bool:
        try:
            fd = self._open_stage_lock(create=False)
        except (MorikoError, OSError):
            return False
        if fd is None:
            return False
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        finally:
            os.close(fd)   # chiudere rilascia il lock eventualmente preso
        return False

    # --- lettura e scrittura grezze ---------------------------------------------

    def _read(self, path: Path) -> bytes | None:
        """Legge un file regolare dell'utente senza seguire collegamenti. None se non esiste."""
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
        try:
            fd = os.open(path, flags)
        except FileNotFoundError:
            return None
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise UnsafeFile(str(path)) from None
            raise MorikoError("state_unreadable", path=str(path), detail=exc.strerror) from None
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
                raise UnsafeFile(str(path))
            if info.st_size > MAX_FILE_BYTES:
                raise BadContent("file too large")
            chunks, total = [], 0
            while True:
                chunk = os.read(fd, 65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_FILE_BYTES:
                    raise BadContent("file too large")
                chunks.append(chunk)
            return b"".join(chunks)
        finally:
            os.close(fd)

    def _write_atomic(self, path: Path, data: bytes) -> None:
        tmp = path.with_name(f".{path.name}.{secrets.token_hex(6)}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                     0o600)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)  # sostituisce anche un eventuale collegamento, senza seguirlo
        except BaseException:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass
            raise
        dfd = os.open(self.dir, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)

    def _quarantine(self, path: Path) -> Path:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        target = path.with_name(f"{path.name}.corrupt-{stamp}-{secrets.token_hex(3)}")
        os.rename(path, target)  # rename non segue i collegamenti
        return target

    # --- stato ------------------------------------------------------------

    def _load_valid(self, path: Path) -> st.State:
        data = self._read(path)
        if data is None:
            raise FileNotFoundError(str(path))
        try:
            return st.from_dict(parse_json(data))
        except st.InvalidState as exc:
            raise BadContent(f"field {exc}") from None

    def load_state(self, notices: list[str]) -> st.State | None:
        """Carica lo stato. Se è rovinato lo sposta da parte e riparte dal .bak, se valido."""
        try:
            return self._load_valid(self.state_path)
        except FileNotFoundError:
            return None
        except UnsafeFile:
            raise MorikoError("unsafe_path", path=str(self.state_path)) from None
        except BadContent as exc:
            moved = self._quarantine(self.state_path)
            reason = str(exc)
        try:
            recovered = self._load_valid(self.bak_path)
        except (FileNotFoundError, UnsafeFile, BadContent):
            raise MorikoError("state_corrupt", path=str(moved), detail=reason) from None
        self._write_atomic(self.state_path, dump_json(recovered.to_dict()))
        notices.append("recovered_backup")
        return recovered

    def save_state(self, s: st.State, previous: st.State | None) -> None:
        # Ricontrolla prima di scrivere: un bug non deve mai produrre un file illeggibile.
        st.from_dict(json.loads(json.dumps(s.to_dict())))
        if previous is not None:
            self._write_atomic(self.bak_path, dump_json(previous.to_dict()))
        self._write_atomic(self.state_path, dump_json(s.to_dict()))

    # --- album ------------------------------------------------------------

    def load_album(self, notices: list[str]) -> list[dict]:
        for path in (self.album_path, self.album_bak_path):
            try:
                data = self._read(path)
                if data is None:
                    if path == self.album_path:
                        return []
                    break
                entries = validate_album(parse_json(data))
                if path == self.album_bak_path:
                    notices.append("album_recovered")
                return entries
            except UnsafeFile:
                raise MorikoError("unsafe_path", path=str(path)) from None
            except BadContent:
                if path == self.album_path:
                    self._quarantine(path)
        notices.append("album_reset")
        return []

    # --- tesoretti (la collezione resta anche quando uno spiritello se ne va) ---------

    def load_treasures(self) -> dict[str, int]:
        try:
            data = self._read(self.treasures_path)
            if data is None:
                return {k: 0 for k in st.TREASURE_KINDS}
            return validate_treasures(parse_json(data))
        except UnsafeFile:
            raise MorikoError("unsafe_path", path=str(self.treasures_path)) from None
        except BadContent:
            self._quarantine(self.treasures_path)
            return {k: 0 for k in st.TREASURE_KINDS}

    def save_treasures(self, counts: dict[str, int]) -> None:
        validate_treasures({"version": 1, "counts": counts})
        self._write_atomic(self.treasures_path, dump_json({"version": 1, "counts": counts}))

    def save_album(self, entries: list[dict]) -> None:
        validate_album({"version": ALBUM_VERSION, "entries": entries})
        try:
            old = self._read(self.album_path)
        except (UnsafeFile, BadContent):
            old = None
        if old is not None:
            self._write_atomic(self.album_bak_path, old)
        self._write_atomic(self.album_path,
                           dump_json({"version": ALBUM_VERSION, "entries": entries}))


# --- copia di sicurezza ---------------------------------------------------------
# Un file solo con spiritello e album, da salvare dove vuoi e ripristinare (anche su un
# altro computer). Quando lo si legge è un file qualunque: si controlla tutto.

def make_backup(s: st.State | None, album: list[dict], now: float,
                treasures: dict[str, int] | None = None) -> bytes:
    return dump_json({"format": BACKUP_FORMAT, "version": BACKUP_VERSION, "saved_at": now,
                      "state": s.to_dict() if s is not None else None,
                      "album": {"version": ALBUM_VERSION, "entries": album},
                      "treasures": {"version": 1, "counts": treasures or {}}})


def write_backup(path: Path, data: bytes, overwrite: bool = False) -> None:
    """Scrive la copia in un file nuovo. Con overwrite (l'utente ha già confermato nella
    finestra di salvataggio) sostituisce il file in modo atomico, senza seguire collegamenti."""
    if overwrite:
        tmp = path.with_name(f".{path.name}.{secrets.token_hex(6)}.tmp")
        write_backup(tmp, data)
        try:
            os.replace(tmp, path)
        except OSError as exc:
            os.unlink(tmp)
            raise MorikoError("state_unreadable", path=str(path), detail=exc.strerror) from None
        return
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                     0o600)
    except FileExistsError:
        raise MorikoError("backup_exists", path=str(path)) from None
    except OSError as exc:
        raise MorikoError("state_unreadable", path=str(path), detail=exc.strerror) from None
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())


def read_backup(path: Path) -> tuple[st.State | None, list[dict], dict[str, int]]:
    """Legge e controlla una copia. Solleva backup_invalid per qualunque contenuto sbagliato."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise MorikoError("unsafe_path", path=str(path)) from None
        raise MorikoError("state_unreadable", path=str(path), detail=exc.strerror) from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise MorikoError("unsafe_path", path=str(path))
        data = os.read(fd, MAX_BACKUP_BYTES + 1)
    finally:
        os.close(fd)
    try:
        if len(data) > MAX_BACKUP_BYTES:
            raise BadContent("too large")
        raw = parse_json(data)
        if not isinstance(raw, dict) or raw.get("format") != BACKUP_FORMAT \
                or raw.get("version") != BACKUP_VERSION:
            raise BadContent("format")
        state = None if raw.get("state") is None else st.from_dict(raw["state"])
        album = validate_album(raw.get("album"))
        treasures = validate_treasures(raw.get("treasures", {"version": 1, "counts": {}}))
    except (BadContent, st.InvalidState):
        raise MorikoError("backup_invalid", path=str(path)) from None
    return state, album, treasures


def validate_treasures(raw: object) -> dict[str, int]:
    if not isinstance(raw, dict) or raw.get("version") != 1 or not isinstance(raw.get("counts"), dict):
        raise BadContent("treasures")
    counts = raw["counts"]
    if any(k not in st.TREASURE_KINDS or isinstance(v, bool) or not isinstance(v, int)
           or not 0 <= v <= st.MAX_COUNTER for k, v in counts.items()):
        raise BadContent("treasures")
    return {k: counts.get(k, 0) for k in st.TREASURE_KINDS}


def album_entry(s: st.State) -> dict:
    return {
        "spirit_id": s.spirit_id,
        "form": s.form,
        "final_phase": s.final_phase,
        "born_at": s.born_at,
        "left_at": s.left_at,
        "reason": s.leave_reason,
        "care_mistakes": s.care_mistakes,
        "weight": round(s.weight, 1),
    }


def validate_album(raw: object) -> list[dict]:
    if not isinstance(raw, dict) or raw.get("version") != ALBUM_VERSION:
        raise BadContent("album version")
    entries = raw.get("entries")
    if not isinstance(entries, list) or len(entries) > MAX_ALBUM_ENTRIES:
        raise BadContent("album entries")
    out, seen = [], set()
    for e in entries:
        if not isinstance(e, dict):
            raise BadContent("album entry")
        try:
            sid = e.get("spirit_id")
            if not isinstance(sid, str) or not st._SPIRIT_ID.match(sid) or sid in seen:
                raise BadContent("spirit_id")
            seen.add(sid)
            born = st._ts(e, "born_at")
            left = st._ts(e, "left_at")
            if left < born:
                raise BadContent("left_at")
            weight = e.get("weight")
            if (isinstance(weight, bool) or not isinstance(weight, (int, float))
                    or not math.isfinite(weight) or not 0 <= weight <= st.MAX_WEIGHT):
                raise BadContent("weight")
            out.append({
                "spirit_id": sid,
                "form": st._choice(e, "form", st.FORMS),
                "final_phase": st._choice({"final_phase": st.old_phase(e.get("final_phase"))},
                                          "final_phase", st.PHASES),
                "born_at": born, "left_at": left,
                "reason": st._choice(e, "reason", st.LEAVE_REASONS),
                "care_mistakes": st._int(e, "care_mistakes", 0, st.MAX_COUNTER),
                "weight": float(weight),
            })
        except st.InvalidState as exc:
            raise BadContent(f"album {exc}") from None
    return out
