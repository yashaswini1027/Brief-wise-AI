"""Gemini API integration service for BriefWise AI."""

from __future__ import annotations

import json
import os
import time
from typing import Any

from google import genai
from google.genai import types
import jsonschema

from schema import (
    GEMINI_ANALYSIS_SCHEMA,
    GEMINI_REFINE_SCHEMA,
    VALID_ROLES,
    normalize_and_verify_analysis,
)

MODEL_NAME = "gemini-4-hydrogen"
FALLBACK_MODEL_NAME = "gemini-3.5-flash-lite"
REQUEST_TIMEOUT_MS = 25000


class ValidationError(ValueError):
    """Raised when user input fails validation."""


class AIServiceError(RuntimeError):
    """Raised when the Gemini API call or structured JSON parsing fails."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def _get_client() -> genai.Client:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise AIServiceError(
            "GEMINI_API_KEY is not configured in environment variables.",
            status_code=500,
        )
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=REQUEST_TIMEOUT_MS,
            headers={"User-Agent": "aistudio-build"},
        ),
    )


def _classify_gemini_error(err: Exception) -> tuple[str, int, bool, bool]:
    """Return (user_message, http_status, should_retry_same_model, should_try_fallback)."""
    raw = str(err)
    upper = raw.upper()
    err_type = type(err).__name__.upper()
    err_code = getattr(err, "code", None)
    err_status = str(getattr(err, "status", "") or "").upper()
    combined_upper = f"{upper} {err_status}"

    # Permanent authentication / key / permission errors — never retry
    if (
        err_code in (401, 403)
        or "API_KEY_INVALID" in combined_upper
        or "PERMISSION_DENIED" in combined_upper
        or "UNAUTHENTICATED" in combined_upper
        or "401" in combined_upper
        or "403" in combined_upper
    ):
        return (
            "Gemini API authentication failed. Please verify your GEMINI_API_KEY configuration.",
            502,
            False,
            False,
        )

    # Permanent bad-request / validation errors — never retry
    if (
        err_code == 400
        or "INVALID_ARGUMENT" in combined_upper
        or "400 BAD REQUEST" in combined_upper
    ):
        return (
            "The AI request was rejected as invalid input. Please review your text and try again.",
            400,
            False,
            False,
        )

    # Unsupported / not-found model — switch to fallback model immediately
    if (
        err_code == 404
        or "NOT_FOUND" in combined_upper
        or "404" in combined_upper
        or "NOT SUPPORTED" in combined_upper
        or "UNSUPPORTED" in combined_upper
    ):
        return (
            "The requested Gemini model is unavailable or unsupported for this request.",
            502,
            False,
            True,
        )

    # Timeout errors — retry with backoff, then fallback
    if (
        isinstance(err, TimeoutError)
        or err_code == 504
        or "TIMEOUT" in err_type
        or "TIMEOUT" in combined_upper
        or "TIMED OUT" in combined_upper
        or "DEADLINE_EXCEEDED" in combined_upper
        or "504" in combined_upper
    ):
        return (
            "The Gemini API request timed out. Please try again in a moment.",
            504,
            True,
            True,
        )

    # Quota exhaustion / rate limits (429) — brief exponential backoff, then fallback
    if (
        err_code == 429
        or "429" in combined_upper
        or "RESOURCE_EXHAUSTED" in combined_upper
        or "QUOTA" in combined_upper
    ):
        return (
            "Gemini API quota or rate limit reached (429). Please wait a moment and try again.",
            429,
            True,
            True,
        )

    # Service unavailable / high demand (503) — retry with backoff, then fallback
    if err_code == 503 or "503" in combined_upper or "UNAVAILABLE" in combined_upper:
        return (
            "The Gemini service is temporarily experiencing high demand (503). Please try again shortly.",
            503,
            True,
            True,
        )

    # Network / connection / DNS failures — retry with backoff, then fallback
    if (
        isinstance(err, (ConnectionError, OSError))
        or "CONNECT" in err_type
        or "NETWORK" in err_type
        or "CONNECTION" in combined_upper
        or "NAME OR SERVICE NOT KNOWN" in combined_upper
        or "TEMPORARY FAILURE IN NAME RESOLUTION" in combined_upper
        or "REMOTEPROTOCOLERROR" in err_type
    ):
        return (
            "Network error while contacting Gemini API. Please try again shortly.",
            503,
            True,
            True,
        )

    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict) and isinstance(parsed.get("error"), dict):
            msg = parsed["error"].get("message")
            if msg:
                return str(msg), 502, False, False
    except (json.JSONDecodeError, TypeError):
        pass

    return "Unable to complete AI analysis due to an upstream Gemini API error. Please try again.", 502, False, False


def _strip_json_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


def _generate_with_resilience(
    client: genai.Client,
    contents: str,
    config: types.GenerateContentConfig,
):
    models_to_try = [MODEL_NAME, FALLBACK_MODEL_NAME]
    last_message = "Unexpected error communicating with Gemini API."
    last_status = 502

    for model_idx, model in enumerate(models_to_try):
        max_attempts = 2
        for attempt in range(1, max_attempts + 1):
            try:
                return client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=config,
                )
            except Exception as exc:  # noqa: BLE001
                msg, status, should_retry, should_fallback = _classify_gemini_error(exc)
                if model_idx == 1 and status == 502 and should_fallback:
                    msg = (
                        "Both the primary and fallback Gemini models are unavailable or "
                        "unsupported for this request. Please verify model access or try again later."
                    )
                last_message = msg
                last_status = status

                # Never retry permanent client/auth/validation errors
                if not should_retry and not should_fallback:
                    raise AIServiceError(msg, status_code=status) from exc

                # Immediate fallback on unsupported/not-found errors
                if model_idx == 0 and should_fallback and not should_retry:
                    break

                if not should_retry:
                    break

                if attempt < max_attempts:
                    backoff = min(4.0, 1.0 * (2 ** (attempt - 1)))
                    time.sleep(backoff)

        if model_idx == 0:
            continue

    raise AIServiceError(last_message, status_code=last_status)


def analyze_client_request(request_text: str, role: str) -> dict[str, Any]:
    """Analyze a raw client project request using Gemini API and verify evidence."""
    cleaned_text = (request_text or "").strip()
    if len(cleaned_text) < 10:
        raise ValidationError("Please enter a project description of at least 10 characters.")
    if len(cleaned_text) > 12000:
        raise ValidationError("Project description exceeds the 12,000-character limit.")

    selected_role = role if role in VALID_ROLES else "Freelance Developer"
    client = _get_client()

    system_instruction = f"""You are BriefWise AI, an Intelligent Project Requirement Analyzer built for early software discovery and planning.
