"""Career profile (M3.3a, migration 0018b, EB-038; PRD-PROFILE-001..005/007, TC-PRO-*).

* A stored resume fills the profile as ``resume_extracted`` facts with confidence; a
  second application never overwrites what the user entered or confirmed and never
  brings back what the user removed (TC-PRO-04).
* Header edits need the version the user saw; a stale one is 409 (TC-PRO-06).
* Confirm needs a job or total experience and three verified skills; it raises the
  version and keeps a snapshot (history, TC-PRO-05 without the rescore, which is M3.4).
* The personal edition's preference skills become the owner's skills on upgrade.
* Users see only their own profile, also where row-level security is inert.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor
from jobradar.application.career import ProfileIncompleteError, StaleRevisionError
from jobradar.application.errors import ConflictError, NotFoundError, ValidationFailedError
from jobradar.application.upgrade_checks import FAIL, PASS, UpgradeChecks
from jobradar.bootstrap import Services
from jobradar.infrastructure.crypto import init_data_key
from jobradar.infrastructure.db.models import (
    AppUser,
    CandidateExperience,
    CandidateProfileVersion,
    CandidateSkill,
)
from jobradar.infrastructure.db.scope import user_scope
from jobradar.interfaces.api.app import create_app
from tests.fixtures.resumes import golden_set
from tests.integration.test_api import ORIGIN, _headers, _login
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)

pytestmark = pytest.mark.integration
ACTOR = Actor.cli()
GOLDEN = golden_set()
RICH = max((g for g in GOLDEN if g.fmt == "text"), key=lambda g: (len(g.entries), len(g.skills)))


@pytest.fixture
def svc(api_svc: Services) -> Services:  # noqa: F811
    init_data_key(api_svc.settings.data_dir)
    return api_svc


@pytest.fixture
def client(svc: Services) -> Iterator[TestClient]:
    with TestClient(create_app(svc), base_url=ORIGIN) as c:
        _login(c, svc)
        yield c


def _upload(svc: Services, g: Any = RICH) -> str:
    return svc.resumes.upload(ACTOR, g.data, file_name=f"{g.name}.txt").resume.id


def test_profile_from_a_resume(svc: Services) -> None:  # TC-PRO-01, TC-PRO-02
    empty = svc.career.profile()
    assert empty["version"] == 0 and empty["skills"] == [] and empty["status"] == "draft"
    _upload(svc)
    r = svc.career.apply_resume(ACTOR)
    assert r.version == 1 and r.added["skills"] and r.added["experience"]
    p = svc.career.profile()
    slugs = {s["raw_name"] for s in p["skills"]}
    assert len(slugs) == len(r.added["skills"])
    assert all(s["provenance"] == "resume_extracted" and s["confidence"] for s in p["skills"])
    assert all(not s["verified"] for s in p["skills"])
    assert len(p["experience"]) == len([e for e in RICH.entries if e.dated])
    total = p["fields"]["total_experience_months"]
    assert total["provenance"] == "resume_extracted" and total["value"]
    assert abs(total["value"] - RICH.total_months) <= 6
    assert "@" not in str(p)  # no email anywhere in the profile
    # Applying the same resume again changes nothing new.
    again = svc.career.apply_resume(ACTOR)
    assert not again.added


def test_a_better_reading_replaces_the_old_one(
    svc: Services, sessions: sessionmaker[Session]
) -> None:  # M3.4g: a reader fix must not leave duplicates
    rid = _upload(svc)
    svc.career.apply_resume(ACTOR, rid)
    jobs = svc.career.profile()["experience"]
    assert len(jobs) >= 2
    stale, edited = jobs[0], jobs[1]
    with sessions.begin() as s:  # as an older reader would have written them
        s.execute(
            update(CandidateExperience)
            .where(CandidateExperience.id == uuid.UUID(stale["id"]))
            .values(title="Old Reading Engineer   Mumbai", employer_name=None)
        )
        s.execute(update(CandidateExperience)
                  .where(CandidateExperience.id == uuid.UUID(edited["id"]))
                  .values(title="My Own Title", provenance="user_entered"))  # fmt: skip
    r = svc.career.apply_resume(ACTOR, rid)
    assert r.dropped["experience"] == ["Old Reading Engineer   Mumbai"]
    titles = [e["title"] for e in svc.career.profile()["experience"]]
    assert "Old Reading Engineer   Mumbai" not in titles
    assert stale["title"] in titles  # read again, correctly
    assert "My Own Title" in titles  # what the user touched stays


def test_user_facts_win_and_removed_items_stay_removed(svc: Services) -> None:  # TC-PRO-04
    rid = _upload(svc)
    svc.career.apply_resume(ACTOR, rid)
    p = svc.career.profile()
    skill = p["skills"][0]
    job = p["experience"][0]
    svc.career.remove(ACTOR, "skills", skill["id"])
    svc.career.remove(ACTOR, "experience", job["id"])
    v = svc.career.profile()["version"]
    svc.career.update(ACTOR, v, {"headline": "Platform Engineer", "total_experience_months": 99})
    svc.resumes.extract_again(ACTOR, rid)
    r = svc.career.apply_resume(ACTOR, rid)
    assert not r.added and r.kept >= 4
    p = svc.career.profile()
    assert skill["id"] not in {s["id"] for s in p["skills"]}
    assert job["id"] not in {e["id"] for e in p["experience"]}
    assert p["fields"]["headline"] == {
        "value": "Platform Engineer", "provenance": "user_entered", "confidence": None,
        "verified": True,
    }  # fmt: skip
    assert p["fields"]["total_experience_months"]["value"] == 99
    # A removed skill comes back only when the user adds it, then as their own.
    again = svc.career.add_skill(ACTOR, skill["raw_name"], tier="primary", years=3)
    assert again["id"] == skill["id"] and again["provenance"] == "user_entered"
    with pytest.raises(ConflictError):
        svc.career.add_skill(ACTOR, skill["raw_name"])


def test_stale_edit_is_refused(svc: Services) -> None:  # TC-PRO-06
    p = svc.career.update(ACTOR, 0, {"headline": "A"})
    assert p["version"] == 1
    with pytest.raises(StaleRevisionError) as err:
        svc.career.update(ACTOR, 0, {"headline": "B"})
    assert err.value.current == 1
    assert svc.career.profile()["fields"]["headline"]["value"] == "A"
    for bad in ({"seniority_level": "wizard"}, {"total_experience_months": -1},
                {"headline": "x" * 201}, {"nope": 1}):  # fmt: skip
        with pytest.raises(ValidationFailedError):
            svc.career.update(ACTOR, 1, bad)


def test_confirm_needs_jobs_and_three_verified_skills(
    svc: Services, sessions: sessionmaker[Session]
) -> None:  # TC-PRO-05 (version, history)
    with pytest.raises(ProfileIncompleteError, match="Add at least one job"):
        svc.career.confirm(ACTOR)
    _upload(svc)
    svc.career.apply_resume(ACTOR)
    with pytest.raises(ProfileIncompleteError, match="Confirm at least 3 skills"):
        svc.career.confirm(ACTOR)
    done = svc.career.review_skills(ACTOR, confirm_high_confidence=True)
    assert done["confirmed"] >= 3
    before = svc.career.profile()["version"]
    p = svc.career.confirm(ACTOR)
    assert p["status"] == "confirmed" and p["version"] == before + 1
    assert all(e["provenance"] == "user_confirmed" for e in p["experience"])
    assert p["fields"]["total_experience_months"]["provenance"] == "user_confirmed"
    history = svc.career.history()
    assert [h["version"] for h in history] == list(range(p["version"], 0, -1))
    assert history[0]["note"] == "Confirmed"
    assert svc.career.version_snapshot(1)["version"] == 1
    with pytest.raises(NotFoundError):
        svc.career.version_snapshot(999)
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(CandidateProfileVersion)) == p["version"]


def test_review_skills_confirm_and_reject(svc: Services) -> None:
    _upload(svc)
    svc.career.apply_resume(ACTOR)
    a, b, *_ = svc.career.skills()
    done = svc.career.review_skills(ACTOR, confirm=[a["id"]], reject=[b["id"]])
    assert done == {"confirmed": 1, "rejected": 1}
    skills = {s["id"]: s for s in svc.career.skills()}
    assert skills[a["id"]]["provenance"] == "user_confirmed" and b["id"] not in skills
    with pytest.raises(ValidationFailedError):
        svc.career.review_skills(ACTOR, confirm=[a["id"]], reject=[a["id"]])
    with pytest.raises(NotFoundError):
        svc.career.review_skills(ACTOR, confirm=["00000000-0000-0000-0000-000000000000"])


def test_sections_add_edit_remove_and_validation(svc: Services) -> None:  # TC-PRO-03
    job = svc.career.add_entry(ACTOR, "experience", {
        "title": "Backend Engineer", "employer_name": "Acme", "start_month": "2020-03",
        "is_current": True, "team_size": 4,
    })  # fmt: skip
    assert job["start_month"] == "2020-03-01" and job["provenance"] == "user_entered"
    edited = svc.career.edit_entry(ACTOR, "experience", job["id"], {"end_month": "2023-06-15",
                                                                    "is_current": False})  # fmt: skip
    assert edited["end_month"] == "2023-06-01"
    with pytest.raises(ValidationFailedError, match="before the start"):
        svc.career.edit_entry(ACTOR, "experience", job["id"], {"end_month": "2019-01"})
    cert = svc.career.add_entry(ACTOR, "certifications", {
        "name": "CKA", "credential_url": "https://example.com/c/1"})  # fmt: skip
    proj = svc.career.add_entry(ACTOR, "projects", {"name": "Search", "url": "https://x.test"})
    edu = svc.career.add_entry(ACTOR, "education", {"degree": "B.Tech", "end_year": 2015})
    for section, bad in (
        ("certifications", {"name": "X", "credential_url": "javascript:alert(1)"}),
        ("certifications", {"issuer": "nobody"}),  # name required
        ("projects", {"name": "Y", "url": "http://plain.test"}),
        ("experience", {"location": "Pune"}),  # no title or employer
        ("experience", {"title": "T", "team_size": "four"}),
        ("experience", {"title": "T", "is_current": "yes"}),
        ("experience", {"title": "T", "start_month": "March"}),
        ("education", {"degree": "M.Tech", "end_year": 3000}),
        ("education", {"degree": "M.Tech", "unknown": 1}),
    ):
        with pytest.raises(ValidationFailedError):
            svc.career.add_entry(ACTOR, section, bad)
    with pytest.raises(NotFoundError):
        svc.career.add_entry(ACTOR, "hobbies", {"name": "x"})
    p = svc.career.profile()
    assert [len(p[k]) for k in ("experience", "education", "certifications", "projects")] == [
        1, 1, 1, 1]  # fmt: skip
    for section, row in (("certifications", cert), ("projects", proj), ("education", edu)):
        svc.career.remove(ACTOR, section, row["id"])
        with pytest.raises(NotFoundError):
            svc.career.remove(ACTOR, section, row["id"])
    assert svc.career.profile()["education"] == []


def test_preference_skills_become_profile_skills(
    svc: Services, sessions: sessionmaker[Session], migrated: str
) -> None:  # RESUME_INTELLIGENCE §9: matching inputs unchanged on upgrade
    checks = UpgradeChecks(sessions, expected_head=lambda: None, baseline=lambda: None)

    def status() -> str:
        return next(c for c in checks.run() if c.name == "Career profile").result

    assert status() == PASS  # no preference skills yet
    svc.preferences.import_yaml(ACTOR, "profile:\n  skills: [Java, Spring Boot, k8s, Haskell, "
                                "java]\n  core_skills: [Java]\n")  # fmt: skip
    assert status() == FAIL
    assert svc.career.backfill_from_preferences() == 4
    assert svc.career.backfill_from_preferences() == 0  # once only
    assert status() == PASS
    skills = {s["raw_name"]: s for s in svc.career.skills()}
    assert set(skills) == {"Java", "Spring Boot", "Kubernetes", "Haskell"}
    assert skills["Java"]["tier"] == "primary" and skills["Spring Boot"]["tier"] == "secondary"
    assert skills["Haskell"]["skill_id"] is None  # not in the taxonomy: kept as written
    assert all(s["provenance"] == "user_entered" for s in skills.values())


def test_preference_years_become_profile_experience(svc: Services) -> None:  # M3.4e
    assert svc.career.backfill_experience_from_preferences() is None  # no preferences yet
    svc.preferences.import_yaml(ACTOR, "experience:\n  target_years: 7.5\n"
                                "  lower_bound: 6\n  upper_bound: 15\n")  # fmt: skip
    version = svc.career.profile()["version"]
    assert svc.career.backfill_experience_from_preferences() == 90
    p = svc.career.profile()
    assert p["fields"]["total_experience_months"]["value"] == 90
    assert p["fields"]["total_experience_months"]["provenance"] == "user_entered"
    assert p["version"] == version + 1
    assert svc.career.backfill_experience_from_preferences() is None  # once only
    # A value the user set is never overwritten.
    svc.career.update(ACTOR, p["version"], {"total_experience_months": 120})
    assert svc.career.backfill_experience_from_preferences() is None
    assert svc.career.profile()["fields"]["total_experience_months"]["value"] == 120


def test_users_see_only_their_own_profile(svc: Services, sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as s:
        users = [AppUser(email=e, status="active", role="user") for e in ("a@x.test", "b@x.test")]
        s.add_all(users)
        s.flush()
        a, b = str(users[0].id), str(users[1].id)
    with user_scope(a):
        _upload(svc)
        svc.career.apply_resume(ACTOR)
        mine = svc.career.skills()[0]
    with user_scope(b):
        assert svc.career.profile()["skills"] == []
        with pytest.raises(NotFoundError):
            svc.career.apply_resume(ACTOR)  # b has no resume; a's is not b's
        with pytest.raises(NotFoundError):
            svc.career.remove(ACTOR, "skills", mine["id"])
        with pytest.raises(NotFoundError):
            svc.career.edit_skill(ACTOR, mine["id"], tier="primary")
        svc.career.add_skill(ACTOR, mine["raw_name"])  # the same skill is b's own
    with user_scope(a):
        assert mine["id"] in {s["id"] for s in svc.career.skills()}
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(CandidateSkill)) > 1


# ------------------------------------------------------------------------- API


def test_api_profile_flow(client: TestClient, svc: Services) -> None:
    h = _headers(client)
    assert client.get("/api/v1/career/profile").json()["profile"]["version"] == 0
    _upload(svc)
    r = client.post("/api/v1/career/profile/from-resume", json={}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["result"]["added"]["skills"]
    version = r.json()["profile"]["version"]
    r = client.patch("/api/v1/career/profile", json={"headline": "Staff Engineer"},
                     headers={**h, "If-Match": f'"{version}"'})  # fmt: skip
    assert r.status_code == 200 and r.json()["profile"]["version"] == version + 1
    r = client.patch("/api/v1/career/profile", json={"headline": "Other"},
                     headers={**h, "If-Match": f'"{version}"'})  # fmt: skip
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale_revision"
    r = client.patch("/api/v1/career/profile", json={"headline": "x"}, headers=h)
    assert r.status_code == 422  # If-Match is required
    r = client.post("/api/v1/career/skills", json={"name": "Rust", "tier": "primary"}, headers=h)
    assert r.status_code == 201
    sid = r.json()["skill"]["id"]
    assert client.post("/api/v1/career/skills", json={"name": "rust"}, headers=h).status_code == 409
    r = client.patch(f"/api/v1/career/skills/{sid}", json={"years": 2.5}, headers=h)
    assert r.status_code == 200 and r.json()["skill"]["years"] == 2.5
    r = client.post("/api/v1/career/skills/review", json={"confirm_high_confidence": True},
                    headers=h)  # fmt: skip
    assert r.status_code == 200 and r.json()["result"]["confirmed"] >= 2
    assert client.delete(f"/api/v1/career/skills/{sid}", headers=h).status_code == 204
    r = client.post("/api/v1/career/projects", json={"name": "Radar"}, headers=h)
    assert r.status_code == 201
    pid = r.json()["entry"]["id"]
    r = client.patch(f"/api/v1/career/projects/{pid}", json={"description": "x"}, headers=h)
    assert r.status_code == 200
    assert client.delete(f"/api/v1/career/projects/{pid}", headers=h).status_code == 204
    assert client.post("/api/v1/career/hobbies", json={"name": "x"}, headers=h).status_code == 422
    r = client.post("/api/v1/career/profile/confirm", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["profile"]["status"] == "confirmed"
    hist = client.get("/api/v1/career/profile/history").json()["items"]
    assert hist[0]["note"] == "Confirmed"
    snap = client.get(f"/api/v1/career/profile/history/{hist[-1]['version']}")
    assert snap.status_code == 200
    assert client.get("/api/v1/career/profile/history/999").status_code == 404


def test_api_confirm_incomplete_is_422(client: TestClient) -> None:
    r = client.post("/api/v1/career/profile/confirm", headers=_headers(client))
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_failed"


def test_profile_links(client: TestClient, svc: Services) -> None:  # M4.6b
    h = _headers(client)
    version = client.get("/api/v1/career/profile").json()["profile"]["version"]
    body = {"links": [{"url": "https://github.com/someone"},
                      {"label": "Portfolio", "url": "example.dev/work"},
                      {"url": "https://GitHub.com/someone/"}]}  # fmt: skip
    r = client.put("/api/v1/career/profile/links", json=body,
                   headers={**h, "If-Match": f'"{version}"'})  # fmt: skip
    assert r.status_code == 200
    links = r.json()["profile"]["links"]
    assert links == [{"label": "GitHub", "url": "https://github.com/someone"},
                     {"label": "Portfolio", "url": "https://example.dev/work"}]  # fmt: skip
    assert svc.career.profile()["links"] == links
    new = r.json()["profile"]["version"]
    # stale version, bad addresses and too many links are refused; nothing changes
    stale = client.put("/api/v1/career/profile/links", json={"links": []},
                       headers={**h, "If-Match": f'"{version}"'})  # fmt: skip
    assert stale.status_code in (409, 412)
    for bad in ([{"url": "javascript:alert(1)"}], [{"url": "https://me:pw@example.com"}],
                [{"url": "ftp://example.com"}], [{"url": f"https://e.com/{i}"} for i in range(11)]):  # fmt: skip
        r = client.put("/api/v1/career/profile/links", json={"links": bad},
                       headers={**h, "If-Match": f'"{new}"'})  # fmt: skip
        assert r.status_code in (400, 422), bad
    assert svc.career.profile()["links"] == links
    # clearing works
    r = client.put("/api/v1/career/profile/links", json={"links": []},
                   headers={**h, "If-Match": f'"{new}"'})  # fmt: skip
    assert r.status_code == 200 and r.json()["profile"]["links"] == []
