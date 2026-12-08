"""Stored resumes (M3.2b, migration 0018a, EB-030; API-RES-01..08, TC-RES-*).

* An upload is read, encrypted at rest and extracted at once; the same file twice is
  recognised; a rejected file is not stored.
* One primary per user; deleting the primary promotes the newest other resume.
* Limits per user: stored resumes and uploads per 24 hours.
* The API refuses oversized bodies before reading them, maps rejections to 413/415/422,
  and serves the original back only to its owner.
* Two users never see each other's resumes, also where row-level security is inert.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor
from jobradar.application.errors import NotFoundError
from jobradar.application.resumes import (
    Limits,
    QuotaExceededError,
    ResumeRejectedError,
    ResumeService,
)
from jobradar.bootstrap import Services
from jobradar.infrastructure.crypto import init_data_key
from jobradar.infrastructure.db.models import AppUser, AuditEvent, Resume, ResumeExtraction
from jobradar.infrastructure.db.scope import user_scope
from jobradar.interfaces.api.app import create_app
from tests.fixtures.resumes import golden_set
from tests.integration.test_api import ORIGIN, _headers, _login
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)

pytestmark = pytest.mark.integration
ACTOR = Actor.cli()
GOLDEN = golden_set()
TEXT = next(g for g in GOLDEN if g.fmt == "text")
DOCX = next(g for g in GOLDEN if g.fmt == "docx")
PDF = next(g for g in GOLDEN if g.fmt == "pdf")


@pytest.fixture
def svc(api_svc: Services) -> Services:  # noqa: F811
    init_data_key(api_svc.settings.data_dir)
    return api_svc


@pytest.fixture
def client(svc: Services) -> Iterator[TestClient]:
    with TestClient(create_app(svc), base_url=ORIGIN) as c:
        _login(c, svc)
        yield c


def _service(svc: Services, limits: Limits) -> ResumeService:
    return ResumeService(
        svc.resumes._sessions, svc.settings.data_dir, svc.resumes._data_key, limits=limits
    )


def test_upload_stores_encrypted_original_and_extraction(
    svc: Services, sessions: sessionmaker[Session]
) -> None:  # TC-RES-01, TC-RES-07
    up = svc.resumes.upload(ACTOR, DOCX.data, file_name="../../etc/My CV.docx", label=None)
    v = up.resume
    assert not up.duplicate
    assert v.status == "extracted" and v.is_primary and v.has_file
    assert v.file_name == "My CV.docx" and v.label == "My CV"
    assert v.mime_type.endswith("wordprocessingml.document")
    assert v.extraction and v.extraction["experience_entries"] >= 1
    with sessions() as s:
        row = s.get(Resume, uuid.UUID(v.id))
        assert row is not None and row.storage_key
        stored = (svc.settings.data_dir / row.storage_key).read_bytes()
        ext = s.scalar(select(ResumeExtraction).where(ResumeExtraction.resume_id == row.id))
        assert ext is not None and ext.text_ciphertext is not None
    assert stored != DOCX.data and DOCX.data[:200] not in stored  # encrypted at rest
    assert (svc.settings.data_dir / row.storage_key).stat().st_mode & 0o077 == 0
    # The original and the text come back decrypted to their owner.
    view, data = svc.resumes.original(v.id)
    assert data == DOCX.data and view.id == v.id
    assert "@" not in str(svc.resumes.extraction(v.id)["result"])  # personal data left out
    assert svc.resumes.extracted_text(v.id).strip()


def test_same_file_twice_is_recognised(svc: Services) -> None:
    first = svc.resumes.upload(ACTOR, TEXT.data, file_name="a.txt")
    again = svc.resumes.upload(ACTOR, TEXT.data, file_name="b.txt", label="other")
    assert again.duplicate and again.resume.id == first.resume.id
    assert len(svc.resumes.list_resumes()) == 1


def test_rejected_file_is_not_stored(svc: Services, sessions: sessionmaker[Session]) -> None:
    with pytest.raises(ResumeRejectedError) as err:
        svc.resumes.upload(ACTOR, b"\x89PNG\r\n\x1a\n" + b"0" * 500, file_name="x.png")
    assert err.value.reason == "bad_type"
    with pytest.raises(ResumeRejectedError) as err:
        svc.resumes.upload(ACTOR, b"too short", file_name="x.txt")
    assert err.value.reason == "no_text"
    assert svc.resumes.list_resumes() == []
    assert not (svc.settings.data_dir / "resumes").exists() or not any(
        (svc.settings.data_dir / "resumes").rglob("*.bin")
    )
    with sessions() as s:
        actions = s.scalars(
            select(AuditEvent.action).where(AuditEvent.action.like("resume.%"))
        ).all()
        assert actions == ["resume.rejected", "resume.rejected"]
        details = s.scalars(select(AuditEvent.details)).all()
        assert all("x.png" not in str(d) for d in details)  # no file names in the audit


def test_primary_moves_and_delete_promotes_the_newest(svc: Services) -> None:
    a = svc.resumes.upload(ACTOR, TEXT.data, file_name="a.txt").resume
    b = svc.resumes.upload(ACTOR, DOCX.data, file_name="b.docx").resume
    c = svc.resumes.upload(ACTOR, PDF.data, file_name="c.pdf", make_primary=True).resume
    assert a.is_primary and not b.is_primary and c.is_primary
    listed = svc.resumes.list_resumes()
    assert [r.is_primary for r in listed].count(True) == 1 and listed[0].id == c.id
    assert listed[0].page_count and listed[0].mime_type == "application/pdf"
    svc.resumes.set_primary(ACTOR, b.id)
    assert {r.id for r in svc.resumes.list_resumes() if r.is_primary} == {b.id}
    path = svc.settings.data_dir / "resumes"
    files_before = len(list(path.rglob("*.bin")))
    svc.resumes.delete(ACTOR, b.id)
    assert len(list(path.rglob("*.bin"))) == files_before - 1
    left = svc.resumes.list_resumes()
    assert {r.id for r in left} == {a.id, c.id}
    assert [r.id for r in left if r.is_primary] == [c.id]  # the newest other one
    with pytest.raises(NotFoundError):
        svc.resumes.get(b.id)
    with pytest.raises(NotFoundError):
        svc.resumes.get("not-a-uuid")


def test_extract_again_replaces_the_current_version(svc: Services) -> None:
    v = svc.resumes.upload(ACTOR, TEXT.data, file_name="a.txt").resume
    first = svc.resumes.extraction(v.id)
    again = svc.resumes.extract_again(ACTOR, v.id)
    assert again.status == "extracted"
    second = svc.resumes.extraction(v.id)
    assert second["result"] == first["result"]
    assert second["created_at"] >= first["created_at"]


def test_limits_on_stored_resumes_and_daily_uploads(svc: Services) -> None:  # TC-RES-09
    small = _service(svc, Limits(stored=2, uploads_per_day=3))
    small.upload(ACTOR, GOLDEN[0].data, file_name="1.txt")
    small.upload(ACTOR, GOLDEN[1].data, file_name="2.txt")
    with pytest.raises(QuotaExceededError, match="keep 2"):
        small.upload(ACTOR, GOLDEN[2].data, file_name="3.txt")
    first = small.list_resumes()[-1]
    small.delete(ACTOR, first.id)
    small.upload(ACTOR, GOLDEN[3].data, file_name="4.txt")  # third upload today
    with pytest.raises(QuotaExceededError, match="a day"):
        small.upload(ACTOR, GOLDEN[4].data, file_name="5.txt")


def test_users_see_only_their_own_resumes(
    svc: Services, sessions: sessionmaker[Session]
) -> None:  # TC-ISO-02 for resumes, on a connection where RLS is inert
    with sessions.begin() as s:
        users = [AppUser(email=e, status="active", role="user") for e in ("a@x.test", "b@x.test")]
        s.add_all(users)
        s.flush()
        a, b = str(users[0].id), str(users[1].id)
    with user_scope(a):
        mine = svc.resumes.upload(ACTOR, TEXT.data, file_name="a.txt").resume
    with user_scope(b):
        # The same file is a new resume for another user, and b's first one is primary.
        theirs = svc.resumes.upload(ACTOR, TEXT.data, file_name="b.txt")
        assert not theirs.duplicate and theirs.resume.is_primary
        assert [r.id for r in svc.resumes.list_resumes()] == [theirs.resume.id]
        for call in (svc.resumes.get, svc.resumes.extraction, svc.resumes.original):
            with pytest.raises(NotFoundError):
                call(mine.id)
        with pytest.raises(NotFoundError):
            svc.resumes.delete(ACTOR, mine.id)
        with pytest.raises(NotFoundError):
            svc.resumes.set_primary(ACTOR, mine.id)
    with user_scope(a):
        assert [r.id for r in svc.resumes.list_resumes()] == [mine.id]


# ------------------------------------------------------------------------- API


def _upload(client: TestClient, data: bytes, name: str, **form: str) -> object:
    return client.post(
        "/api/v1/resumes",
        files={"file": (name, data, "application/octet-stream")},
        data=form,
        headers=_headers(client),
    )


def test_api_upload_list_extraction_file_and_delete(client: TestClient) -> None:
    r = _upload(client, PDF.data, "cv.pdf", label="Backend 2027")
    assert r.status_code == 201, r.text
    body = r.json()
    rid = body["resume"]["id"]
    assert body["resume"]["label"] == "Backend 2027" and body["resume"]["is_primary"]
    assert body["duplicate"] is False
    assert client.get("/api/v1/resumes").json()["items"][0]["id"] == rid
    assert client.get(f"/api/v1/resumes/{rid}").json()["resume"]["status"] == "extracted"
    ext = client.get(f"/api/v1/resumes/{rid}/extraction").json()
    assert ext["extractor_version"] and ext["result"]["experience"]
    f = client.get(f"/api/v1/resumes/{rid}/file")
    assert f.status_code == 200 and f.content == PDF.data
    assert f.headers["content-type"] == "application/pdf"
    assert f.headers["content-disposition"] == 'attachment; filename="Backend-2027.pdf"'
    assert f.headers["cache-control"] == "no-store"
    r = client.post(f"/api/v1/resumes/{rid}/extract", headers=_headers(client))
    assert r.status_code == 200 and r.json()["resume"]["status"] == "extracted"
    r = client.post(f"/api/v1/resumes/{rid}/primary", headers=_headers(client))
    assert r.status_code == 200
    r = client.delete(f"/api/v1/resumes/{rid}", headers=_headers(client))
    assert r.status_code == 204
    assert client.get(f"/api/v1/resumes/{rid}").status_code == 404
    assert client.get("/api/v1/resumes").json()["items"] == []


def test_api_rejections(client: TestClient) -> None:  # TC-RES-02..04
    r = _upload(client, b"\x89PNG\r\n\x1a\n" + b"\xff" * 400, "x.png")
    assert r.status_code == 415 and r.json()["error"]["code"] == "unsupported_media_type"
    r = _upload(client, b"short text", "x.txt")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "resume_rejected"
    assert r.json()["error"]["details"] == [{"reason": "no_text"}]
    big = b"a" * (5 * 1024 * 1024 + 1)
    r = _upload(client, big, "big.txt")
    assert r.status_code == 413 and r.json()["error"]["code"] == "file_too_large"
    r = client.post(
        "/api/v1/resumes",
        content=b"x" * 10,
        headers={**_headers(client), "Content-Length": str(7 * 1024 * 1024),
                 "Content-Type": "multipart/form-data; boundary=x"},
    )  # fmt: skip
    assert r.status_code == 413
    r = client.get("/api/v1/resumes/00000000-0000-0000-0000-000000000000")
    assert r.status_code == 404


def test_api_needs_sign_in_and_csrf(svc: Services) -> None:
    with TestClient(create_app(svc), base_url=ORIGIN) as anon:
        assert anon.get("/api/v1/resumes").status_code == 401
        r = anon.post(
            "/api/v1/resumes", files={"file": ("a.txt", TEXT.data, "text/plain")},
            headers={"Origin": ORIGIN},
        )  # fmt: skip
        assert r.status_code == 403  # CSRF first