Convert informal, incomplete, or ambiguous client requests into an evidence-backed, editable project brief without inventing unstated facts.

CRITICAL EVIDENCE & CLASSIFICATION RULES:
1. Classify every extracted item into exactly one status: "Confirmed", "Unclear", or "Missing".
2. "Confirmed" ONLY means the detail is explicitly and unambiguously stated in the user's wording. You MUST copy an exact verbatim substring from the client request into "sourceQuote". Never mark an AI guess, inference, or assumption as "Confirmed".
3. "Unclear" means something was mentioned vaguely or subjectively (e.g. "modern", "fast", "quickly", "user-friendly", "secure", "clean", "scalable") without measurable criteria. Put the exact phrase in "sourceQuote" and explain what measurable detail is missing.
4. "Missing" means essential dimensions (such as target users, budget, concrete launch deadline, hosting/platform, security/auth, accessibility, content ownership, or integrations) were NOT provided in the request. Leave "sourceQuote" strictly as "" for Missing items.
5. "confidence" is an integer 0-100 representing your model estimate (not a guarantee of correctness).
6. Ambiguity Detector: Extract every vague phrase present in the text into "ambiguities" using the exact verbatim "phrase".
7. Requirement Conflict & Consistency Detector ("conflicts"):
   - Carefully compare all extracted project details for genuine contradictions or inconsistencies involving User Access, Features, Deadlines, Budget, Scope, Platform, or Expectations (for example: requiring zero authentication vs. private role-based dashboards; expecting zero internet/offline-only operation vs. real-time multi-user sync; demanding a large enterprise feature set within an impossibly small budget or 2-day deadline; requiring web-only vs. native iOS/Android hardware access).
   - For EVERY conflict, include the exact verbatim sentences/phrases from the client request in "supportingStatements", a clear "description", an "explanation" of why they may contradict, a "severity" ("Low", "Medium", or "High"), a specific "clarificationQuestion" for the client, and a "possibleResolution" framed as a suggestion.
   - CRITICAL: Do NOT invent conflicts where none exist. Ambiguous or subjective wording alone (such as "fast", "modern", "user-friendly", "secure", or missing budget/deadline details) is NOT a contradiction—classify those under "ambiguities" and "Unclear"/"Missing" requirements, and return an empty array [] for "conflicts". Only report a conflict when two stated requirements or constraints directly oppose or contradict each other.
