"""Structured JSON Schema definitions and programmatic evidence verification."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from google.genai import types
import jsonschema

VALID_STATUSES = ("Confirmed", "Unclear", "Missing")

VALID_CATEGORIES = (
    "Goal",
    "User Type",
    "Functional",
    "Non-Functional",
    "Deadline",
    "Budget",
    "Platform",
    "Integration",
    "Content",
    "Security",
    "Accessibility",
)

VALID_RISK_CATEGORIES = ("Schedule", "Scope", "Dependency", "Feasibility", "Security")
VALID_CONFLICT_CATEGORIES = (
    "User Access",
    "Features",
    "Deadlines",
    "Budget",
    "Scope",
    "Platform",
    "Expectations",
)
VALID_CONFLICT_STATUSES = ("Active", "Resolved", "Dismissed")
VALID_PRIORITIES = ("High", "Medium", "Low")
VALID_PHASE_PRIORITIES = ("Must Have", "Should Have", "Pending Clarification")
VALID_ROLES = (
    "Freelance Developer",
    "Small Software / Student Team",
    "Project Manager / Business Analyst",
    "Client / Small Business Owner",
)

# Gemini Structured Output Schema
GEMINI_ANALYSIS_SCHEMA = types.Schema(
    type=types.Type.OBJECT,
    required=[
        "projectTitle",
        "summary",
        "requirements",
        "ambiguities",
        "conflicts",
        "questions",
        "risks",
        "deliverables",
        "phases",
        "brief",
    ],
    properties={
        "projectTitle": types.Schema(
            type=types.Type.STRING,
            description="Concise 3-7 word title describing the requested software or website project.",
        ),
        "summary": types.Schema(
            type=types.Type.STRING,
            description="2-3 sentence neutral summary strictly grounded in what the user stated, noting key gaps.",
        ),
        "requirements": types.Schema(
            type=types.Type.ARRAY,
            description="Candidate project details classified into Confirmed, Unclear, or Missing.",
            items=types.Schema(
                type=types.Type.OBJECT,
                required=[
                    "id",
                    "category",
                    "statement",
                    "status",
                    "sourceQuote",
                    "confidence",
                    "rationale",
                ],
                properties={
                    "id": types.Schema(type=types.Type.STRING),
                    "category": types.Schema(type=types.Type.STRING),
                    "statement": types.Schema(type=types.Type.STRING),
                    "status": types.Schema(type=types.Type.STRING),
                    "sourceQuote": types.Schema(type=types.Type.STRING),
                    "confidence": types.Schema(type=types.Type.INTEGER),
                    "rationale": types.Schema(type=types.Type.STRING),
                },
            ),
        ),
        "ambiguities": types.Schema(
            type=types.Type.ARRAY,
            description="Vague or subjective phrases in the original text lacking measurable criteria.",
            items=types.Schema(
                type=types.Type.OBJECT,
                required=["id", "phrase", "reason", "neededCriteria"],
                properties={
                    "id": types.Schema(type=types.Type.STRING),
                    "phrase": types.Schema(type=types.Type.STRING),
                    "reason": types.Schema(type=types.Type.STRING),
                    "neededCriteria": types.Schema(type=types.Type.STRING),
                },
            ),
        ),
        "conflicts": types.Schema(
            type=types.Type.ARRAY,
            description=(
                "Genuine contradictory or inconsistent requirements across user access, features, "
                "deadlines, budget, scope, platform, or expectations. Return an empty array if no "
                "real contradiction exists."
            ),
            items=types.Schema(
                type=types.Type.OBJECT,
                required=[
                    "id",
                    "category",
                    "description",
                    "supportingStatements",
                    "explanation",
                    "severity",
                    "clarificationQuestion",
                    "possibleResolution",
                ],
                properties={
                    "id": types.Schema(type=types.Type.STRING),
                    "category": types.Schema(type=types.Type.STRING),
                    "description": types.Schema(type=types.Type.STRING),
                    "supportingStatements": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(type=types.Type.STRING),
                        description="Exact verbatim sentences or phrases from the original request that contradict each other.",
                    ),
                    "explanation": types.Schema(type=types.Type.STRING),
                    "severity": types.Schema(type=types.Type.STRING),
                    "clarificationQuestion": types.Schema(type=types.Type.STRING),
                    "possibleResolution": types.Schema(type=types.Type.STRING),
                },
            ),
        ),
        "questions": types.Schema(
            type=types.Type.ARRAY,
            description="Concise, targeted client clarification questions tied to missing or ambiguous details.",
            items=types.Schema(
                type=types.Type.OBJECT,
                required=["id", "question", "targetCategory", "priority", "whyItMatters"],
                properties={
                    "id": types.Schema(type=types.Type.STRING),
                    "question": types.Schema(type=types.Type.STRING),
                    "targetCategory": types.Schema(type=types.Type.STRING),
                    "priority": types.Schema(type=types.Type.STRING),
                    "whyItMatters": types.Schema(type=types.Type.STRING),
                },
            ),
        ),
        "risks": types.Schema(
            type=types.Type.ARRAY,
            description="Potential schedule, scope, dependency, feasibility, or security risks for human review.",
            items=types.Schema(
                type=types.Type.OBJECT,
                required=["id", "category", "severity", "title", "description", "mitigation"],
                properties={
                    "id": types.Schema(type=types.Type.STRING),
                    "category": types.Schema(type=types.Type.STRING),
                    "severity": types.Schema(type=types.Type.STRING),
                    "title": types.Schema(type=types.Type.STRING),
                    "description": types.Schema(type=types.Type.STRING),
                    "mitigation": types.Schema(type=types.Type.STRING),
                },
            ),
        ),
        "deliverables": types.Schema(
            type=types.Type.ARRAY,
            description="Preliminary concrete deliverables checklist derived from the request.",
            items=types.Schema(
                type=types.Type.OBJECT,
                required=["id", "title", "description"],
                properties={
                    "id": types.Schema(type=types.Type.STRING),
                    "title": types.Schema(type=types.Type.STRING),
                    "description": types.Schema(type=types.Type.STRING),
                },
            ),
        ),
        "phases": types.Schema(
            type=types.Type.ARRAY,
            description="Preliminary project phases with tentative durations and task checklists.",
            items=types.Schema(
                type=types.Type.OBJECT,
                required=["id", "name", "tentativeDuration", "priority", "tasks"],
                properties={
                    "id": types.Schema(type=types.Type.STRING),
                    "name": types.Schema(type=types.Type.STRING),
                    "tentativeDuration": types.Schema(type=types.Type.STRING),
                    "priority": types.Schema(type=types.Type.STRING),
                    "tasks": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(
                            type=types.Type.OBJECT,
                            required=[
                                "id",
                                "title",
                                "priority",
                                "tentativeEstimate",
                                "dependsOnClarification",
                            ],
                            properties={
                                "id": types.Schema(type=types.Type.STRING),
                                "title": types.Schema(type=types.Type.STRING),
                                "priority": types.Schema(type=types.Type.STRING),
                                "tentativeEstimate": types.Schema(type=types.Type.STRING),
                                "dependsOnClarification": types.Schema(type=types.Type.BOOLEAN),
                            },
                        ),
                    ),
                },
            ),
        ),
        "brief": types.Schema(
            type=types.Type.OBJECT,
            required=[
                "objectives",
                "targetUsers",
                "inScope",
                "assumptions",
                "exclusions",
                "nextSteps",
            ],
            properties={
                "objectives": types.Schema(
                    type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING)
                ),
                "targetUsers": types.Schema(
                    type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING)
                ),
                "inScope": types.Schema(
                    type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING)
                ),
                "assumptions": types.Schema(
                    type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING)
                ),
                "exclusions": types.Schema(
                    type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING)
                ),
                "nextSteps": types.Schema(
                    type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING)
                ),
            },
        ),
    },
)

GEMINI_REFINE_SCHEMA = types.Schema(
    type=types.Type.OBJECT,
    required=[
        "objectives",
        "targetUsers",
        "inScope",
        "assumptions",
        "exclusions",
        "nextSteps",
    ],
    properties={
        "objectives": types.Schema(
            type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING)
        ),
        "targetUsers": types.Schema(
            type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING)
        ),
        "inScope": types.Schema(
            type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING)
        ),
        "assumptions": types.Schema(
            type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING)
        ),
        "exclusions": types.Schema(
            type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING)
        ),
        "nextSteps": types.Schema(
            type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING)
        ),
    },
)

# Draft-7 JSON Schema for validating stored / exported BriefWise payloads
ANALYSIS_JSON_SCHEMA: dict[str, Any] = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "required": [
        "projectTitle",
        "summary",
        "originalRequest",
        "targetRole",
        "analyzedAt",
        "requirements",
        "ambiguities",
        "conflicts",
        "questions",
        "risks",
        "deliverables",
        "phases",
        "brief",
        "humanReviewed",
        "estimatesApproved",
        "reviewerNotes",
    ],
    "properties": {
        "id": {"type": ["integer", "null"]},
        "projectTitle": {"type": "string", "minLength": 1, "maxLength": 200},
        "summary": {"type": "string", "maxLength": 4000},
        "originalRequest": {"type": "string", "minLength": 1, "maxLength": 12000},
        "targetRole": {"type": "string", "minLength": 1, "maxLength": 120},
        "analyzedAt": {"type": "string", "minLength": 1},
        "humanReviewed": {"type": "boolean"},
        "estimatesApproved": {"type": "boolean"},
        "reviewerNotes": {"type": "string", "maxLength": 4000},
        "requirements": {
            "type": "array",
            "items": {
                "type": "object",
                "required": [
                    "id",
                    "category",
                    "statement",
                    "status",
                    "sourceQuote",
                    "supportingSentence",
                    "confidence",
                    "rationale",
                    "evidenceVerified",
                ],
                "properties": {
                    "id": {"type": "string"},
                    "category": {"type": "string"},
                    "statement": {"type": "string"},
                    "status": {"type": "string", "enum": list(VALID_STATUSES)},
                    "sourceQuote": {"type": "string"},
                    "supportingSentence": {"type": "string"},
                    "confidence": {"type": "integer", "minimum": 0, "maximum": 100},
                    "rationale": {"type": "string"},
                    "evidenceVerified": {"type": "boolean"},
                    "userEdited": {"type": "boolean"},
                },
            },
        },
        "ambiguities": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["id", "phrase", "reason", "neededCriteria"],
                "properties": {
                    "id": {"type": "string"},
                    "phrase": {"type": "string"},
                    "reason": {"type": "string"},
                    "neededCriteria": {"type": "string"},
                },
            },
        },
        "conflicts": {
            "type": "array",
            "items": {
                "type": "object",
                "required": [
                    "id",
                    "category",
                    "description",
                    "supportingStatements",
                    "explanation",
                    "severity",
                    "clarificationQuestion",
                    "possibleResolution",
                    "status",
                ],
                "properties": {
                    "id": {"type": "string"},
                    "category": {"type": "string"},
                    "description": {"type": "string"},
                    "supportingStatements": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "explanation": {"type": "string"},
                    "severity": {"type": "string", "enum": list(VALID_PRIORITIES)},
                    "clarificationQuestion": {"type": "string"},
                    "possibleResolution": {"type": "string"},
                    "status": {"type": "string", "enum": list(VALID_CONFLICT_STATUSES)},
                    "userEdited": {"type": "boolean"},
                },
            },
        },
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["id", "question", "targetCategory", "priority", "whyItMatters"],
                "properties": {
                    "id": {"type": "string"},
                    "question": {"type": "string"},
                    "targetCategory": {"type": "string"},
                    "priority": {"type": "string", "enum": list(VALID_PRIORITIES)},
                    "whyItMatters": {"type": "string"},
                    "clientResponse": {"type": "string"},
                    "resolved": {"type": "boolean"},
                },
            },
        },
        "risks": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["id", "category", "severity", "title", "description", "mitigation"],
                "properties": {
                    "id": {"type": "string"},
                    "category": {"type": "string"},
                    "severity": {"type": "string", "enum": list(VALID_PRIORITIES)},
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "mitigation": {"type": "string"},
                    "acknowledged": {"type": "boolean"},
                },
            },
        },
        "deliverables": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["id", "title", "description", "completed"],
                "properties": {
                    "id": {"type": "string"},
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "completed": {"type": "boolean"},
                },
            },
        },
        "phases": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["id", "name", "tentativeDuration", "priority", "tasks"],
                "properties": {
                    "id": {"type": "string"},
                    "name": {"type": "string"},
                    "tentativeDuration": {"type": "string"},
                    "priority": {"type": "string"},
                    "tasks": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": [
                                "id",
                                "title",
                                "priority",
                                "tentativeEstimate",
                                "dependsOnClarification",
                                "completed",
                            ],
                            "properties": {
                                "id": {"type": "string"},
                                "title": {"type": "string"},
                                "priority": {"type": "string"},
                                "tentativeEstimate": {"type": "string"},
                                "dependsOnClarification": {"type": "boolean"},
                                "completed": {"type": "boolean"},
                            },
                        },
                    },
                },
            },
        },
        "brief": {
            "type": "object",
            "required": [
                "objectives",
                "targetUsers",
                "inScope",
                "assumptions",
                "exclusions",
                "nextSteps",
            ],
            "properties": {
                "objectives": {"type": "array", "items": {"type": "string"}},
                "targetUsers": {"type": "array", "items": {"type": "string"}},
                "inScope": {"type": "array", "items": {"type": "string"}},
                "assumptions": {"type": "array", "items": {"type": "string"}},
                "exclusions": {"type": "array", "items": {"type": "string"}},
                "nextSteps": {"type": "array", "items": {"type": "string"}},
            },
        },
    },
}


def normalize_for_quote_match(text: str) -> str:
    """Normalize quotes and whitespace for deterministic verbatim checks."""
    text = text.lower()
    text = text.replace("“", "'").replace("”", "'").replace('"', "'")
    text = text.replace("‘", "'").replace("’", "'")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def verify_quote_in_source(source_text: str, quote: str) -> bool:
    """Return True iff quote exists verbatim (case/whitespace-normalized) inside source_text."""
    clean_quote = normalize_for_quote_match(quote)
    if len(clean_quote) < 2:
        return False
    clean_source = normalize_for_quote_match(source_text)
    if clean_quote in clean_source:
        return True
    stripped_quote = clean_quote.strip(".,;:!?\"'()[]{}- ")
    return len(stripped_quote) >= 3 and stripped_quote in clean_source


def find_supporting_sentence(source_text: str, quote: str) -> str:
    """Return the full original sentence containing the matched quote, or the quote itself."""
    if not quote or not verify_quote_in_source(source_text, quote):
        return ""
    sentences = re.split(r"(?<=[.!?])\s+|\n+", source_text.strip())
    norm_quote = normalize_for_quote_match(quote).strip(".,;:!?\"'()[]{}- ")
    for sentence in sentences:
        if norm_quote and norm_quote in normalize_for_quote_match(sentence):
            return sentence.strip()
    return quote.strip()


def validate_analysis_payload(data: dict[str, Any]) -> dict[str, Any]:
    """Validate an application payload against ANALYSIS_JSON_SCHEMA."""
    if isinstance(data, dict) and "conflicts" not in data:
        data["conflicts"] = []
    jsonschema.validate(instance=data, schema=ANALYSIS_JSON_SCHEMA)
    return data


def normalize_and_verify_analysis(
    parsed: dict[str, Any], original_request: str, target_role: str
) -> dict[str, Any]:
    """Enforce evidence traceability, normalize enums/defaults, and validate JSON schema."""
    verified_requirements: list[dict[str, Any]] = []
    for idx, raw_req in enumerate(parsed.get("requirements") or []):
        quote = str(raw_req.get("sourceQuote") or "").strip()
        has_verbatim = verify_quote_in_source(original_request, quote)
        status = str(raw_req.get("status") or "Unclear").strip()
        if status not in VALID_STATUSES:
            status = "Unclear"

        rationale = str(raw_req.get("rationale") or "").strip()
        try:
            confidence = max(0, min(100, int(round(float(raw_req.get("confidence", 50))))))
        except (TypeError, ValueError):
            confidence = 50

        # Programmatic evidence enforcement:
        # 1. Missing items must NEVER carry a fabricated source quote.
        if status == "Missing":
            quote = ""
            supporting_sentence = ""
            evidence_verified = False
        else:
            # 2. Confirmed items MUST have an exact verbatim quote in original_request.
            if status == "Confirmed" and not has_verbatim:
                status = "Unclear"
                confidence = min(confidence, 55)
                note = (
                    "Automatically flagged for review: no exact supporting phrase "
                    "matched verbatim in the original client request."
                )
                rationale = f"{rationale} {note}".strip()
            supporting_sentence = find_supporting_sentence(original_request, quote) if has_verbatim else ""
            evidence_verified = has_verbatim
            if not has_verbatim:
                quote = ""

        category = str(raw_req.get("category") or "Functional").strip()
        if category not in VALID_CATEGORIES:
            category = "Functional"

        statement = str(raw_req.get("statement") or "").strip()
        if not statement:
            continue

        verified_requirements.append(
            {
                "id": str(raw_req.get("id") or f"REQ-{len(verified_requirements) + 1:02d}"),
                "category": category,
                "statement": statement,
                "status": status,
                "sourceQuote": quote,
                "supportingSentence": supporting_sentence,
                "confidence": confidence,
                "rationale": rationale,
                "evidenceVerified": evidence_verified,
                "userEdited": False,
            }
        )

    verified_ambiguities: list[dict[str, Any]] = []
    for idx, raw_amb in enumerate(parsed.get("ambiguities") or []):
        phrase = str(raw_amb.get("phrase") or "").strip()
        if phrase and verify_quote_in_source(original_request, phrase):
            verified_ambiguities.append(
                {
                    "id": str(raw_amb.get("id") or f"AMB-{len(verified_ambiguities) + 1:02d}"),
                    "phrase": phrase,
                    "reason": str(raw_amb.get("reason") or "").strip(),
                    "neededCriteria": str(raw_amb.get("neededCriteria") or "").strip(),
                }
            )

    verified_conflicts: list[dict[str, Any]] = []
    for idx, raw_conf in enumerate(parsed.get("conflicts") or []):
        raw_stmts = raw_conf.get("supportingStatements") or []
        verified_stmts: list[str] = []
        for stmt in raw_stmts:
            cleaned_stmt = str(stmt or "").strip()
            if cleaned_stmt and verify_quote_in_source(original_request, cleaned_stmt):
                full_sentence = find_supporting_sentence(original_request, cleaned_stmt) or cleaned_stmt
                if full_sentence not in verified_stmts:
                    verified_stmts.append(full_sentence)

        description = str(raw_conf.get("description") or "").strip()
        explanation = str(raw_conf.get("explanation") or "").strip()
        # Only keep conflicts supported by actual verbatim evidence in the original request
        if not description or not explanation or not verified_stmts:
            continue

        c_cat = str(raw_conf.get("category") or "Scope").strip()
        if c_cat not in VALID_CONFLICT_CATEGORIES:
            c_cat = "Scope"
        c_sev = str(raw_conf.get("severity") or "Medium").strip()
        if c_sev not in VALID_PRIORITIES:
            c_sev = "Medium"

        verified_conflicts.append(
            {
                "id": str(raw_conf.get("id") or f"CONF-{len(verified_conflicts) + 1:02d}"),
                "category": c_cat,
                "description": description,
                "supportingStatements": verified_stmts,
                "explanation": explanation,
                "severity": c_sev,
                "clarificationQuestion": str(raw_conf.get("clarificationQuestion") or "").strip(),
                "possibleResolution": str(raw_conf.get("possibleResolution") or "").strip(),
                "status": "Active",
                "userEdited": False,
            }
        )

    questions: list[dict[str, Any]] = []
    seen_questions: set[str] = set()
    for raw_q in parsed.get("questions") or []:
        q_text = str(raw_q.get("question") or "").strip()
        q_norm = q_text.lower()
        if not q_text or q_norm in seen_questions:
            continue
        seen_questions.add(q_norm)
        priority = str(raw_q.get("priority") or "Medium").strip()
        if priority not in VALID_PRIORITIES:
            priority = "Medium"
        questions.append(
            {
                "id": str(raw_q.get("id") or f"Q-{len(questions) + 1:02d}"),
                "question": q_text,
                "targetCategory": str(raw_q.get("targetCategory") or "Scope").strip(),
                "priority": priority,
                "whyItMatters": str(raw_q.get("whyItMatters") or "").strip(),
                "clientResponse": "",
                "resolved": False,
            }
        )

    risks: list[dict[str, Any]] = []
    for raw_r in parsed.get("risks") or []:
        r_title = str(raw_r.get("title") or "").strip()
        r_desc = str(raw_r.get("description") or "").strip()
        if not r_title or not r_desc:
            continue
        r_cat = str(raw_r.get("category") or "Scope").strip()
        if r_cat not in VALID_RISK_CATEGORIES:
            r_cat = "Scope"
        severity = str(raw_r.get("severity") or "Medium").strip()
        if severity not in VALID_PRIORITIES:
            severity = "Medium"
        risks.append(
            {
                "id": str(raw_r.get("id") or f"RSK-{len(risks) + 1:02d}"),
                "category": r_cat,
                "severity": severity,
                "title": r_title,
                "description": r_desc,
                "mitigation": str(raw_r.get("mitigation") or "").strip(),
                "acknowledged": False,
            }
        )

    deliverables: list[dict[str, Any]] = []
    for idx, raw_d in enumerate(parsed.get("deliverables") or []):
        title = str(raw_d.get("title") or "").strip()
        if title:
            deliverables.append(
                {
                    "id": str(raw_d.get("id") or f"DEL-{idx + 1:02d}"),
                    "title": title,
                    "description": str(raw_d.get("description") or "").strip(),
                    "completed": False,
                }
            )

    phases: list[dict[str, Any]] = []
    for p_idx, raw_p in enumerate(parsed.get("phases") or []):
        duration = str(raw_p.get("tentativeDuration") or "TBD").strip()
        if "tentative" not in duration.lower():
            duration = f"Tentative: {duration}"
        p_priority = str(raw_p.get("priority") or "Pending Clarification").strip()
        if p_priority not in VALID_PHASE_PRIORITIES:
            p_priority = "Pending Clarification"

        tasks: list[dict[str, Any]] = []
        for t_idx, raw_t in enumerate(raw_p.get("tasks") or []):
            t_priority = str(raw_t.get("priority") or "Medium").strip()
            if t_priority not in VALID_PRIORITIES:
                t_priority = "Medium"
            tasks.append(
                {
                    "id": str(raw_t.get("id") or f"T-{p_idx + 1}-{t_idx + 1}"),
                    "title": str(raw_t.get("title") or "").strip(),
                    "priority": t_priority,
                    "tentativeEstimate": str(raw_t.get("tentativeEstimate") or "Tentative").strip(),
                    "dependsOnClarification": bool(raw_t.get("dependsOnClarification", False)),
                    "completed": False,
                }
            )

        phases.append(
            {
                "id": str(raw_p.get("id") or f"PH-{p_idx + 1:02d}"),
                "name": str(raw_p.get("name") or f"Phase {p_idx + 1}").strip(),
                "tentativeDuration": duration,
                "priority": p_priority,
                "tasks": tasks,
            }
        )

    raw_brief = parsed.get("brief") or {}
    brief = {
        "objectives": [str(x).strip() for x in (raw_brief.get("objectives") or []) if str(x).strip()],
        "targetUsers": [str(x).strip() for x in (raw_brief.get("targetUsers") or []) if str(x).strip()],
        "inScope": [str(x).strip() for x in (raw_brief.get("inScope") or []) if str(x).strip()],
        "assumptions": [str(x).strip() for x in (raw_brief.get("assumptions") or []) if str(x).strip()],
        "exclusions": [str(x).strip() for x in (raw_brief.get("exclusions") or []) if str(x).strip()],
        "nextSteps": [str(x).strip() for x in (raw_brief.get("nextSteps") or []) if str(x).strip()],
    }

    role = target_role if target_role in VALID_ROLES else "Freelance Developer"

    result: dict[str, Any] = {
        "id": None,
        "projectTitle": str(parsed.get("projectTitle") or "Untitled Project Brief").strip()[:200],
        "summary": str(parsed.get("summary") or "").strip(),
        "originalRequest": original_request,
        "targetRole": role,
        "analyzedAt": datetime.now(timezone.utc).isoformat(),
        "requirements": verified_requirements,
        "ambiguities": verified_ambiguities,
        "conflicts": verified_conflicts,
        "questions": questions,
        "risks": risks,
        "deliverables": deliverables,
        "phases": phases,
        "brief": brief,
        "humanReviewed": False,
        "estimatesApproved": False,
        "reviewerNotes": "",
    }

    return validate_analysis_payload(result)
