"""Held-out synthetic resume set (M3.5c; `jobradar resume eval --set heldout`). No real
person's data.

The golden set (``golden.py``) was written alongside the reader, so the reader scores
perfectly on it and it cannot show whether an AI model adds anything. This set was
written afterwards with other templates and wording, and **the reader must never be
tuned against it**: if a change to the reader is made because of a miss here, the set
stops being held out and a new one is needed.

What differs from the golden set:

- Skills appear in prose and in the forms people actually write: product names (S3,
  EC2, Lambda), short forms (Postgres DB, TS, Node), version-suffixed names (Java 17,
  Python3), and inside sentences rather than "Built services using X" bullets.
- Experience uses other layouts: labelled fields (Company:/Role:/Duration:), a table-like
  "Role | Company | Period" line, the employer on its own line with dates first, and
  date forms such as "03.2019", "2019/03", "Mar '19" and "Since June 2022".
- Headings differ ("Where I've worked", "Toolbox", "Highlights").

Labels are what a careful human reader would write: the taxonomy skill each phrase
means (with its parents, as the extractor reports them), and every dated job with its
exact title, employer and start month. Some of them the deterministic reader is expected
to miss; that gap is what a provider has to close (AI_PROVIDER_COMPARISON §4).
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from jobradar.domain import taxonomy as tax
from jobradar.infrastructure.resume import golden

TODAY = golden.TODAY
SEED = 7_000

# Phrase as written → taxonomy slugs a human reader would note (parents added later).
PHRASES: dict[str, tuple[str, ...]] = {
    # cloud products named instead of the cloud
    "S3 and EC2": ("aws",), "AWS Lambda": ("aws",), "Lambda functions on AWS": ("aws",),
    "BigQuery on GCP": ("bigquery", "gcp"), "Cloud Run": ("gcp",), "Azure Functions": ("azure",),
    # short and versioned forms
    "Java 17": ("java",), "Python3": ("python",), "Postgres DB": ("postgresql",),
    "TS": ("typescript",), "Node": ("nodejs",), "Spring Boot 3": ("spring_boot",),
    "ReactJS": ("react",), "k8s": ("kubernetes",), "Mongo": ("mongodb",),
    "MS SQL": ("sql_server", "sql"), "Elastic": ("elasticsearch",), "Kafka Streams": ("kafka",),
    "PySpark": ("spark",), "Airflow DAGs": ("airflow",), "dbt models": ("dbt",),
    "Golang": ("go",), "TF modules": ("terraform",), "GitHub Actions": ("ci_cd",),
    "Grafana dashboards": ("observability",), "JUnit 5": ("unit_testing",),
    "Playwright": ("test_automation",), "OpenAI APIs": ("llm_apis",),
    "pgvector": ("vector_db",), "LangGraph": ("langchain",), "Hugging Face models": ("machine_learning",),
    "Next 14": ("nextjs",), "Tailwind": ("html_css",), "RabbitMQ": ("rabbitmq",),
    "Redis caching": ("redis",), "REST endpoints": ("rest_api",), "gRPC services": ("grpc",),
    "Snowflake warehouse": ("snowflake",), "Docker images": ("docker",),
    "1:1s with my reports": ("people_management",), "mentored juniors": ("mentoring",),
    "ML Engineer": ("machine_learning",),  # the job title itself says it
}  # fmt: skip

TRACKS: dict[str, tuple[list[str], list[str]]] = {
    "backend": (["Associate Engineer", "Backend Engineer", "Senior Backend Engineer",
                 "Principal Engineer"],
                ["Java 17", "Spring Boot 3", "Postgres DB", "Kafka Streams", "S3 and EC2",
                 "Redis caching", "REST endpoints", "gRPC services", "k8s", "Docker images",
                 "JUnit 5", "MS SQL", "Elastic"]),
    "genai": (["Developer", "ML Engineer", "Applied AI Engineer", "Lead AI Engineer"],
              ["Python3", "OpenAI APIs", "pgvector", "LangGraph", "Hugging Face models",
               "AWS Lambda", "Docker images", "REST endpoints", "Postgres DB"]),
    "platform": (["Support Engineer", "Platform Engineer", "Senior Platform Engineer",
                  "Platform Lead"],
                 ["Golang", "k8s", "TF modules", "GitHub Actions", "Grafana dashboards",
                  "Lambda functions on AWS", "Azure Functions", "Docker images"]),
    "analytics": (["Analyst", "Analytics Engineer", "Senior Analytics Engineer",
                   "Data Platform Lead"],
                  ["PySpark", "Airflow DAGs", "dbt models", "BigQuery on GCP",
                   "Snowflake warehouse", "Python3", "Cloud Run", "Mongo"]),
    "web": (["Web Developer", "Full Stack Developer", "Senior Full Stack Developer",
             "Engineering Lead"],
            ["TS", "ReactJS", "Next 14", "Node", "Tailwind", "Playwright", "Mongo",
             "RabbitMQ", "Postgres DB"]),
}  # fmt: skip

EMPLOYERS = ["Northwind Traders", "Contoso Retail", "Fabrikam Labs", "Litware Finance",
             "Adatum Health", "Tailspin Mobility", "Proseware", "Woodgrove Analytics",
             "Lucerne Media", "Margie Travel", "Wingtip Logistics", "Fourth Coffee"]  # fmt: skip
FIRST = ["Meera", "Arjun", "Sofia", "Daniel", "Kavya", "Noah", "Elif", "Hiro"]
LAST = ["Menon", "Fischer", "Pillai", "Costa", "Ahmed", "Walsh", "Kaur"]
HEAD = {
    "intro": ["Highlights", "In short", "Overview"],
    "work": ["Where I've worked", "Career", "Roles"],
    "tools": ["Toolbox", "Things I use", "Technologies"],
    "study": ["Studies", "Qualifications"],
}
VERBS = ["Shipped", "Owned", "Rebuilt", "Scaled", "Led the move to", "Introduced"]
NOUNS = ["the billing platform", "a search service", "the partner API", "nightly reports",
         "the mobile backend", "fraud checks"]  # fmt: skip


@dataclass(frozen=True, slots=True)
class Job:
    title: str
    employer: str
    start: tuple[int, int]
    end: tuple[int, int] | None


def _point(p: tuple[int, int] | None, style: int) -> str:
    if p is None:
        return ["Present", "now", "Present", "today"][style]
    y, m = p
    return [f"{m:02d}.{y}", f"{y}/{m:02d}", f"{golden.MONTHS[m - 1]} '{y % 100:02d}",
            f"{golden.LONG[m - 1]} {y}"][style]  # fmt: skip


def _period(j: Job, style: int) -> str:
    if j.end is None and style == 3:
        return f"Since {_point(j.start, style)}"
    return f"{_point(j.start, style)} - {_point(j.end, style)}"


def _jobs(rng: random.Random, titles: list[str]) -> list[Job]:
    n = rng.choice([2, 3, 3, 4])
    at = (TODAY.year - rng.randint(4, 12)) * 12 + rng.randint(0, 11)
    employers = rng.sample(EMPLOYERS, n)
    out: list[Job] = []
    for i in range(n):
        end_at = at + rng.randint(12, 36)
        last = i == n - 1 or end_at >= TODAY.year * 12 + TODAY.month - 3
        end = None if last else (end_at // 12, end_at % 12 + 1)
        out.append(Job(titles[min(i, len(titles) - 1)], employers[i], (at // 12, at % 12 + 1), end))
        if end is None:
            break
        at = end_at + 1
    return out


def _labels(names: set[str], t: tax.Taxonomy) -> set[str]:
    out: set[str] = set()
    for name in names:
        for slug in PHRASES[name]:
            out.add(slug)
            parent = t.skills[slug].parent
            while parent is not None:
                out.add(parent)
                parent = t.skills[parent].parent
    return out


def _resume(seed: int, fmt: str, t: tax.Taxonomy) -> golden.Golden:
    rng = random.Random(seed)
    track = rng.choice(sorted(TRACKS))
    titles, pool = TRACKS[track]
    jobs = _jobs(rng, titles)
    style, layout = rng.randrange(4), rng.randrange(4)
    first, last = rng.choice(FIRST), rng.choice(LAST)
    head = {k: rng.choice(v) for k, v in HEAD.items()}
    used: set[str] = set()
    lines = [
        f"{first} {last}",
        f"Phone {rng.randint(70000, 99999)} {rng.randint(10000, 99999)} · "
        f"{first[0].lower()}{last.lower()}{seed}@example.org · github.com/{first.lower()}{seed}",
        f"{rng.randint(2, 80)} Residency Road, {rng.choice(golden.CITIES)}",
        "",
        head["intro"],
    ]
    intro = rng.sample(pool, 2)
    used |= set(intro)
    lines += [f"I build reliable systems, most recently with {intro[0]} and {intro[1]}.", ""]
    lines.append(head["work"])
    for j in sorted(jobs, key=lambda x: x.start, reverse=True):
        period = _period(j, style)
        if "ML Engineer" in j.title:
            used.add("ML Engineer")
        if layout == 0:
            lines += [f"Company: {j.employer}", f"Role: {j.title}", f"Duration: {period}"]
        elif layout == 1:
            lines += [f"{j.title} | {j.employer} | {period}"]
        elif layout == 2:
            lines += [j.employer, f"{period}  {j.title}"]
        else:
            lines += [f"{period}", f"{j.title}, {j.employer}"]
        for phrase in rng.sample(pool, rng.randint(2, 3)):
            used.add(phrase)
            lines.append(f"{rng.choice(VERBS)} {rng.choice(NOUNS)} with {phrase}.")
        if "Lead" in j.title or "Principal" in j.title:
            extra = rng.choice(["1:1s with my reports", "mentored juniors"])
            used.add(extra)
            lines.append(f"Ran {extra} for a team of {rng.randint(4, 9)}.")
        lines.append("")
    degree = rng.choice(golden.DEGREES)
    lines += [head["study"], f"{degree[1]} ({degree[2]})", ""]
    tools = rng.sample(pool, rng.randint(2, 4))
    used |= set(tools)
    lines += [head["tools"], " / ".join(tools), ""]
    text = "\n".join(lines)
    data = (golden._docx(lines) if fmt == "docx" else golden._pdf(lines)
            if fmt == "pdf" else text.encode("utf-8"))  # fmt: skip
    entries = [golden.Entry(j.title, j.employer, j.start, j.end) for j in jobs]
    return golden.Golden(
        name=f"h{seed - SEED:02d}-{fmt}-{track}",
        fmt=fmt,
        text=text,
        data=data,
        entries=entries,
        total_months=golden._months(list(entries)),
        skills=_labels(used, t),
        degree=degree[0],
        pii=["email", "phone", "address", "link"],
    )


def heldout_set() -> list[golden.Golden]:
    """40 resumes: 24 plain text, 8 Word, 8 PDF."""
    t = tax.load()
    out: list[golden.Golden] = []
    for i in range(40):
        fmt = "text" if i < 24 else "docx" if i < 32 else "pdf"
        out.append(_resume(SEED + i, fmt, t))
    return out