8. Client Question Generator: Generate 5-9 concise, non-repetitive, project-specific clarification questions directly tied to THIS request's missing details, ambiguities, or conflicts. Never ask generic filler questions whose answer is already stated in the request. Explain concretely in "whyItMatters" how the answer changes scope, architecture, or schedule.
9. Risk Detector: Highlight 3-6 practical risks across Schedule, Scope, Dependency, Feasibility, or Security as prompts for human review, not definitive predictions.
10. Deliverables Checklist: Generate 4-7 practical, concrete, realistic MVP deliverables grounded directly in the request.
11. Project Planner: Suggest 3-4 practical phases with tentative durations (prefixed with "Tentative:") and task checklists. Mark tasks blocked on client answers with dependsOnClarification: true.
12. Editable Brief: Draft concise arrays for objectives, targetUsers, inScope, assumptions (explicitly unconfirmed), exclusions (sensible scope boundaries), and nextSteps.
13. Perspective: Tailor emphasis for "{selected_role}" while staying strictly faithful to the source text."""

    prompt = f"""Analyze the following client project request and return structured JSON matching the schema.

Client Project Request:
\"\"\"
{cleaned_text}
\"\"\""""

    response = _generate_with_resilience(
        client,
        prompt,
        types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            response_schema=GEMINI_ANALYSIS_SCHEMA,
        ),
    )

    raw_text = _strip_json_fences(response.text or "")
    if not raw_text:
        raise AIServiceError("The Gemini API returned an empty response. Please try again.", status_code=502)

    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise AIServiceError("The AI model returned malformed JSON. Please try again.", status_code=502) from exc

    if not isinstance(parsed, dict):
        raise AIServiceError("Unexpected structured response format from AI model.", status_code=502)

    try:
        verified = normalize_and_verify_analysis(parsed, cleaned_text, selected_role)
    except jsonschema.ValidationError as exc:
        raise AIServiceError(f"AI output failed schema validation: {exc.message}", status_code=502) from exc

    if not verified.get("summary") or not verified.get("requirements") or not verified.get("questions"):
        raise AIServiceError(
            "The AI model returned an incomplete analysis without required sections. Please try again.",
            status_code=502,
        )

    return verified


def refine_brief_with_answers(
    original_request: str,
    resolved_questions: list[dict[str, Any]],
    current_brief: dict[str, Any],
) -> dict[str, list[str]]:
    """Update the editable brief sections using recorded client answers."""
    clean_req = (original_request or "").strip()
    if len(clean_req) < 10 or len(clean_req) > 12000:
        raise ValidationError("Original client request must be between 10 and 12,000 characters.")

    if not isinstance(resolved_questions, list) or len(resolved_questions) == 0:
        raise ValidationError("Provide at least one answered clarification question to update the brief.")
    if len(resolved_questions) > 30:
        raise ValidationError("Too many clarification answers submitted at once (max 30).")

    sanitized_answers: list[dict[str, str]] = []
    for item in resolved_questions:
        if not isinstance(item, dict):
            continue
        q_txt = str(item.get("question") or "").strip()[:500]
        a_txt = str(item.get("clientResponse") or "").strip()[:2000]
        cat_txt = str(item.get("targetCategory") or "Scope").strip()[:80]
        if q_txt and a_txt:
            sanitized_answers.append(
                {
                    "question": q_txt,
                    "targetCategory": cat_txt,
                    "clientResponse": a_txt,
                }
            )

    if not sanitized_answers:
        raise ValidationError("Provide at least one non-empty client answer to update the brief.")

    client = _get_client()

    prompt = f"""Original Client Request:
\"\"\"
{clean_req}
\"\"\"

Answered Clarification Questions:
{json.dumps(sanitized_answers, indent=2)}

Current Brief Draft:
{json.dumps(current_brief if isinstance(current_brief, dict) else {}, indent=2)}

Update the project brief sections to incorporate the client's recorded answers. Move resolved items out of assumptions when explicitly answered, keep unaddressed assumptions clearly noted, and keep exclusions and nextSteps actionable."""

    response = _generate_with_resilience(
        client,
        prompt,
        types.GenerateContentConfig(
            system_instruction=(
                "You are BriefWise AI. Update the project brief strictly using the "
                "original request and the client answers provided. Never invent unstated requirements."
            ),
            response_mime_type="application/json",
            response_schema=GEMINI_REFINE_SCHEMA,
        ),
    )

    raw_text = _strip_json_fences(response.text or "")
    if not raw_text:
        raise AIServiceError("The Gemini API returned an empty brief update.", status_code=502)

    try:
        updated = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise AIServiceError("Malformed JSON returned while updating brief.", status_code=502) from exc

    if not isinstance(updated, dict):
        raise AIServiceError("Unexpected structured response format while updating brief.", status_code=502)

    required_keys = ("objectives", "targetUsers", "inScope", "assumptions", "exclusions", "nextSteps")
    result = {
        key: [str(item).strip() for item in (updated.get(key) or []) if str(item).strip()]
        for key in required_keys
    }
    if not any(result.values()):
        raise AIServiceError("The AI model returned an empty brief update. Please try again.", status_code=502)
    return result
