"""Encrypted backups, restore tests and restore (DEPLOYMENT.md §5, Phase 7).

A backup is one file, ``data/backups/jobradar-<UTC time>.jrbk``: a gzip'd tar holding a
``pg_dump -Fc`` of the database, the owner's own files (generated materials, the claim
profile) and a manifest with row counts, all sealed with AES-256-GCM under the data key.
Cached source pages (``raw_payload``) are left out: later searches fetch them again.
The data key itself is never inside a backup: keep a private copy of
``data/secrets/data_key`` somewhere else, or the backups cannot be opened.

A restore test opens the newest backup, checks every checksum, restores the dump into a
throwaway database on the same server, compares row counts and drops it again. Old
backups are pruned grandfather-father-son: 7 daily, 4 weekly, 6 monthly.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import re
import secrets
import tarfile
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.errors import AppError, NotFoundError, ValidationFailedError
from jobradar.infrastructure.crypto import DataKey, DataKeyError, Sealed
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.pgtools import PgToolError, PgTools, Target

MAGIC = b"JRBK1\n"
_AAD = "jobradar-backup-v1"
FILE_DIRS = ("materials", "profile", "resumes")  # owner files; exports are regenerated
MAX_FILES_BYTES = 512 * 1024 * 1024
_NAME = re.compile(r"^jobradar-(\d{8}T\d{6}Z)(?:-[a-z0-9]{4})?\.jrbk$")
COUNT_TABLES = (  # "company" until 0014, "employer" after (ADR-V2-019); absent ones skipped
    "job", "company", "employer", "application", "application_event", "material", "schedule",
    "preference_revision", "profile_revision", "email_message", "run", "resume",
)  # fmt: skip
# Downloaded source pages: a 30-day cache nothing refers to, fetched again by later searches.
# It was three quarters of a backup, which must stay under 2 GiB (the AES-GCM limit).
CACHE_TABLES = ("raw_payload",)
KEEP_DAILY, KEEP_WEEKLY, KEEP_MONTHLY = 7, 4, 6


class BackupError(AppError):
    code = "backup_failed"


@dataclass(frozen=True, slots=True)
class BackupInfo:
    name: str
    created_at: datetime
    size_bytes: int


@dataclass(frozen=True, slots=True)
class BackupResult:
    name: str
    size_bytes: int
    tables: dict[str, int]
    files: int
    pruned: list[str]


@dataclass(frozen=True, slots=True)
class VerifyResult:
    name: str
    ok: bool
    revision: str | None
    tables: dict[str, int]
    problems: list[str]


class BackupService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        database_url: str,
        data_dir: Path,
        data_key: Callable[[], DataKey],
        tools: PgTools,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._url = database_url
        self._data_dir = data_dir
        self._data_key = data_key
        self._tools = tools
        self._now = clock

    @property
    def folder(self) -> Path:
        return self._data_dir / "backups"

    # ----------------------------------------------------------------- create

    def create(self, actor: Actor, *, prune: bool = True) -> BackupResult:
        key = self._key()
        target = self._target()
        dump, tables, revision = self._dump(target)
        files = self._files()
        manifest = {
            "format": 1,
            "created_at": self._now().isoformat(),
            "revision": revision,
            "tables": tables,
            "db_sha256": hashlib.sha256(dump).hexdigest(),
            "files": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
            "key_id": key.key_id,
        }
        payload = _pack(dump, files, manifest)
        sealed = key.seal_bytes(payload, _AAD)
        blob = MAGIC + sealed.key_id.encode() + sealed.nonce + sealed.ciphertext
        self.folder.mkdir(parents=True, exist_ok=True)
        self.folder.chmod(0o700)
        stamp = self._now().strftime("%Y%m%dT%H%M%SZ")
        name = f"jobradar-{stamp}.jrbk"
        if (self.folder / name).exists():
            name = f"jobradar-{stamp}-{secrets.token_hex(2)}.jrbk"
        path = self.folder / name
        tmp = path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(blob)
        tmp.replace(path)
        pruned = self.prune() if prune else []
        with transaction(self._sessions) as session:
            audit.record_any_schema(
                session, actor, "backup.created", "backup", name,
                size=len(blob), pruned=len(pruned),
            )  # fmt: skip
        return BackupResult(name, len(blob), tables, len(files), pruned)

    # ------------------------------------------------------------------ list

    def all(self) -> list[BackupInfo]:
        if not self.folder.is_dir():
            return []
        out = []
        for path in self.folder.iterdir():
            match = _NAME.match(path.name)
            if match and path.is_file():
                at = datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
                out.append(BackupInfo(path.name, at, path.stat().st_size))
        return sorted(out, key=lambda b: (b.created_at, b.name), reverse=True)

    def prune(self) -> list[str]:
        """Keep the newest backup of each of the last 7 days, 4 weeks and 6 months."""
        keep: set[str] = set()
        days: set[str] = set()
        weeks: set[str] = set()
        months: set[str] = set()
        for b in self.all():  # newest first
            day = b.created_at.strftime("%Y-%m-%d")
            iso = b.created_at.isocalendar()
            week = f"{iso[0]}-W{iso[1]:02d}"
            month = b.created_at.strftime("%Y-%m")
            if day not in days and len(days) < KEEP_DAILY:
                days.add(day)
                keep.add(b.name)
            if week not in weeks and len(weeks) < KEEP_WEEKLY:
                weeks.add(week)
                keep.add(b.name)
            if month not in months and len(months) < KEEP_MONTHLY:
                months.add(month)
                keep.add(b.name)
        removed = []
        for b in self.all():
            if b.name not in keep:
                (self.folder / b.name).unlink(missing_ok=True)
                removed.append(b.name)
        return removed

    # ---------------------------------------------------------------- verify

    def verify(self, actor: Actor, name: str | None = None) -> VerifyResult:
        """Open a backup and restore it into a throwaway database to prove it works."""
        backup = self._resolve(name)
        dump, files, manifest = self._open(backup)
        problems: list[str] = []
        if hashlib.sha256(dump).hexdigest() != manifest.get("db_sha256"):
            problems.append("database dump checksum does not match")
        for rel, digest in (manifest.get("files") or {}).items():
            if rel not in files or hashlib.sha256(files[rel]).hexdigest() != digest:
                problems.append(f"file checksum does not match: {rel}")
        scratch = f"jobradar_verify_{uuid.uuid4().hex[:10]}"
        admin = create_engine(_with_db(self._url, "postgres"), isolation_level="AUTOCOMMIT")
        revision: str | None = None
        tables: dict[str, int] = {}
        try:
            with admin.connect() as conn:
                conn.execute(text(f'CREATE DATABASE "{scratch}"'))
            target = self._target().with_database(scratch)
            try:
                self._tools.restore(target, dump, clean=False)
            except PgToolError as exc:
                problems.append(f"restore failed: {exc}")
            else:
                probe = create_engine(_with_db(self._url, scratch))
                try:
                    with probe.connect() as conn:
                        revision = conn.scalar(text("SELECT version_num FROM alembic_version"))
                        tables = _count(conn)
                finally:
                    probe.dispose()
                if revision != manifest.get("revision"):
                    problems.append("schema revision differs from the manifest")
                problems += _count_problems(manifest.get("tables") or {}, tables)
        except Exception as exc:
            problems.append(f"restore test could not run: {type(exc).__name__}")
        finally:
            try:
                with admin.connect() as conn:
                    conn.execute(text(f'DROP DATABASE IF EXISTS "{scratch}" WITH (FORCE)'))
            finally:
                admin.dispose()
        ok = not problems
        with transaction(self._sessions) as session:
            action = "backup.verified" if ok else "backup.verify_failed"
            audit.record_any_schema(
                session, actor, action, "backup", backup.name, problems=len(problems)
            )
        return VerifyResult(backup.name, ok, revision, tables, problems)

    def last_verified(self) -> tuple[str, datetime] | None:
        with self._sessions() as session:
            row = session.execute(
                text("SELECT target_id, at FROM audit_event WHERE action = 'backup.verified' "
                     "ORDER BY at DESC LIMIT 1")
            ).first()  # fmt: skip
        return (str(row[0]), row[1]) if row else None

    def fresh_verified(self, max_age: timedelta = timedelta(hours=24)) -> BackupInfo | None:
        """The newest verified backup if it was taken within ``max_age``, else None.

        ``jobradar db upgrade`` requires one before a v2 migration (DATABASE_MIGRATIONS §1.6).
        """
        last = self.last_verified()
        if last is None:
            return None
        info = next((b for b in self.all() if b.name == last[0]), None)
        if info is None or info.created_at < self._now() - max_age:
            return None
        return info

    def counts_before(self, revision: str | None) -> tuple[str, dict[str, int]] | None:
        """Name and table counts of the newest backup taken at another schema revision
        than ``revision``: the state before the last upgrade (``db verify-v2``)."""
        for info in self.all():
            try:
                _, _, manifest = self._open(info)
            except BackupError:
                continue
            if manifest.get("revision") != revision:
                return info.name, {k: int(v) for k, v in manifest.get("tables", {}).items()}
        return None

    # --------------------------------------------------------------- restore

    def restore(self, actor: Actor, name: str, *, files: bool = True) -> VerifyResult:
        """Replace the database (and owner files) with a backup. Destructive: the CLI asks."""
        backup = self._resolve(name)
        dump, payload_files, manifest = self._open(backup)
        if hashlib.sha256(dump).hexdigest() != manifest.get("db_sha256"):
            raise BackupError("The backup is damaged (checksum mismatch). Nothing was changed.")
        target = self._target()
        try:
            self._tools.restore(target, dump, clean=True)
        except PgToolError as exc:
            raise BackupError(f"Restore failed and was rolled back: {exc}") from None
        if files:
            root = self._data_dir.resolve()
            for rel, data in payload_files.items():
                dest = (root / rel).resolve()
                if not dest.is_relative_to(root) or rel.split("/")[0] not in FILE_DIRS:
                    continue  # never write outside the owner's data folders
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
                dest.chmod(0o600)
        with transaction(self._sessions) as session:
            audit.record_any_schema(session, actor, "backup.restored", "backup", backup.name)
        return VerifyResult(backup.name, True, manifest.get("revision"), self._counts(), [])

    # --------------------------------------------------------------- helpers

    def _key(self) -> DataKey:
        try:
            return self._data_key()
        except DataKeyError as exc:
            raise BackupError(str(exc)) from exc

    def _resolve(self, name: str | None) -> BackupInfo:
        items = self.all()
        if not items:
            raise NotFoundError("No backups yet. Run 'jobradar backup create'.")
        if name is None:
            return items[0]
        if not _NAME.match(name):
            raise ValidationFailedError("Give a backup file name from 'jobradar backup list'.")
        for item in items:
            if item.name == name:
                return item
        raise NotFoundError("No backup with that name.")

    def _open(self, backup: BackupInfo) -> tuple[bytes, dict[str, bytes], dict[str, Any]]:
        blob = (self.folder / backup.name).read_bytes()
        if not blob.startswith(MAGIC) or len(blob) < len(MAGIC) + 8 + 12 + 16:
            raise BackupError("This is not a JobRadar backup file.")
        rest = blob[len(MAGIC) :]
        sealed = Sealed(rest[20:], rest[8:20], rest[:8].decode("ascii", "replace"))
        try:
            payload = self._key().open_bytes(sealed, _AAD)
        except DataKeyError as exc:
            raise BackupError(f"Cannot open the backup: {exc}.") from None
        return _unpack(payload)

    def _files(self) -> dict[str, bytes]:
        out: dict[str, bytes] = {}
        total = 0
        root = self._data_dir.resolve()
        for top in FILE_DIRS:
            base = root / top
            if not base.is_dir():
                continue
            for path in sorted(base.rglob("*")):
                if not path.is_file() or path.is_symlink():
                    continue
                total += path.stat().st_size
                if total > MAX_FILES_BYTES:
                    raise BackupError("Owner files are larger than 512 MB; not backed up.")
                out[path.relative_to(root).as_posix()] = path.read_bytes()
        return out

    def _counts(self) -> dict[str, int]:
        with self._sessions() as session:
            return _count(session.connection())

    def _target(self) -> Target:
        target = Target.from_url(_libpq(self._url))
        try:
            with self._sessions() as session:
                number = session.scalar(text("SHOW server_version_num"))
        except Exception:  # the dump itself will report an unreachable server
            return target
        return target.on_server(int(number) // 10000 if number else None)

    def _dump(self, target: Target) -> tuple[bytes, dict[str, int], str | None]:
        """Dump, row counts and schema revision, all of one moment.

        Searches and mail syncs keep saving rows during a dump. Counting outside its
        snapshot would record rows the dump does not hold, and the restore test would
        then report a good backup as broken.
        """
        with self._sessions() as session:
            conn = session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            snapshot = str(conn.scalar(text("SELECT pg_export_snapshot()")))
            tables = _count(conn)
            value = conn.scalar(text("SELECT version_num FROM alembic_version"))
            try:  # the snapshot lives as long as this transaction
                dump = self._tools.dump(target, snapshot=snapshot, without_rows=CACHE_TABLES)
            except PgToolError as exc:
                raise BackupError(f"Database dump failed: {exc}") from None
        return dump, tables, str(value) if value is not None else None


def _count(conn: Any) -> dict[str, int]:
    out = {}
    for table in COUNT_TABLES:
        exists = conn.scalar(text("SELECT to_regclass(:t)"), {"t": f"public.{table}"})
        if exists:
            out[table] = int(conn.scalar(text(f'SELECT count(*) FROM "{table}"')))  # noqa: S608
    return out


def _count_problems(expected: dict[str, int], found: dict[str, int]) -> list[str]:
    differ = [
        f"{table} {found.get(table, 'missing')} instead of {expected.get(table, 'none')}"
        for table in sorted(expected.keys() | found.keys())
        if expected.get(table) != found.get(table)
    ]
    return [f"row counts differ from the manifest ({', '.join(differ)})"] if differ else []


def _pack(dump: bytes, files: dict[str, bytes], manifest: dict[str, Any]) -> bytes:
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as tar:
        for name, data in (("manifest.json", json.dumps(manifest).encode()), ("db.dump", dump),
                           *((f"files/{k}", v) for k, v in files.items())):  # fmt: skip
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o600
            tar.addfile(info, io.BytesIO(data))
    return gzip.compress(raw.getvalue(), compresslevel=6)


def _unpack(payload: bytes) -> tuple[bytes, dict[str, bytes], dict[str, Any]]:
    try:
        raw = gzip.decompress(payload)
        dump, manifest, files = b"", {}, {}
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r") as tar:
            for member in tar.getmembers():
                if not member.isfile():
                    continue
                handle = tar.extractfile(member)
                data = handle.read() if handle else b""
                if member.name == "db.dump":
                    dump = data
                elif member.name == "manifest.json":
                    manifest = json.loads(data)
                elif member.name.startswith("files/"):
                    files[member.name[len("files/") :]] = data
    except (OSError, tarfile.TarError, ValueError) as exc:
        raise BackupError("The backup could not be read (damaged).") from exc
    if not dump or not manifest:
        raise BackupError("The backup is incomplete.")
    return dump, files, manifest


def _libpq(url: str) -> str:
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


def _with_db(url: str, database: str) -> str:
    return make_url(url).set(database=database).render_as_string(hide_password=False)
