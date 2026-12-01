"""DOCX rendering for resumes and cover letters (python-docx; no template files to trust).

Layout follows the owner's own documents: name and headline on top, contact line, then
summary, skills, experience, projects, certifications and education. India: A4, up to two
pages. US: Letter, one page.
"""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.document import Document as DocxDocument
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor
from docx.text.paragraph import Paragraph

from jobradar.domain.materials import CoverLetterDoc, ResumeDoc

ACCENT = RGBColor(0x1F, 0x3A, 0x5F)
MUTED = RGBColor(0x55, 0x55, 0x55)
PAPER = {"A4": (Mm(210), Mm(297)), "Letter": (Mm(215.9), Mm(279.4))}


def render(doc: ResumeDoc | CoverLetterDoc, path: Path) -> None:
    document = Document()
    width, height = PAPER.get(doc.paper, PAPER["A4"])
    for section in document.sections:
        section.page_width, section.page_height = width, height
        margin = Mm(14) if doc.kind == "resume_in" else Mm(12.7)
        section.left_margin = section.right_margin = margin
        section.top_margin = section.bottom_margin = Mm(12 if doc.kind != "resume_us" else 10)
    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10 if doc.kind == "resume_us" else 10.5)
    normal.paragraph_format.space_after = Pt(1)
    _header(document, doc.contact)
    if isinstance(doc, ResumeDoc):
        _resume(document, doc)
    else:
        _cover(document, doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(path))


def _header(document: DocxDocument, contact: dict[str, object]) -> None:
    name = document.add_paragraph()
    name.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = name.add_run(str(contact.get("name") or "").upper())
    run.bold, run.font.size, run.font.color.rgb = True, Pt(18), ACCENT
    if contact.get("headline"):
        line = document.add_paragraph()
        line.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = line.add_run(str(contact["headline"]))
        r.font.size, r.font.color.rgb = Pt(10.5), MUTED
    info = document.add_paragraph()
    info.alignment = WD_ALIGN_PARAGRAPH.CENTER
    parts = [str(contact[k]) for k in ("location", "phone", "email") if contact.get(k)]
    info.add_run("  |  ".join(parts)).font.size = Pt(9.5)
    links = contact.get("links") or {}
    if isinstance(links, dict):
        for label, url in links.items():
            info.add_run("  |  ").font.size = Pt(9.5)
            _hyperlink(info, str(url), str(label))


def _heading(document: DocxDocument, text: str, *, tight: bool = False) -> None:
    p = document.add_paragraph()
    p.paragraph_format.space_before = Pt(3 if tight else 6)
    p.paragraph_format.space_after = Pt(2)
    run = p.add_run(text.upper())
    run.bold, run.font.size, run.font.color.rgb = True, Pt(11), ACCENT
    _bottom_border(p)


def _bullet(document: DocxDocument, text: str) -> None:
    p = document.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(1)
    p.add_run(text)


def _resume(document: DocxDocument, doc: ResumeDoc) -> None:
    tight = doc.kind == "resume_us"
    _heading(document, "Professional Summary", tight=tight)
    document.add_paragraph(" ".join(s.text for s in doc.summary))
    if doc.skills:
        _heading(document, "Technical Skills", tight=tight)
        for group, items in doc.skills:
            p = document.add_paragraph(style="List Bullet")
            p.add_run(f"{group}: ").bold = True
            p.add_run(", ".join(items))
    _heading(document, "Professional Experience", tight=tight)
    for role in doc.roles:
        head = document.add_paragraph()
        head.paragraph_format.space_before = Pt(4)
        head.add_run(role.employer).bold = True
        if role.client:
            head.add_run(f" | Client: {role.client}")
        if role.location:
            r = head.add_run(f"    {role.location}")
            r.font.color.rgb = MUTED
        for title, dates in role.titles:
            t = document.add_paragraph()
            t.add_run(title).italic = True
            d = t.add_run(f"    {dates}")
            d.font.color.rgb = MUTED
        for line in role.bullets:
            _bullet(document, line.text)
    if doc.projects:
        _heading(document, "Personal Engineering Projects", tight=tight)
        if doc.projects_intro:
            document.add_paragraph(doc.projects_intro)
        for project in doc.projects:
            head = document.add_paragraph()
            head.paragraph_format.space_before = Pt(3)
            head.add_run(project.name).bold = True
            if project.tagline:
                head.add_run(f" | {project.tagline}")
            if project.stack:
                s = document.add_paragraph()
                r = s.add_run(project.stack)
                r.italic, r.font.size, r.font.color.rgb = True, Pt(9), MUTED
            for line in project.bullets:
                _bullet(document, line.text)
    if doc.certifications:
        _heading(document, "Certifications & Recognition", tight=tight)
        for line in doc.certifications:
            _bullet(document, line.text)
    if doc.education:
        _heading(document, "Education", tight=tight)
        for line in doc.education:
            document.add_paragraph(line.text)


def _cover(document: DocxDocument, doc: CoverLetterDoc) -> None:
    document.add_paragraph()
    document.add_paragraph(doc.greeting)
    for heading, sentence in doc.paragraphs:
        if heading:
            # A heading sits on its own line, kept with the paragraph it introduces.
            h = document.add_paragraph()
            h.paragraph_format.space_after = Pt(0)
            h.paragraph_format.keep_with_next = True
            h.add_run(heading).bold = True
        p = document.add_paragraph()
        p.paragraph_format.space_after = Pt(6)
        p.add_run(sentence.text)
    document.add_paragraph(doc.signoff)
    document.add_paragraph(str(doc.contact.get("name") or ""))


def _bottom_border(paragraph: Paragraph) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for key, value in (("w:val", "single"), ("w:sz", "6"), ("w:space", "1"), ("w:color", "1F3A5F")):
        bottom.set(qn(key), value)
    borders.append(bottom)
    p_pr.append(borders)


def _hyperlink(paragraph: Paragraph, url: str, label: str) -> None:
    part = paragraph.part
    rel_id = part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), rel_id)
    run = OxmlElement("w:r")
    props = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "1F3A5F")
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    size = OxmlElement("w:sz")
    size.set(qn("w:val"), "19")
    props.extend([color, underline, size])
    run.append(props)
    text = OxmlElement("w:t")
    text.text = label
    run.append(text)
    link.append(run)
    paragraph._p.append(link)
