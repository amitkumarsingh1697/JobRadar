#!/usr/bin/env python3
"""Validate the JobRadar v2 documentation set (docs/product-v2).

Checks (all offline, standard library only):
  1. Relative Markdown links resolve to files, and #anchors exist (GitHub slug rules).
  2. ```json code blocks parse (blocks marked ```jsonc or ```text are skipped).
  3. ```mermaid blocks start with a known diagram type and have balanced brackets.
     With --mermaid-js PATH (path to mermaid.min.js) and Playwright installed,
     every block is also parsed by Mermaid itself in a headless browser.
  4. Identifier integrity:
       - every defined id (PRD, US, AT, TC, API, SCR, WF, ADR-V2) is defined once;
       - every referenced id is defined;
       - every PRD requirement has at least one test reference, and its tests exist;
       - every PRD requirement appears in the traceability matrix.
  5. Matrix columns: workflows, screens and modules exist; entities exist in DATA_MODEL.

Exit status 0 when there are no errors. Warnings do not fail the run.
Usage: python3 tools/validate_docs.py [--root docs/product-v2] [--mermaid-js PATH]
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

DIAGRAM_TYPES = (
    "flowchart",
    "graph",
    "sequenceDiagram",
    "erDiagram",
    "stateDiagram-v2",
    "stateDiagram",
    "classDiagram",
    "gantt",
    "journey",
    "pie",
    "mindmap",
    "timeline",
    "quadrantChart",
)
LINK_RE = re.compile(r"(?<!!)\[([^\]]*)\]\(([^)\s]+)\)")
FENCE_RE = re.compile(r"^```([A-Za-z0-9_-]*)\s*$")


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.stats: Counter[str] = Counter()

    def error(self, msg: str) -> None:
        self.errors.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)


# ----------------------------------------------------------------------------- parsing helpers
def split_blocks(text: str) -> tuple[str, list[tuple[str, str, int]]]:
    """Return (text with code blocks blanked, [(lang, body, start_line)])."""
    out_lines, blocks = [], []
    lang, buf, start = None, [], 0
    for i, line in enumerate(text.split("\n"), 1):
        m = FENCE_RE.match(line.strip()) if line.lstrip().startswith("```") else None
        if lang is None and m:
            lang, buf, start = m.group(1) or "", [], i
            out_lines.append("")
        elif lang is not None and line.strip() == "```":
            blocks.append((lang, "\n".join(buf), start))
            lang = None
            out_lines.append("")
        elif lang is not None:
            buf.append(line)
            out_lines.append("")
        else:
            out_lines.append(line)
    return "\n".join(out_lines), blocks


def strip_inline_code(text: str) -> str:
    return re.sub(r"`[^`\n]*`", "", text)


def github_slug(heading: str) -> str:
    h = heading.strip().lower()
    h = re.sub(r"<[^>]+>", "", h)
    h = h.replace("`", "")
    h = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", h)
    out = []
    for ch in h:
        cat = unicodedata.category(ch)
        if ch in " -":
            out.append("-" if ch == " " else ch)
        elif ch == "_" or cat[0] in ("L", "N"):
            out.append(ch)
    return "".join(out)


def anchors_for(text: str) -> set[str]:
    plain, _ = split_blocks(text)
    seen: Counter[str] = Counter()
    anchors = set()
    for line in plain.split("\n"):
        m = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if not m:
            continue
        slug = github_slug(m.group(2))
        anchors.add(slug if seen[slug] == 0 else f"{slug}-{seen[slug]}")
        seen[slug] += 1
    return anchors


# ----------------------------------------------------------------------------- checks
def check_links(files: dict[Path, str], rep: Report) -> None:
    anchor_cache: dict[Path, set[str]] = {}
    for path, text in files.items():
        plain, _ = split_blocks(text)
        for _, target in LINK_RE.findall(strip_inline_code(plain)):
            if re.match(r"^[a-z]+:", target):  # http:, https:, mailto:
                continue
            rep.stats["links"] += 1
            file_part, _, anchor = target.partition("#")
            dest = (path.parent / file_part).resolve() if file_part else path.resolve()
            if not dest.exists():
                rep.error(f"{path}: broken link -> {target}")
                continue
            if not anchor or dest.suffix != ".md":
                continue
            if dest not in anchor_cache:
                anchor_cache[dest] = anchors_for(dest.read_text(encoding="utf-8"))
            if anchor not in anchor_cache[dest]:
                rep.error(f"{path}: missing anchor #{anchor} in {dest.name}")


def check_json(files: dict[Path, str], rep: Report) -> None:
    for path, text in files.items():
        for lang, body, line in split_blocks(text)[1]:
            if lang != "json":
                continue
            rep.stats["json_blocks"] += 1
            try:
                json.loads(body)
            except json.JSONDecodeError as exc:
                rep.error(f"{path}:{line}: invalid JSON ({exc.msg} at line {exc.lineno})")


def mermaid_blocks(files: dict[Path, str]) -> list[tuple[Path, int, str]]:
    return [
        (p, line, body)
        for p, t in files.items()
        for lang, body, line in split_blocks(t)[1]
        if lang == "mermaid"
    ]


def check_mermaid_static(blocks, rep: Report) -> None:
    pairs = {"(": ")", "[": "]", "{": "}"}
    for path, line, body in blocks:
        rep.stats["mermaid_blocks"] += 1
        first = next((ln.strip() for ln in body.split("\n") if ln.strip()), "")
        if not first.startswith(DIAGRAM_TYPES):
            rep.error(f"{path}:{line}: unknown Mermaid diagram type '{first[:30]}'")
        if not first.startswith(("flowchart", "graph")):
            continue  # other grammars use braces as syntax (e.g. erDiagram cardinality)
        stack = []
        cleaned = re.sub(r'"[^"\n]*"', "", body)
        for ch in cleaned:
            if ch in pairs:
                stack.append(pairs[ch])
            elif ch in pairs.values() and (not stack or stack.pop() != ch):
                stack = ["!"]
                break
        if stack:
            rep.error(f"{path}:{line}: unbalanced brackets in Mermaid block")


def check_mermaid_js(blocks, mermaid_js: Path, rep: Report) -> None:
    try:
        from playwright.sync_api import sync_playwright  # type: ignore # noqa: PLC0415
    except ImportError:
        check_mermaid_node(blocks, mermaid_js, rep)
        return
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.set_content("<html><body></body></html>")
        page.add_script_tag(path=str(mermaid_js))
        page.evaluate("mermaid.initialize({startOnLoad:false})")
        for path, line, body in blocks:
            result = page.evaluate(
                "async (src) => { try { await mermaid.parse(src); return null; }"
                " catch (e) { return String(e && e.message || e); } }",
                body,
            )
            rep.stats["mermaid_parsed"] += 1
            if result:
                rep.error(f"{path}:{line}: Mermaid parse error: {result.splitlines()[0][:160]}")
        browser.close()


NODE_SCRIPT = r"""
const { chromium } = require('playwright');
const [blocksPath, mermaidJs] = process.argv.slice(2);
const blocks = JSON.parse(require('fs').readFileSync(blocksPath, 'utf8'));
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.setContent('<html><body></body></html>');
  await page.addScriptTag({ path: mermaidJs });
  await page.evaluate(() => mermaid.initialize({ startOnLoad: false }));
  const out = [];
  for (const b of blocks) {
    out.push(await page.evaluate(async (src) => {
      try { await mermaid.parse(src); return null; } catch (e) { return String(e.message || e); }
    }, b));
  }
  console.log(JSON.stringify(out));
  await browser.close();
})();
"""


def check_mermaid_node(blocks, mermaid_js: Path, rep: Report) -> None:
    """Fallback: parse with Node + Playwright (require('playwright') must resolve)."""
    node = shutil.which("node")
    if not node:
        rep.warn("Neither Python nor Node Playwright available: Mermaid checked statically only")
        return
    with tempfile.TemporaryDirectory() as tmp:
        script, data = Path(tmp, "parse.js"), Path(tmp, "blocks.json")
        script.write_text(NODE_SCRIPT)
        data.write_text(json.dumps([b for _, _, b in blocks]))
        proc = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [node, str(script), str(data), str(mermaid_js.resolve())],
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
    if proc.returncode != 0:
        rep.warn(f"Mermaid parse via Node failed to run: {proc.stderr.strip()[:200]}")
        return
    results = json.loads(proc.stdout.strip().splitlines()[-1])
    for (path, line, _), result in zip(blocks, results, strict=True):
        rep.stats["mermaid_parsed"] += 1
        if result:
            rep.error(f"{path}:{line}: Mermaid parse error: {result.splitlines()[0][:160]}")


def table_first_cells(text: str) -> list[str]:
    cells = []
    for line in split_blocks(text)[0].split("\n"):
        if line.startswith("|") and not re.match(r"^\|\s*-", line):
            cells.append(line.split("|")[1].strip())
    return cells


def defined_ids(root: Path, rep: Report) -> dict[str, set[str]]:
    read = lambda rel: (root / rel).read_text(encoding="utf-8")  # noqa: E731
    defs: dict[str, list[str]] = defaultdict(list)

    def collect(family: str, pattern: str, cells: list[str]) -> None:
        for c in cells:
            m = re.fullmatch(pattern, c.strip("`* "))
            if m:
                defs[family].append(m.group(0))

    collect("PRD", r"PRD-[A-Z]+-\d{3}", table_first_cells(read("01-product/PRD.md")))
    collect("TC", r"TC-[A-Z]+-\d{2}", table_first_cells(read("09-quality/TEST_PLAN.md")))
    collect("US", r"US-\d{3}", table_first_cells(read("11-execution/EPICS_AND_USER_STORIES.md")))
    collect("API", r"API-[A-Z]+-\d{2}", table_first_cells(read("04-api/API_SPECIFICATION.md")))
    collect("SCR", r"SCR-\d{2}", table_first_cells(read("01-product/INFORMATION_ARCHITECTURE.md")))
    collect("WF", r"WF-[A-Z]+", table_first_cells(read("02-architecture/BACKGROUND_WORKFLOWS.md")))
    defs["AT"] = re.findall(r"^### (AT-\d{2})\b", read("09-quality/ACCEPTANCE_CRITERIA.md"), re.M)
    defs["ADR"] = re.findall(
        r"^## (ADR-V2-\d{3})\b", read("02-architecture/ARCHITECTURE_DECISION_RECORDS.md"), re.M
    )
    out = {}
    for fam, ids in defs.items():
        for i, n in Counter(ids).items():
            if n > 1:
                rep.error(f"{fam} id {i} defined {n} times")
        out[fam] = set(ids)
        rep.stats[f"defined_{fam}"] = len(out[fam])
    return out


REF_PATTERNS = {
    "PRD": r"\bPRD-[A-Z]+-\d{3}\b",
    "TC": r"\bTC-[A-Z]+-\d{2}\b",
    "US": r"\bUS-\d{3}\b",
    "AT": r"\bAT-\d{2}\b",
    "API": r"\bAPI-[A-Z]+-\d{2}\b",
    "SCR": r"\bSCR-\d{2}\b",
    "WF": r"\bWF-[A-Z]+\b",
    "ADR": r"\bADR-V2-\d{3}\b",
}


def expand_ranges(text: str) -> str:
    """Expand 'X-01..X-05' and 'X-01..05' style ranges so each member is checked."""

    def rep(m: re.Match[str]) -> str:
        prefix, a, b = m.group(1), m.group(2), m.group(4)
        width = len(a)
        lo, hi = int(a), int(b)
        if hi < lo or hi - lo > 60:
            return m.group(0)
        return ", ".join(f"{prefix}{n:0{width}d}" for n in range(lo, hi + 1))

    return re.sub(
        r"\b((?:TC|API|PRD)-[A-Z]+-|AT-|SCR-|US-)(\d{2,3})(\.\.|…)(?:\1)?(\d{2,3})\b", rep, text
    )


def check_references(files: dict[Path, str], defs: dict[str, set[str]], rep: Report) -> None:
    for path, text in files.items():
        body = expand_ranges(text)
        for fam, pat in REF_PATTERNS.items():
            for ref in set(re.findall(pat, body)):
                rep.stats["references"] += 1
                if ref not in defs.get(fam, set()):
                    rep.error(f"{path}: reference to undefined {fam} id {ref}")


SECTION_REF_RE = re.compile(
    r"\b([A-Z][A-Z0-9_]{2,})(?:\.md)?\]?(?:\([^)]*\))?`?\s+§\s?(\d+(?:\.\d+)?)"
)


def check_section_refs(files: dict[Path, str], rep: Report) -> None:
    """'DOC_NAME §n' must match a heading numbered n in that document ('## 3.', '### 3.2')."""
    by_stem = {p.stem: p for p in files}
    numbered: dict[Path, set[str]] = {}
    for p, t in files.items():
        nums = set()
        for line in split_blocks(t)[0].split("\n"):
            m = re.match(r"^#{1,6}\s+(\d+(?:\.\d+)*)[.\s]", line)
            if m:
                nums.add(m.group(1))
        numbered[p] = nums
    for path, text in files.items():
        for doc, sec in SECTION_REF_RE.findall(split_blocks(text)[0]):
            target = by_stem.get(doc) or (
                path if doc in {"PRD", "TDD"} and path.stem == doc else None
            )
            if doc == "CANONICAL":
                target = by_stem.get("CANONICAL_DEFINITIONS")
            if target is None:
                continue  # not a v2 document name (e.g. a v1 doc or a code symbol)
            rep.stats["section_refs"] += 1
            if sec not in numbered[target]:
                rep.error(f"{path}: '{doc} §{sec}' has no matching numbered heading")


def parse_matrix(root: Path) -> list[dict[str, str]]:
    text = (root / "09-quality/TRACEABILITY_MATRIX.md").read_text(encoding="utf-8")
    rows, header = [], None
    for line in split_blocks(text)[0].split("\n"):
        if not line.startswith("|") or re.match(r"^\|\s*-", line):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells[0] == "Requirement":
            header = cells
            continue
        if header and re.fullmatch(r"PRD-[A-Z]+-\d{3}", cells[0]):
            rows.append(dict(zip(header, cells, strict=False)))
    return rows


def check_traceability(root: Path, defs: dict[str, set[str]], rep: Report) -> None:
    rows = parse_matrix(root)
    in_matrix = {r["Requirement"] for r in rows}
    for rid in sorted(defs["PRD"] - in_matrix):
        rep.error(f"traceability: {rid} missing from TRACEABILITY_MATRIX")
    for rid in sorted(in_matrix - defs["PRD"]):
        rep.error(f"traceability: matrix row {rid} is not a PRD requirement")

    prd_text = (root / "01-product/PRD.md").read_text(encoding="utf-8")
    for line in prd_text.split("\n"):
        m = re.match(r"^\| (PRD-[A-Z]+-\d{3}) \|", line)
        if not m:
            continue
        tests = re.findall(r"\b(?:AT-\d{2}|TC-[A-Z]+-\d{2})\b", line.split("|")[-2])
        if not tests:
            rep.error(f"traceability: {m.group(1)} has no tests")
        rep.stats["requirements_with_tests"] += bool(tests)

    modules_text = (root / "02-architecture/MODULE_DESIGN.md").read_text(encoding="utf-8")
    modules = {c for c in table_first_cells(modules_text)}
    model_text = (root / "03-data/DATA_MODEL.md").read_text(encoding="utf-8")
    owned = re.search(r"## 14\. Ownership summary(.*)", model_text, re.S)
    tables = set(re.findall(r"[a-z_]+", owned.group(1))) if owned else set()
    tables |= set(re.findall(r"^### `([a-z_]+)`", model_text, re.M))
    skip = {"-", "all", "all repositories", "all U tables", "v1 endpoints", ""}
    for r in rows:
        for mod in (m.strip() for m in r.get("Backend modules", "").split(",")):
            if mod not in skip and mod not in modules:
                rep.error(f"traceability: {r['Requirement']} module '{mod}' not in MODULE_DESIGN")
        for ent in (e.strip().strip("`") for e in r.get("Entities", "").split(",")):
            base = ent.split(".")[0].split(" ")[0]
            if ent in skip or base in skip or not base:
                continue
            if base.endswith("_*"):
                if not any(t.startswith(base[:-1]) for t in tables):
                    rep.error(f"traceability: {r['Requirement']} entity group '{ent}' unknown")
            elif base not in tables:
                rep.error(f"traceability: {r['Requirement']} entity '{ent}' not in DATA_MODEL")


# ----------------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--root", default=str(Path(__file__).resolve().parent.parent / "docs/product-v2")
    )
    ap.add_argument("--mermaid-js", help="path to mermaid.min.js for full Mermaid parsing")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    files = {p: p.read_text(encoding="utf-8") for p in sorted(root.rglob("*.md"))}
    rep = Report()
    rep.stats["files"] = len(files)

    check_links(files, rep)
    check_json(files, rep)
    blocks = mermaid_blocks(files)
    check_mermaid_static(blocks, rep)
    if args.mermaid_js:
        check_mermaid_js(blocks, Path(args.mermaid_js), rep)
    defs = defined_ids(root, rep)
    check_references(files, defs, rep)
    check_section_refs(files, rep)
    check_traceability(root, defs, rep)

    rel = lambda s: s.replace(str(root) + "/", "")  # noqa: E731
    for w in rep.warnings:
        print("WARN ", rel(w))
    for e in rep.errors:
        print("ERROR", rel(e))
    print("STATS", json.dumps(dict(sorted(rep.stats.items()))))
    print(
        f"RESULT {'PASS' if not rep.errors else 'FAIL'}: {len(rep.errors)} errors, "
        f"{len(rep.warnings)} warnings"
    )
    return 1 if rep.errors else 0


if __name__ == "__main__":
    sys.exit(main())
