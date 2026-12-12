"""ReportLab PDF export generator for BriefWise AI project briefs."""

from __future__ import annotations

import io
import re
from datetime import datetime
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

SLATE_900 = colors.HexColor("#0F172A")
SLATE_700 = colors.HexColor("#334155")
SLATE_500 = colors.HexColor("#64748B")
SLATE_200 = colors.HexColor("#E2E8F0")
SLATE_50 = colors.HexColor("#F8FAFC")
COBALT_700 = colors.HexColor("#1D4ED8")
EMERALD_700 = colors.HexColor("#15803D")
AMBER_700 = colors.HexColor("#B45309")
ROSE_700 = colors.HexColor("#BE123C")

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_LONG_TOKEN_RE = re.compile(r"\S{56,}")


class NumberedCanvas(canvas.Canvas):
    """Canvas subclass that renders accurate Page X of Y footers across pages."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict[str, Any]] = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(total_pages)
            super().showPage()
        super().save()

    def _draw_footer(self, total_pages: int):
        page_num = self._pageNumber
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(SLATE_500)
        self.drawString(
            44,
            24,
            "BriefWise AI  ·  Early Requirements Discovery Assistant (Requires Human Confirmation)",
        )
        self.drawRightString(A4[0] - 44, 24, f"Page {page_num} of {total_pages}")
        self.restoreState()


def _wrap_unbroken_token(match: re.Match[str]) -> str:
    token = match.group(0)
    chunks = [token[i : i + 48] for i in range(0, len(token), 48)]
    return " ".join(chunks)


def _safe(text: Any) -> str:
    """Strip XML control chars, wrap oversized unbroken tokens, and escape for ReportLab Paragraphs."""
    cleaned = _CONTROL_CHAR_RE.sub("", str(text or ""))
    wrapped = _LONG_TOKEN_RE.sub(_wrap_unbroken_token, cleaned)
    return escape(wrapped).replace("\n", "<br/>")


def generate_brief_pdf(data: dict[str, Any]) -> bytes:
    """Generate a multi-page ReportLab PDF document for a BriefWise AI analysis."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=44,
        rightMargin=44,
        topMargin=46,
        bottomMargin=46,
        title=str(data.get("projectTitle") or "BriefWise AI Project Brief"),
        author="BriefWise AI",
    )

    styles = getSampleStyleSheet()
    kicker_style = ParagraphStyle(
        "BWKicker",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8.5,
        textColor=COBALT_700,
        spaceAfter=6,
    )
    title_style = ParagraphStyle(
        "BWTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=19,
        leading=24,
        textColor=SLATE_900,
        spaceAfter=6,
        wordWrap="LTR",
    )
    meta_style = ParagraphStyle(
        "BWMeta",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=12,
        textColor=SLATE_500,
        spaceAfter=10,
        wordWrap="LTR",
    )
    heading_style = ParagraphStyle(
        "BWHeading",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11.5,
        leading=15,
        textColor=SLATE_900,
        spaceBefore=14,
        spaceAfter=4,
        wordWrap="LTR",
    )
    subheading_style = ParagraphStyle(
        "BWSubheading",
        parent=styles["Heading3"],
        fontName="Helvetica-Bold",
        fontSize=9.5,
        leading=13,
        textColor=SLATE_700,
        spaceBefore=8,
        spaceAfter=3,
        wordWrap="LTR",
    )
    body_style = ParagraphStyle(
        "BWBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9.5,
        leading=13.5,
        textColor=SLATE_700,
        spaceAfter=4,
        wordWrap="LTR",
    )
    small_style = ParagraphStyle(
        "BWSmall",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=12,
        textColor=SLATE_500,
        spaceAfter=4,
        wordWrap="LTR",
    )
    quote_style = ParagraphStyle(
        "BWQuote",
        parent=styles["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=8.5,
        leading=12,
        textColor=EMERALD_700,
        leftIndent=10,
        spaceAfter=4,
        wordWrap="LTR",
    )

    story: list[Any] = []

    def add_section_header(text: str):
        story.append(Paragraph(_safe(text), heading_style))
        story.append(HRFlowable(width="100%", thickness=0.75, color=SLATE_200, spaceAfter=8))

    def add_bullets(items: list[str], empty_text: str = "None specified."):
        if not items:
            story.append(Paragraph(_safe(empty_text), small_style))
            return
        for item in items:
            story.append(
                Paragraph(
                    f"&bull;&nbsp;&nbsp;{_safe(item)}",
                    ParagraphStyle(
                        "BWBullet",
                        parent=body_style,
                        leftIndent=12,
                        firstLineIndent=-8,
                        spaceAfter=3,
                    ),
                )
            )

    # Header Block
    story.append(Paragraph("BRIEFWISE AI &middot; EVIDENCE-BACKED PROJECT BRIEF", kicker_style))
    story.append(Paragraph(_safe(data.get("projectTitle") or "Untitled Project Brief"), title_style))

    analyzed_raw = str(data.get("analyzedAt") or "")
    try:
        analyzed_display = datetime.fromisoformat(analyzed_raw.replace("Z", "+00:00")).strftime(
            "%Y-%m-%d %H:%M UTC"
        )
    except ValueError:
        analyzed_display = analyzed_raw or "Current Session"

    reviewed = bool(data.get("humanReviewed"))
    estimates_ok = bool(data.get("estimatesApproved"))
    review_status_text = (
        "Human Reviewed & Approved for Sharing"
        if reviewed
        else "Draft — Pending Human Review & Client Confirmation"
    )
    estimate_status_text = (
        "Tentative Estimates Approved"
        if estimates_ok
        else "Tentative Estimates Unapproved"
    )
    role_text = str(data.get("targetRole") or "Freelance Developer")

    story.append(
        Paragraph(
            f"Perspective: {_safe(role_text)} &nbsp;|&nbsp; Generated: {_safe(analyzed_display)}<br/>"
            f"Review Status: <b>{_safe(review_status_text)}</b> &nbsp;|&nbsp; {_safe(estimate_status_text)}",
            meta_style,
        )
    )

    # Transparency Notice Box
    notice_table = Table(
        [
            [
                Paragraph(
                    "<b>Transparency &amp; Oversight Notice:</b> AI-extracted requirements, model "
                    "confidence percentages, risk prompts, and tentative timeline estimates are discovery "
                    "aids only. &ldquo;Confirmed&rdquo; means supported by verbatim wording in the client "
                    "request, not independently verified as technically or legally complete.",
                    small_style,
                )
            ]
        ],
        colWidths=[doc.width],
    )
    notice_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SLATE_50),
                ("BOX", (0, 0), (-1, -1), 0.75, SLATE_200),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    story.append(notice_table)
    story.append(Spacer(1, 8))

    # 1. Summary & Preserved Original Request
    add_section_header("1. Executive Summary & Preserved Client Request")
    story.append(Paragraph(_safe(data.get("summary") or "No summary provided."), body_style))
    story.append(Paragraph("Preserved Original Client Request (Verbatim):", subheading_style))
    request_box_style = ParagraphStyle(
        "BWRequestBox",
        parent=body_style,
        backColor=SLATE_50,
        borderColor=SLATE_200,
        borderWidth=0.5,
        borderPadding=8,
        spaceAfter=6,
    )
    orig_req_text = str(data.get("originalRequest") or "").strip()
    if orig_req_text:
        # Split long requests into paragraphs so ReportLab paginates gracefully across pages
        paragraphs = [p.strip() for p in orig_req_text.splitlines() if p.strip()] or [orig_req_text]
        for idx, para in enumerate(paragraphs):
            prefix = "&ldquo;" if idx == 0 else ""
            suffix = "&rdquo;" if idx == len(paragraphs) - 1 else ""
            story.append(Paragraph(f"{prefix}{_safe(para)}{suffix}", request_box_style))
    else:
        story.append(Paragraph("No original request recorded.", small_style))

    if str(data.get("reviewerNotes") or "").strip():
        story.append(Spacer(1, 6))
        story.append(
            Paragraph(
                f"<b>Reviewer Notes:</b> {_safe(data.get('reviewerNotes'))}",
                ParagraphStyle("BWNotes", parent=body_style, textColor=COBALT_700),
            )
        )

    # 2. Requirements by Status + Supporting Evidence
    requirements = data.get("requirements") or []
    confirmed = [r for r in requirements if r.get("status") == "Confirmed"]
    unclear = [r for r in requirements if r.get("status") == "Unclear"]
    missing = [r for r in requirements if r.get("status") == "Missing"]

    add_section_header("2. Confirmed Requirements & Supporting Evidence")
    if not confirmed:
        story.append(
            Paragraph(
                "No requirements had direct, unambiguous verbatim support in the client request.",
                small_style,
            )
        )
    else:
        for req in confirmed:
            story.append(
                Paragraph(
                    f"<b>{_safe(req.get('id'))} &middot; {_safe(req.get('category'))}</b> "
                    f"(Model confidence estimate: {int(req.get('confidence', 0))}%)",
                    ParagraphStyle("BWReqH", parent=body_style, textColor=EMERALD_700, spaceAfter=1),
                )
            )
            story.append(Paragraph(_safe(req.get("statement")), body_style))
            quote = str(req.get("sourceQuote") or "").strip()
            sentence = str(req.get("supportingSentence") or "").strip()
            if quote:
                story.append(Paragraph(f"Exact Supporting Quote: &ldquo;{_safe(quote)}&rdquo;", quote_style))
            if sentence and sentence != quote:
                story.append(Paragraph(f"Supporting Sentence: &ldquo;{_safe(sentence)}&rdquo;", small_style))

    add_section_header("3. Unclear Requirements (Needs Clarification)")
    if not unclear:
        story.append(Paragraph("No unclear requirements flagged.", small_style))
    else:
        for req in unclear:
            story.append(
                Paragraph(
                    f"<b>{_safe(req.get('id'))} &middot; {_safe(req.get('category'))}</b> "
                    f"(Model confidence estimate: {int(req.get('confidence', 0))}%)",
                    ParagraphStyle("BWUncH", parent=body_style, textColor=AMBER_700, spaceAfter=1),
                )
            )
            story.append(Paragraph(_safe(req.get("statement")), body_style))
            if str(req.get("sourceQuote") or "").strip():
                story.append(
                    Paragraph(
                        f"Source Phrase: &ldquo;{_safe(req.get('sourceQuote'))}&rdquo; &mdash; {_safe(req.get('rationale'))}",
                        small_style,
                    )
                )
            elif str(req.get("rationale") or "").strip():
                story.append(Paragraph(_safe(req.get("rationale")), small_style))

    add_section_header("4. Missing Information (Not Provided by Client)")
    if not missing:
        story.append(Paragraph("No missing information items recorded.", small_style))
    else:
        for req in missing:
            story.append(
                Paragraph(
                    f"<b>{_safe(req.get('id'))} &middot; {_safe(req.get('category'))}</b> "
                    f"(No fabricated source quote)",
                    ParagraphStyle("BWMisH", parent=body_style, textColor=ROSE_700, spaceAfter=1),
                )
            )
            story.append(Paragraph(_safe(req.get("statement")), body_style))
            if str(req.get("rationale") or "").strip():
                story.append(Paragraph(_safe(req.get("rationale")), small_style))

    # 5. Ambiguities Detected
    ambiguities = data.get("ambiguities") or []
    if ambiguities:
        add_section_header("5. Detected Vague Phrases & Needed Criteria")
        for amb in ambiguities:
            story.append(
                Paragraph(
                    f"<b>&ldquo;{_safe(amb.get('phrase'))}&rdquo;</b> ({_safe(amb.get('id'))}) &mdash; "
                    f"{_safe(amb.get('reason'))} <i>Needed: {_safe(amb.get('neededCriteria'))}</i>",
                    body_style,
                )
            )

    # 6. Requirement Conflicts & Consistency Check
    conflicts = data.get("conflicts") or []
    add_section_header("6. Requirement Conflicts & Consistency Check")
    if not conflicts:
        story.append(
            Paragraph(
                "No contradictory or inconsistent requirements detected in the client request.",
                small_style,
            )
        )
    else:
        for conf in conflicts:
            c_status = str(conf.get("status") or "Active")
            c_sev = str(conf.get("severity") or "Medium")
            sev_color = ROSE_700 if c_sev == "High" else (AMBER_700 if c_sev == "Medium" else SLATE_700)
            story.append(
                Paragraph(
                    f"<b>{_safe(conf.get('id'))} &middot; {_safe(conf.get('category'))} &middot; "
                    f"{_safe(c_sev)} Severity &middot; {_safe(c_status)}</b>",
                    ParagraphStyle("BWConfH", parent=small_style, textColor=sev_color, spaceAfter=2),
                )
            )
            story.append(Paragraph(f"<b>Conflict:</b> {_safe(conf.get('description'))}", body_style))
            for stmt in conf.get("supportingStatements") or []:
                story.append(Paragraph(f"Supporting Statement: &ldquo;{_safe(stmt)}&rdquo;", quote_style))
            story.append(Paragraph(f"<b>Why it contradicts:</b> {_safe(conf.get('explanation'))}", body_style))
            if str(conf.get("clarificationQuestion") or "").strip():
                story.append(
                    Paragraph(
                        f"<b>Clarification Question:</b> {_safe(conf.get('clarificationQuestion'))}",
                        small_style,
                    )
                )
            if str(conf.get("possibleResolution") or "").strip():
                story.append(
                    Paragraph(
                        f"<b>AI Suggestion (Possible Resolution):</b> {_safe(conf.get('possibleResolution'))}",
                        small_style,
                    )
                )
            story.append(Spacer(1, 4))

    # 7. Structured Scope Brief
    brief = data.get("brief") or {}
    add_section_header("7. Structured Project Brief")
    brief_sections = [
        ("Objectives", brief.get("objectives") or []),
        ("Target Users", brief.get("targetUsers") or []),
        ("In-Scope Items", brief.get("inScope") or []),
        ("Unconfirmed Assumptions (Requires Client Sign-Off)", brief.get("assumptions") or []),
        ("Exclusions / Out of Scope", brief.get("exclusions") or []),
        ("Recommended Next Steps", brief.get("nextSteps") or []),
    ]
    for sec_title, sec_items in brief_sections:
        story.append(Paragraph(_safe(sec_title), subheading_style))
        add_bullets([str(x) for x in sec_items])

    # 8. Deliverables Checklist
    add_section_header("8. Deliverables Checklist")
    deliverables = data.get("deliverables") or []
    if not deliverables:
        story.append(Paragraph("No deliverables defined.", small_style))
    else:
        for d in deliverables:
            mark = "[x]" if d.get("completed") else "[ ]"
            desc = f" &mdash; {_safe(d.get('description'))}" if d.get("description") else ""
            story.append(
                Paragraph(
                    f"<b>{_safe(mark)} {_safe(d.get('id'))}: {_safe(d.get('title'))}</b>{desc}",
                    body_style,
                )
            )

    # 9. Client Clarification Questions
    add_section_header("9. Client Clarification Questions")
    questions = data.get("questions") or []
    if not questions:
        story.append(Paragraph("No clarification questions listed.", small_style))
    else:
        for q in questions:
            state = "Resolved" if q.get("resolved") else f"{q.get('priority', 'Medium')} Priority"
            story.append(
                Paragraph(
                    f"<b>{_safe(q.get('id'))} &middot; {_safe(q.get('targetCategory'))} &middot; {_safe(state)}</b>",
                    small_style,
                )
            )
            story.append(Paragraph(_safe(q.get("question")), body_style))
            ans = str(q.get("clientResponse") or "").strip()
            if ans:
                story.append(Paragraph(f"Recorded Client Answer: {_safe(ans)}", quote_style))

    # 10. Potential Project Risks
    add_section_header("10. Potential Project Risks (Prompts for Human Review)")
    risks = data.get("risks") or []
    if not risks:
        story.append(Paragraph("No risks flagged.", small_style))
    else:
        for r in risks:
            ack = " · Reviewed" if r.get("acknowledged") else ""
            story.append(
                Paragraph(
                    f"<b>{_safe(r.get('id'))} &middot; {_safe(r.get('category'))} &middot; "
                    f"{_safe(r.get('severity'))} Severity{_safe(ack)}</b>",
                    small_style,
                )
            )
            story.append(
                Paragraph(
                    f"<b>{_safe(r.get('title'))}:</b> {_safe(r.get('description'))}",
                    body_style,
                )
            )
            story.append(
                Paragraph(f"Suggested Check: {_safe(r.get('mitigation'))}", small_style)
            )

    # 11. Suggested Development Phases
    add_section_header("11. Suggested Development Phases & Task Checklist")
    phases = data.get("phases") or []
    if not phases:
        story.append(Paragraph("No development phases generated.", small_style))
    else:
        for phase in phases:
            story.append(
                Paragraph(
                    f"{_safe(phase.get('name'))} &mdash; {_safe(phase.get('tentativeDuration'))} "
                    f"({_safe(phase.get('priority'))})",
                    subheading_style,
                )
            )
            for task in phase.get("tasks") or []:
                mark = "[x]" if task.get("completed") else "[ ]"
                dep = " · Awaits client clarification" if task.get("dependsOnClarification") else ""
                story.append(
                    Paragraph(
                        f"&nbsp;&nbsp;&nbsp;{_safe(mark)} {_safe(task.get('title'))} "
                        f"({_safe(task.get('priority'))}, {_safe(task.get('tentativeEstimate'))}{_safe(dep)})",
                        body_style,
                    )
                )

    doc.build(story, canvasmaker=NumberedCanvas)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes
