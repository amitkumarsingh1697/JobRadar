# Source fixtures

**All files here are SYNTHETIC.** They were written by hand in Phase 1 to match each
source's *documented* response shape (SOURCE_FEASIBILITY.md), because the build
environment cannot reach the job APIs. They are not captures of live data, and every
run that uses them is stored and displayed as a FIXTURE run.

They include deliberate edge cases: missing required fields, salary `0` meaning "not
disclosed", HTML-escaped descriptions, an RSS title without the "Company: Title" format,
a cross-source duplicate (a Himalayas listing whose apply link is a Greenhouse job), and
a near-duplicate pair for the fuzzy review queue.

After the first live probe from the owner's Mac, field names that were assumed (marked in
each adapter docstring) are checked against real responses, and redacted real captures
are added next to these as `*.live.json` with their capture date.
