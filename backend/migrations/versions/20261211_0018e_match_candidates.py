"""Candidate selection for new jobs across users (M3.4c; JOB_MATCHING_ENGINE §3)

``match_candidates(job_ids uuid[])`` returns the (user, job) pairs worth evaluating:

* jobs mapped to a role family that a user approved, or to its parent or child;
* where the job is remote, or one of its office countries is an enabled place of the
  user, or the job states no country, or the user has no places yet;
* and the user did not exclude the employer;
* plus jobs with no family mapping, for users with an approved family whose skills
  cover at least half of the job's skills, so unclassified jobs are not lost.

It is ``SECURITY DEFINER`` because the question crosses users: in SaaS the application
connects as a role that row-level security binds to one user per transaction, so a
worker without a user sees no ``candidate_role`` row. The function returns ids only,
never profile or preference contents, and takes nothing but job ids. ``search_path``
is pinned so a caller cannot redirect its table names.

Revision ID: 0018e
Revises: 0018d
Create Date: 2026-12-11 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018e"
down_revision: str | None = "0018d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTION = """
CREATE FUNCTION match_candidates(job_ids uuid[])
RETURNS TABLE (user_id uuid, job_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $fn$
    SELECT DISTINCT cr.user_id, j.id
    FROM job j
    JOIN job_role_mapping jrm ON jrm.job_id = j.id
    JOIN role_family rf ON rf.id = jrm.role_family_id
    JOIN candidate_role cr ON cr.state = 'approved' AND (
            cr.role_family_id = rf.id
         OR cr.role_family_id = rf.parent_id
         OR cr.role_family_id IN (SELECT c.id FROM role_family c WHERE c.parent_id = rf.id))
    JOIN app_user u ON u.id = cr.user_id AND u.status = 'active'
    WHERE j.id = ANY(job_ids)
      AND (j.work_arrangement = 'remote'
           OR NOT EXISTS (SELECT 1 FROM job_location jl
                          WHERE jl.job_id = j.id AND jl.country_code IS NOT NULL)
           OR NOT EXISTS (SELECT 1 FROM user_location_preference p
                          WHERE p.user_id = cr.user_id AND p.enabled)
           OR EXISTS (SELECT 1 FROM user_location_preference p
                      JOIN job_location jl ON jl.country_code = p.country_code
                      WHERE p.user_id = cr.user_id AND p.enabled AND jl.job_id = j.id))
      AND NOT EXISTS (SELECT 1 FROM user_employer_preference e
                      WHERE e.user_id = cr.user_id AND e.employer_id = j.company_id
                        AND e.preference = 'exclude')
    UNION
    SELECT cs.user_id, j.id
    FROM job j
    JOIN job_skill js ON js.job_id = j.id
    JOIN candidate_skill cs ON cs.skill_id = js.skill_id AND NOT cs.removed_by_user
    JOIN app_user u ON u.id = cs.user_id AND u.status = 'active'
    WHERE j.id = ANY(job_ids)
      AND NOT EXISTS (SELECT 1 FROM job_role_mapping m WHERE m.job_id = j.id)
      AND EXISTS (SELECT 1 FROM candidate_role cr
                  WHERE cr.user_id = cs.user_id AND cr.state = 'approved')
      AND NOT EXISTS (SELECT 1 FROM user_employer_preference e
                      WHERE e.user_id = cs.user_id AND e.employer_id = j.company_id
                        AND e.preference = 'exclude')
    GROUP BY cs.user_id, j.id
    HAVING count(DISTINCT js.skill_id) * 2
           >= (SELECT count(*) FROM job_skill x WHERE x.job_id = j.id)
$fn$
"""


def upgrade() -> None:
    # Uses ix_candidate_role_approved (0018b) and ix_job_role_mapping_family_job (0017c).
    op.execute(sa.text(FUNCTION))


def downgrade() -> None:
    op.execute(sa.text("DROP FUNCTION match_candidates(uuid[])"))
