import re
import openai
from datetime import datetime
from flask import Blueprint, request, jsonify, current_app


from config import (
    client, OPENAI_MODEL, ALLOWED_SCALE_TYPES,
    DEFAULT_INDUSTRIES, DEFAULT_AUDIENCES, DEFAULT_PURPOSES, DEFAULT_TOUCHPOINTS
)
from utils.text_helpers import (
    extract_json_array, extract_requested_question_count,
    clamp_duration, estimate_survey_duration, truncate_text_display,
    normalize_survey_type
)
from services.validation_service import (
    is_greeting_input, is_invalid_input, is_valid_input_ai, is_off_topic_question
)
from services.template_engine import (
    enforce_survey_pattern, ensure_template_distinctness, build_fallback_templates,
    infer_scale_type, get_domain_dynamic_radio_options, build_clean_phrases,
    check_raw_template_compliance, apply_question_metadata
)
from services.ai_service import (
    analyze_user_input_with_openai,
    generate_dynamic_audiences_with_openai,
    generate_dynamic_purposes_with_openai,
    generate_dynamic_touchpoints_with_openai,
)
from services.storage_service import save_history, save_finalized_template, load_finalized_template

survey_bp = Blueprint("survey", __name__)

_SURVEY_TYPE_LABELS = {
    "nps", "csat", "ces", "general", "general / not sure",
    "net promoter score", "customer satisfaction", "customer effort score",
}

INDUSTRY_MIN_LEN = 2
INDUSTRY_MAX_LEN = 50


def _is_survey_type_label(text: str) -> bool:
    """Return True if text is a survey methodology name rather than a target audience or industry."""
    cleaned = (text or "").strip().lower()
    if not cleaned:
        return False
    return cleaned in _SURVEY_TYPE_LABELS


def _validate_industry_name(text: str) -> str | None:
    """Return an error message if industry name is invalid or outside 2-50 chars, else None."""
    cleaned = (text or "").strip()
    if len(cleaned) < INDUSTRY_MIN_LEN or len(cleaned) > INDUSTRY_MAX_LEN:
        return f"⚠️ Industry name must be between {INDUSTRY_MIN_LEN} and {INDUSTRY_MAX_LEN} characters (e.g., Healthcare, E-commerce, Banking, IT)."
    if cleaned.upper() in {"IT", "HR", "AI", "EV", "PR"}:
        return None
    if len(cleaned) == 2 and cleaned.isalpha():
        return f"⚠️ Please enter a valid industry name between {INDUSTRY_MIN_LEN} and {INDUSTRY_MAX_LEN} characters (e.g., Healthcare, E-commerce, Banking, IT)."
    if is_greeting_input(cleaned) or is_off_topic_question(cleaned) or is_invalid_input(cleaned) or _is_survey_type_label(cleaned):
        return f"⚠️ Please enter a valid industry name between {INDUSTRY_MIN_LEN} and {INDUSTRY_MAX_LEN} characters (e.g., Healthcare, E-commerce, Banking, Education)."
    return None


def extract_request_payload(req) -> dict:
    """
    Safely extract JSON body, URL query string arguments, or form data from request.
    Always guarantees returning a python dict regardless of method or content-type.
    """
    payload = {}
    if req.is_json:
        data = req.get_json(force=True, silent=True)
        if isinstance(data, dict):
            payload.update(data)
    if req.args:
        payload.update(req.args.to_dict())
    if req.form:
        payload.update(req.form.to_dict())
    return payload


def sanitize_string(val, default: str = "") -> str:
    """
    Enforces string data type and strips surrounding whitespace.
    Safely handles None, int, float, bool, list, dict without crashing.
    """
    if val is None:
        return default
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, (int, float, bool)):
        return str(val).strip()
    return default


# ---------- VALIDATE INPUT ----------
@survey_bp.route("/validate_input", methods=["GET", "POST"])
def validate_input():
    data = extract_request_payload(request)
    text = (
        sanitize_string(data.get("text"))
        or sanitize_string(data.get("user_input"))
        or sanitize_string(data.get("user_prompt"))
        or sanitize_string(data.get("answer"))
        or sanitize_string(data.get("prompt"))
        or sanitize_string(data.get("topic"))
        or sanitize_string(data.get("input"))
    )
    question_id = (
        sanitize_string(data.get("question_id"))
        or sanitize_string(data.get("field_type"))
    ).lower()

    if not text:
        res = {
            "is_valid": False,
            "input": "",
            "message": "⚠️ Input cannot be empty. Please provide a valid response.",
            "question": None,
            "options": []
        }
        print(f"[ACTION: validate_input] input='' question_id='{question_id}' is_valid=False")
        save_history({"timestamp": datetime.now().isoformat(), "action": "validate_input", "input": "", "question_id": question_id, "is_valid": False})
        return jsonify(res), 400

    display_text = truncate_text_display(text)
    is_greeting = is_greeting_input(text)
    is_invalid = not is_valid_input_ai(text) or is_off_topic_question(text)

    if question_id == "survey_type":
        normalized_type = normalize_survey_type(text)
        mapped = bool(normalized_type)
        if is_greeting or not mapped:
            print(f"[ACTION: validate_input] input='{display_text}' question_id='{question_id}' is_valid=False")
            save_history({"timestamp": datetime.now().isoformat(), "action": "validate_input", "input": text, "question_id": question_id, "is_valid": False})
            return jsonify({
                "is_valid": False,
                "input": text,
                "message": "⚠️ Please choose one of the options below (NPS, CSAT, CES, General) or enter a valid survey requirement.",
                "question": "Which type of survey would you like to create?",
                "options": ["NPS", "CSAT", "CES", "General / Not sure"]
            })
        ctx_industry = sanitize_string(data.get("industry"))
        ctx_user_input = sanitize_string(data.get("original_user_input"))
        next_opts = (
            generate_dynamic_audiences_with_openai(
                industry=ctx_industry,
                survey_type=normalized_type or text,
                user_input=ctx_user_input,
            )
            if (ctx_industry or ctx_user_input)
            else []
        )
        print(f"[ACTION: validate_input] input='{display_text}' question_id='{question_id}' is_valid=True")
        save_history({"timestamp": datetime.now().isoformat(), "action": "validate_input", "input": text, "question_id": question_id, "is_valid": True})
        return jsonify({
            "is_valid": True,
            "input": text,
            "message": None,
            "question": None,
            "options": [],
            "next_options": next_opts
        })

    elif question_id == "industry":
        ind_err = _validate_industry_name(text)
        if ind_err:
            print(f"[ACTION: validate_input] input='{display_text}' question_id='{question_id}' is_valid=False")
            save_history({"timestamp": datetime.now().isoformat(), "action": "validate_input", "input": text, "question_id": question_id, "is_valid": False})
            return jsonify({
                "is_valid": False,
                "input": text,
                "message": ind_err,
                "question": f"Kindly enter or select your industry name ({INDUSTRY_MIN_LEN}–{INDUSTRY_MAX_LEN} characters).",
                "options": DEFAULT_INDUSTRIES,
                "min_length": INDUSTRY_MIN_LEN,
                "max_length": INDUSTRY_MAX_LEN,
            })
        is_invalid = False

    elif question_id == "audience":
        if is_greeting or is_invalid or _is_survey_type_label(text):
            print(f"[ACTION: validate_input] input='{display_text}' question_id='{question_id}' is_valid=False")
            save_history({"timestamp": datetime.now().isoformat(), "action": "validate_input", "input": text, "question_id": question_id, "is_valid": False})
            return jsonify({
                "is_valid": False,
                "input": text,
                "message": "⚠️ Please select an option below or enter a valid target audience (e.g., Customers, Employees, Students) — not a survey type.",
                "question": "Who is your target audience for this survey?",
                "options": DEFAULT_AUDIENCES
            })

    elif question_id == "purpose":
        if is_greeting or is_invalid:
            print(f"[ACTION: validate_input] input='{display_text}' question_id='{question_id}' is_valid=False")
            save_history({"timestamp": datetime.now().isoformat(), "action": "validate_input", "input": text, "question_id": question_id, "is_valid": False})
            return jsonify({
                "is_valid": False,
                "input": text,
                "message": "⚠️ Please enter a specific survey requirement or topic (e.g., Customer Satisfaction, Service Feedback).",
                "question": "What is the main topic or purpose of this survey?",
                "options": []
            })

    elif question_id == "touchpoint":
        if is_greeting or is_invalid:
            print(f"[ACTION: validate_input] input='{display_text}' question_id='{question_id}' is_valid=False")
            save_history({"timestamp": datetime.now().isoformat(), "action": "validate_input", "input": text, "question_id": question_id, "is_valid": False})
            return jsonify({
                "is_valid": False,
                "input": text,
                "message": "⚠️ Please select an option below or enter a valid touchpoint or channel (e.g., Website, Mobile App, Store Visit).",
                "question": "Which touchpoint or channel is this survey primarily about?",
                "options": DEFAULT_TOUCHPOINTS
            })

    if is_greeting:
        print(f"[ACTION: validate_input] input='{display_text}' question_id='{question_id}' is_valid=False")
        save_history({"timestamp": datetime.now().isoformat(), "action": "validate_input", "input": text, "question_id": question_id, "is_valid": False})
        return jsonify({
            "is_valid": False,
            "input": text,
            "message": "⚠️ Please enter a specific survey requirement or topic.",
            "question": None,
            "options": []
        })

    is_valid = not is_invalid
    next_options = []
    if is_valid:
        ctx_industry = sanitize_string(data.get("industry"))
        ctx_survey_type = sanitize_string(data.get("survey_type"))
        ctx_audience = sanitize_string(data.get("audience"))
        ctx_user_input = (
            sanitize_string(data.get("user_input"))
            or sanitize_string(data.get("original_user_input"))
        )
        if question_id == "audience":
            next_options = generate_dynamic_purposes_with_openai(
                survey_type=ctx_survey_type,
                audience=text,
                user_input=ctx_user_input,
                industry=ctx_industry,
            )
        elif question_id == "purpose":
            next_options = generate_dynamic_touchpoints_with_openai(
                survey_type=ctx_survey_type,
                audience=ctx_audience,
                purpose=text,
                user_input=ctx_user_input,
                industry=ctx_industry,
            )

    print(f"[ACTION: validate_input] input='{display_text}' question_id='{question_id}' is_valid={is_valid}")
    save_history({"timestamp": datetime.now().isoformat(), "action": "validate_input", "input": text, "question_id": question_id, "is_valid": is_valid})
    return jsonify({
        "is_valid": is_valid,
        "input": text,
        "message": None if is_valid else f"⚠️ \"{display_text}\" is not a valid survey topic or requirement. Please enter a meaningful input.",
        "question": None,
        "options": [],
        "next_options": next_options,
    })



# ---------- GENERATE QUESTION FLOW ----------
@survey_bp.route("/generate_question_flow", methods=["GET", "POST"])
def generate_question_flow():
    data = extract_request_payload(request)
    user_input = (
        sanitize_string(data.get("user_input"))
        or sanitize_string(data.get("user_prompt"))
        or sanitize_string(data.get("prompt"))
        or sanitize_string(data.get("text"))
        or sanitize_string(data.get("topic"))
        or sanitize_string(data.get("input"))
    )

    if is_greeting_input(user_input):
        question_flow = [
            {
                "id": "industry",
                "q": f"Kindly enter or select your industry name ({INDUSTRY_MIN_LEN}–{INDUSTRY_MAX_LEN} characters).",
                "options": list(DEFAULT_INDUSTRIES),
                "allow_text_input": True,
                "min_length": INDUSTRY_MIN_LEN,
                "max_length": INDUSTRY_MAX_LEN,
            },
            {
                "id": "survey_type",
                "q": "Which type of survey would you like to create?",
                "options": ["NPS", "CSAT", "CES", "General / Not sure"]
            },
            {
                "id": "audience",
                "q": "Who is your target audience for this survey?",
                "options": DEFAULT_AUDIENCES,
                "allow_text_input": True
            },
            {
                "id": "purpose",
                "q": "What is the main topic or purpose of this survey?",
                "options": DEFAULT_PURPOSES,
                "allow_text_input": True
            },
            {
                "id": "touchpoint",
                "q": "Which touchpoint or channel is this survey primarily about?",
                "options": DEFAULT_TOUCHPOINTS,
                "allow_text_input": True
            }
        ]
        print(f"[ACTION: generate_question_flow] user_input='{truncate_text_display(user_input)}' is_greeting=True")
        save_history({"timestamp": datetime.now().isoformat(), "action": "generate_question_flow", "user_input": user_input, "is_greeting": True})
        return jsonify({
            "is_greeting": True,
            "greeting_message": "👋 Hello! Welcome to Smart Survey Creator. Choose your survey details below or enter your survey idea to get started.",
            "all_detected": False,
            "skip_questions": False,
            "question_flow": question_flow,
            "detected_industry": None,
            "detected_survey_type": None,
            "detected_audience": None,
            "detected_purpose": None,
            "detected_touchpoint": None,
            "original_user_input": user_input
        })

    if is_off_topic_question(user_input) or not is_valid_input_ai(user_input):
        question_flow = [
            {
                "id": "industry",
                "q": f"Kindly enter or select your industry name ({INDUSTRY_MIN_LEN}–{INDUSTRY_MAX_LEN} characters).",
                "options": list(DEFAULT_INDUSTRIES),
                "allow_text_input": True,
                "min_length": INDUSTRY_MIN_LEN,
                "max_length": INDUSTRY_MAX_LEN,
            },
            {
                "id": "survey_type",
                "q": "Which type of survey would you like to create?",
                "options": ["NPS", "CSAT", "CES", "General / Not sure"]
            }
        ]
        display_input = truncate_text_display(user_input)
        print(f"[ACTION: generate_question_flow] user_input='{display_input}' is_invalid=True")
        save_history({"timestamp": datetime.now().isoformat(), "action": "generate_question_flow", "user_input": user_input, "is_invalid": True})
        return jsonify({
            "is_invalid": True,
            "invalid_message": f"⚠️ \"{display_input}\" is not a valid survey topic or requirement. Please provide a clear survey requirement (e.g., Customer Satisfaction, Laptop Repair, Mobile App Experience).",
            "all_detected": False,
            "skip_questions": False,
            "question_flow": question_flow,
            "detected_industry": None,
            "detected_survey_type": None,
            "detected_audience": None,
            "detected_purpose": None,
            "detected_touchpoint": None,
            "original_user_input": user_input
        })


    requested_type_raw = normalize_survey_type(data.get("survey_type")) or ""
    industry_from_payload = (data.get("industry") or "").strip()
    audience_from_payload = (data.get("audience") or "").strip()
    purpose_from_payload = (data.get("purpose") or "").strip()
    touchpoint_from_payload = (data.get("touchpoint") or "").strip()

    ai_result = analyze_user_input_with_openai(user_input) if user_input else {
        "industry": None,
        "survey_type": None,
        "audience": None,
        "purpose": None,
        "touchpoint": None,
        "audience_suggestion": None,
        "touchpoint_suggestion": None
    }

    ai_industry = ai_result.get("industry")
    ai_survey_type = ai_result.get("survey_type")
    ai_audience = ai_result.get("audience")
    ai_purpose = ai_result.get("purpose")
    ai_touchpoint = ai_result.get("touchpoint")
    ai_audience_suggestion = ai_result.get("audience_suggestion")
    ai_touchpoint_suggestion = ai_result.get("touchpoint_suggestion")

    industry = industry_from_payload or ai_industry or None
    if industry and _validate_industry_name(industry):
        industry = None
    survey_type = requested_type_raw if requested_type_raw in ["nps", "csat", "ces", "general"] else ai_survey_type
    audience = audience_from_payload or ai_audience
    purpose = purpose_from_payload or ai_purpose
    touchpoint = touchpoint_from_payload or ai_touchpoint

    if audience and (is_greeting_input(audience) or is_invalid_input(audience) or _is_survey_type_label(audience)):
        audience = None
    if purpose and (is_greeting_input(purpose) or is_invalid_input(purpose)):
        purpose = None
    if touchpoint and (is_greeting_input(touchpoint) or is_invalid_input(touchpoint)):
        touchpoint = None

    all_detected = bool(industry and survey_type and audience and purpose and touchpoint)

    summary_parts = []
    if industry:
        summary_parts.append(f"• <b>Industry:</b> {industry}")
    if survey_type:
        summary_parts.append(f"• <b>Survey Type:</b> {survey_type.upper()}")
    if audience:
        summary_parts.append(f"• <b>Target Audience:</b> {audience}")
    if purpose:
        summary_parts.append(f"• <b>Survey Purpose:</b> {purpose}")
    if touchpoint:
        summary_parts.append(f"• <b>Touchpoint / Channel:</b> {touchpoint}")

    summary_text = "<br>".join(summary_parts) if summary_parts else ""

    question_flow = []

    if not industry:
        question_flow.append({
            "id": "industry",
            "q": f"Kindly enter or select your industry name ({INDUSTRY_MIN_LEN}–{INDUSTRY_MAX_LEN} characters).",
            "options": list(DEFAULT_INDUSTRIES),
            "allow_text_input": True,
            "min_length": INDUSTRY_MIN_LEN,
            "max_length": INDUSTRY_MAX_LEN,
        })

    if not survey_type:
        question_flow.append({
            "id": "survey_type",
            "q": "Which type of survey would you like to create?",
            "options": ["NPS", "CSAT", "CES", "General / Not sure"]
        })

    if not audience:
        aud_options = (
            generate_dynamic_audiences_with_openai(
                industry=industry or "",
                survey_type=survey_type or "",
                user_input=user_input,
            )
            if industry
            else list(DEFAULT_AUDIENCES)
        )
        if ai_audience_suggestion and ai_audience_suggestion not in aud_options:
            aud_options.insert(0, ai_audience_suggestion)
        aud_q = {
            "id": "audience",
            "q": "Who is your target audience for this survey?",
            "options": aud_options,
            "allow_text_input": True
        }
        question_flow.append(aud_q)

    if not purpose:
        if audience or industry:
            purpose_options = generate_dynamic_purposes_with_openai(
                survey_type=survey_type or "",
                audience=audience or "",
                user_input=user_input,
                industry=industry or "",
            )
        else:
            purpose_options = list(DEFAULT_PURPOSES)
        question_flow.append({
            "id": "purpose",
            "q": "What is the main topic or purpose of this survey?",
            "options": purpose_options,
            "allow_text_input": True
        })

    if not touchpoint:
        if audience or purpose or industry:
            touch_options = generate_dynamic_touchpoints_with_openai(
                survey_type=survey_type or "",
                audience=audience or "",
                purpose=purpose or "",
                user_input=user_input,
                preferred_suggestion=ai_touchpoint_suggestion or "",
                industry=industry or "",
            )
        else:
            touch_options = list(DEFAULT_TOUCHPOINTS)
            if ai_touchpoint_suggestion and ai_touchpoint_suggestion not in touch_options:
                touch_options.insert(0, ai_touchpoint_suggestion)

        touch_q = {
            "id": "touchpoint",
            "q": "Which touchpoint or channel is this survey primarily about?",
            "options": touch_options,
            "allow_text_input": True
        }
        question_flow.append(touch_q)

    print(f"[ACTION: generate_question_flow] user_input='{truncate_text_display(user_input)}' all_detected={all_detected} type='{survey_type}'")
    save_history({
        "timestamp": datetime.now().isoformat(),
        "action": "generate_question_flow",
        "user_input": user_input,
        "all_detected": all_detected,
        "detected_survey_type": survey_type,
        "detected_audience": audience,
        "detected_purpose": purpose,
        "detected_touchpoint": touchpoint
    })

    return jsonify({
        "all_detected": all_detected,
        "skip_questions": all_detected,
        "summary_text": summary_text,
        "question_flow": question_flow,
        "detected_industry": industry,
        "detected_survey_type": survey_type,
        "detected_audience": audience,
        "detected_purpose": purpose,
        "detected_touchpoint": touchpoint,
        "original_user_input": user_input
    })


# ---------- GENERATE SURVEY ----------
@survey_bp.route("/generate_survey", methods=["GET", "POST"])
def generate_survey():
    data = extract_request_payload(request)
    user_input = (
        sanitize_string(data.get("user_input"))
        or sanitize_string(data.get("user_prompt"))
        or sanitize_string(data.get("prompt"))
        or sanitize_string(data.get("text"))
        or sanitize_string(data.get("topic"))
        or sanitize_string(data.get("input"))
    )
    requested_type_raw = normalize_survey_type(data.get("survey_type")) or ""

    raw_answers = data.get("answers")
    if isinstance(raw_answers, str):
        try:
            import json
            raw_answers = json.loads(raw_answers)
        except Exception:
            raw_answers = {}
    answers = raw_answers if isinstance(raw_answers, dict) else {}

    purpose = (
        sanitize_string(data.get("target_purpose"))
        or sanitize_string(data.get("survey_purpose"))
        or sanitize_string(data.get("purpose"))
        or sanitize_string(answers.get("purpose"))
    )
    touchpoint = (
        sanitize_string(data.get("touchpoint"))
        or sanitize_string(answers.get("touchpoint"))
    )
    industry = (
        sanitize_string(data.get("industry"))
        or sanitize_string(answers.get("industry"))
    )
    if industry:
        ind_err = _validate_industry_name(industry)
        if ind_err:
            return jsonify({"error": "Invalid industry", "message": ind_err}), 400

    audience = (
        sanitize_string(data.get("target_audience"))
        or sanitize_string(data.get("audience"))
        or sanitize_string(answers.get("audience"))
    )

    if purpose and (is_greeting_input(purpose) or is_invalid_input(purpose)):
        return jsonify({
            "error": "Invalid purpose",
            "message": "⚠️ Please enter a valid survey purpose or topic (e.g., Customer Satisfaction, Onboarding Ease)."
        }), 400
    if touchpoint and (is_greeting_input(touchpoint) or is_invalid_input(touchpoint)):
        return jsonify({
            "error": "Invalid touchpoint",
            "message": "⚠️ Please enter a valid touchpoint or channel (e.g., Mobile app, Website, Checkout process)."
        }), 400
    if audience and (is_greeting_input(audience) or is_invalid_input(audience) or _is_survey_type_label(audience)):
        return jsonify({
            "error": "Invalid audience",
            "message": "⚠️ Please enter a valid target audience (e.g., Customers, Users, Employees) — not a greeting or survey type."
        }), 400

    display_input = truncate_text_display(user_input)
    if (not user_input or is_greeting_input(user_input) or is_invalid_input(user_input)) and not (purpose or touchpoint or audience):
        if is_greeting_input(user_input):
            return jsonify({
                "error": "Invalid input",
                "message": "⚠️ Please enter a specific survey requirement or topic."
            }), 400
        elif user_input and is_invalid_input(user_input):
            return jsonify({
                "error": "Invalid input",
                "message": f"⚠️ \"{display_input}\" is not a valid survey topic or requirement. Please enter a clear requirement (e.g., Customer Satisfaction, Laptop Repair, Pricing)."
            }), 400


        else:
            return jsonify({
                "error": "Missing user_input",
                "message": "⚠️ Please select an option or specify a valid survey topic, purpose, or target audience to generate survey templates."
            }), 400

    if is_greeting_input(user_input) or is_invalid_input(user_input) or (purpose or touchpoint or audience):
        topic_parts = []
        if purpose:
            topic_parts.append(purpose)
        if touchpoint:
            topic_parts.append(f"for {touchpoint}")
        if audience:
            topic_parts.append(f"targeting {audience}")
        topic = " ".join(topic_parts) if topic_parts else "Customer Feedback & Satisfaction"
    else:
        topic = user_input

    survey_type = None
    if requested_type_raw in ["nps", "csat", "ces", "general"]:
        survey_type = requested_type_raw
    else:
        ai_result = analyze_user_input_with_openai(topic)
        ai_type = ai_result.get("survey_type")
        if ai_type in ["nps", "csat", "ces", "general"]:
            survey_type = ai_type
        else:
            survey_type = "general"

    req_count = min(10, extract_requested_question_count(user_input) or extract_requested_question_count(topic) or 5)
    touchpoint_phrase, task_phrase = build_clean_phrases(purpose=purpose, touchpoint=touchpoint, topic_hint=topic)
    processed_templates = []

    prompt = f"""
You are an elite CX and Market Research AI Expert.
Generate 3 distinct, highly tailored survey templates for the topic: "{topic}"
Target Survey Category: "{survey_type.upper()} Survey Template".

SURVEY CONTEXT (ALL QUESTIONS MUST ALIGN WITH THIS):
- Target Industry: "{industry or 'General'}"
- Target Audience: "{audience or 'General users'}"
- Survey Purpose / Topic: "{purpose or topic}"
- Primary Touchpoint / Channel: "{touchpoint or 'General experience'}"
- Customer-Facing Touchpoint Phrase: "{touchpoint_phrase}"
- Customer-Facing Task Phrase: "{task_phrase}"
- Original User Request: "{user_input or topic}"

RULES & STRUCTURE:
- STRICT JSON array ONLY (no markdown fences, no conversational text).
- Each template object MUST have: "title", "purpose", "duration", "questions".
- Name each template "title" by its focus angle (e.g. "IT Onboarding: Support & Clarity"), NEVER append "- Template 1", "- Template 2", etc.
- QUESTION COUNT RULE: Each template MUST contain EXACTLY {req_count} domain-specific, actionable questions.
- LANGUAGE RULE: All titles, purposes, questions, and options MUST be in English ONLY.
- STAY FAITHFUL TO TOUCHPOINT & PURPOSE: Balance both the underlying experience/purpose ("{purpose or topic}") AND the touchpoint ("{touchpoint_phrase}"). For example, if touchpoint is a feedback/email channel (like "post-purchase email" or "post-meeting feedback"), evaluate the actual experience (the purchase, meeting, or outcomes) as well as the communication itself—do NOT write all 5 questions solely about the email or feedback form.
- NATURAL WORDING: Never use unnatural phrases like "complete customer satisfaction" or mechanically paste the touchpoint name into generic templates. Each question must measure one clear, distinct dimension (no overlapping satisfaction or ease questions).
- NEVER leak internal labels like "targeting {audience}" or raw topic/purpose labels like "{purpose}" verbatim into question text. Use natural phrasing like "{touchpoint_phrase}" or "{task_phrase}".

QUESTION PATTERN & SEMANTIC RULES (MANDATORY):
1. FIRST question (Position 1) MUST match the selected survey_type:
   - If target category is CSAT: Q1 MUST be "csat" (1–5 scale, e.g. "How satisfied are you with your overall experience of {touchpoint_phrase}?").
   - If target category is CES: Q1 MUST be "ces" (1–7 scale, e.g. "How easy was it to {task_phrase}?").
   - If target category is NPS: Q1 MUST be "nps" (0–10 scale) explicitly naming the company, products, or services as the recommendation target (e.g. "Based on your overall experience with our company, how likely are you to recommend our products or services to a friend or colleague?"). NEVER ask respondents to recommend an email or feedback form.
   - If target category is General: Q1 MUST be "csat" (1–5 scale, e.g. "How satisfied are you with your overall experience of {touchpoint_phrase}?") followed by balanced mixed middle questions ("rating", "csat", "ces", "radio", "mcq", "matrix")—do NOT include any "nps" question.
2. LAST question (Final Position) MUST be "text" matching the survey_type:
   - CSAT: "What is the main reason for your satisfaction rating?"
   - CES: "What made completing your task easy or difficult?"
   - NPS: "What is the main reason for your recommendation score?"
   - General: general-purpose open-ended feedback (e.g., T1: "What is the main reason for your overall satisfaction rating?", T2: "Which aspect of the experience needs the most improvement?", T3: "What one change would most improve your experience?").
3. MIDDLE QUESTIONS (Positions 2 to len-1):
   - For NPS: focus on trust, reliability, expectations, service quality, and improvement—do NOT automatically insert a CSAT question unless it genuinely fits.
   - For CSAT: focus on specific satisfaction dimensions, clarity, quality, and issues.
   - For CES: focus on effort, ease, friction points, and blockers.
   - MUST be a varied mix from ["rating", "csat", "ces", "radio", "mcq", "matrix"]. DO NOT use "nps" or "text" in middle questions.
4. TYPE-WORDING AGREEMENT:
   - "How satisfied..." -> ALWAYS "csat" (never "rating").
   - "How easy..." -> ALWAYS "ces".
   - "How would you rate..." -> "rating".
   - Any question asking which issues/problems were encountered -> MUST be "mcq" (multi-select) ending with "(Select all that apply)" and 4-5 mutually exclusive options ending with "None".
5. DIVERSITY — THREE GENUINELY DIFFERENT SURVEY APPROACHES:
   - Template 1 ("Overall Experience"): Focus on general satisfaction, overall quality, customer expectations, and recommendation.
   - Template 2 ("Quality Assessment"): Focus on diagnostic attributes, reliability/clarity, specific defects or issues ("mcq"), and consistency.
   - Template 3 ("Feedback and Improvement"): Focus on ease of use, missing features/gaps, areas of dissatisfaction, and actionable improvement.
   - Include `"approach"` on each template ("Overall Experience", "Quality Assessment", or "Feedback and Improvement").
   - No duplicate overall questions inside one template, and make the middle questions genuinely distinct across all 3 templates.

QUESTION FORMAT:
- Each question object must have:
    - "question": clear, relevant question text tailored to "{topic}"
    - "scale_type": one of ["nps","csat","ces","rating","text","radio","mcq","matrix","file"]
- For any question with "scale_type": "radio" or "mcq", include an "options" array of realistic choices.
- Avoid duplicate question intent within a single template.
"""

    try:
        resp = client.chat.completions.create(
            model=OPENAI_MODEL,
            timeout=25,
            messages=[
                {"role": "system", "content": "You are an elite CX Survey AI Architect. Output a valid JSON array of templates ONLY. No explanations."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.4,
            max_tokens=1500
        )
        text = resp.choices[0].message.content
        try:
            templates = extract_json_array(text)
        except Exception as e:
            print("[WARNING] extract_json_array failed:", e)
            templates = []
    except openai.OpenAIError as e:
        print("[ERROR] OpenAI API service error during generate_survey:", e)
        return jsonify({
            "error": "Service Unavailable",
            "message": "Sorry, I encountered an error. Please try again. (Service Unavailable)"
        }), 503
    except Exception as e:
        print("Generate survey error:", e)
        templates = []

    if not templates:
        print("[WARNING] OpenAI template generation returned empty or failed. Using fallback template engine.")
        templates = build_fallback_templates(survey_type, topic)

    for t in templates:
        t.setdefault("title", f"{survey_type.upper()} Survey Template")
        t.setdefault("purpose", f"Capture responses related to {user_input}")
        t["duration"] = clamp_duration(t.get("duration"))
        t.setdefault("questions", [])

        cleaned_questions = []
        for q in t["questions"]:
            if isinstance(q, str):
                question_text = q.strip()
                raw_options = []
            else:
                question_text = (q.get("question") or q.get("text") or q.get("label") or "").strip()
                raw_options = q.get("options") or []

            if not question_text:
                continue

            options_clean = []
            if isinstance(raw_options, list):
                for o in raw_options:
                    s = str(o).strip()
                    if s:
                        options_clean.append(s)

            raw_scale = (q.get("scale_type") or "").strip().lower() if isinstance(q, dict) else ""
            detected = raw_scale if raw_scale in ALLOWED_SCALE_TYPES else infer_scale_type(question_text)
            scale = detected if detected in ALLOWED_SCALE_TYPES else "rating"

            q_obj = {
                "question": question_text,
                "scale_type": scale
            }

            if scale == "radio":
                q_obj["options"] = options_clean if options_clean else ["Yes", "No", "Not sure"]
            if scale == "mcq" and options_clean:
                q_obj["options"] = options_clean

            cleaned_questions.append(q_obj)

        t["questions"] = cleaned_questions
        processed_templates.append(t)

    raw_checks = [check_raw_template_compliance(t, survey_type=survey_type) for t in processed_templates]
    raw_pass = sum(1 for c in raw_checks if c["all_passed"])
    print(f"[PRE-ENFORCEMENT] raw_pass={raw_pass}/{len(raw_checks)} details={raw_checks}")
    try:
        current_app.config["LAST_PRE_ENFORCEMENT_COMPLIANCE"] = raw_checks
    except RuntimeError:
        pass

    processed_templates = [
        enforce_survey_pattern(
            t,
            topic_hint=topic,
            default_max=req_count,
            survey_type=survey_type,
            touchpoint_phrase=touchpoint_phrase,
            task_phrase=task_phrase,
            purpose=purpose,
            audience=audience,
            touchpoint=touchpoint,
        )
        for t in processed_templates
    ]
    processed_templates = ensure_template_distinctness(
        processed_templates,
        touchpoint_phrase=touchpoint_phrase,
        task_phrase=task_phrase,
        topic_hint=topic,
        survey_type=survey_type,
        purpose=purpose,
        audience=audience,
        touchpoint=touchpoint,
    )
    for t in processed_templates:
        t["duration"] = estimate_survey_duration(t.get("questions", []))

    print(f"[ACTION: generate_survey] user_input='{truncate_text_display(user_input)}' topic='{truncate_text_display(topic)}' survey_type='{survey_type}' templates_count={len(processed_templates)}")
    save_history({
        "timestamp": datetime.now().isoformat(),
        "action": "generate_survey",
        "input": user_input,
        "topic": topic,
        "survey_type": survey_type,
        "templates": processed_templates
    })

    return jsonify({
        "surveys": processed_templates,
        "templates": processed_templates,
        "detected_survey_type": survey_type
    })


# ---------- GENERATE MORE ----------
@survey_bp.route("/generate_more_surveys", methods=["GET", "POST"])
def generate_more_surveys():
    data = extract_request_payload(request)
    focus_area = (
        sanitize_string(data.get("focus_area"))
        or sanitize_string(data.get("user_input"))
        or sanitize_string(data.get("prompt"))
        or sanitize_string(data.get("refinement"))
    )

    if not focus_area:
        return jsonify({"error": "Missing focus_area", "message": "⚠️ Please enter a focus area for generating more survey variations."}), 400

    display_focus = truncate_text_display(focus_area)
    if is_greeting_input(focus_area):
        return jsonify({"error": "Invalid focus_area", "message": "⚠️ Please enter a specific focus area or requirement (e.g., Customer Satisfaction, Pricing)."}), 400

    if not is_valid_input_ai(focus_area) or is_off_topic_question(focus_area):
        return jsonify({"error": "Invalid focus_area", "message": f"⚠️ \"{display_focus}\" is not a valid focus area. Please enter a clear requirement (e.g., Customer Satisfaction, 7 questions, Pricing)."}), 400



    ctx = data.get("context")
    if isinstance(ctx, str):
        try:
            import json
            ctx = json.loads(ctx)
        except Exception:
            ctx = {}
    if not isinstance(ctx, dict):
        ctx = {}

    original_user_input = (ctx.get("original_user_input") or "").strip()
    detected_industry = (ctx.get("detected_industry") or sanitize_string(data.get("industry")) or "").strip()
    detected_survey_type = (ctx.get("detected_survey_type") or "").strip()
    detected_audience = (ctx.get("detected_audience") or "").strip()
    detected_purpose = (ctx.get("detected_purpose") or "").strip()
    detected_touchpoint = (ctx.get("detected_touchpoint") or "").strip()


    if not ctx or not original_user_input:
        ai_re = analyze_user_input_with_openai(focus_area)
        original_user_input = original_user_input or focus_area
        detected_survey_type = detected_survey_type or ai_re.get("survey_type") or "general"
        detected_audience = detected_audience or ai_re.get("audience") or ""
        detected_purpose = detected_purpose or ai_re.get("purpose") or ""
        detected_touchpoint = detected_touchpoint or ai_re.get("touchpoint") or ""

    survey_type = normalize_survey_type(data.get("survey_type")) or ""
    if survey_type not in ["nps", "csat", "ces", "general"]:
        survey_type = (detected_survey_type or "general").lower()

    topic_parts = []
    if detected_purpose:
        topic_parts.append(detected_purpose)
    if detected_touchpoint:
        topic_parts.append(f"for {detected_touchpoint}")
    if detected_audience:
        topic_parts.append(f"targeting {detected_audience}")

    base_topic = " ".join(topic_parts) if topic_parts else original_user_input

    req_count = min(10, 
        extract_requested_question_count(focus_area)
        or extract_requested_question_count(original_user_input)
        or 5
    )
    touchpoint_phrase, task_phrase = build_clean_phrases(
        purpose=detected_purpose or focus_area,
        touchpoint=detected_touchpoint,
        topic_hint=base_topic,
    )

    existing_templates = data.get("existing_templates") or ctx.get("existing_templates") or []
    if isinstance(existing_templates, str):
        try:
            import json
            existing_templates = json.loads(existing_templates)
        except Exception:
            existing_templates = []
    if not isinstance(existing_templates, list):
        existing_templates = []

    existing_titles = [
        str(t.get("title")).strip()
        for t in existing_templates
        if isinstance(t, dict) and t.get("title")
    ]
    existing_questions = []
    for t in existing_templates:
        if isinstance(t, dict) and isinstance(t.get("questions"), list):
            for q in t["questions"][1:-1]:
                if isinstance(q, dict) and q.get("question"):
                    existing_questions.append(str(q["question"]).strip())
    existing_block = ""
    if existing_titles or existing_questions:
        existing_block = f"""
ALREADY GENERATED TEMPLATES (DO NOT REPEAT THESE TITLES OR MIDDLE QUESTIONS):
- Existing Titles: {existing_titles}
- Existing Questions to Avoid Repeating: {existing_questions[:12]}
"""

    prompt = f"""
You are an elite CX Survey AI Specialist.

CONTEXT FROM FIRST GENERATION:
- Target Industry: "{detected_industry or 'General'}"
- Main Survey Topic: "{base_topic}"
- Target Survey Category: "{survey_type.upper()} Survey Template"
- Target Audience: "{detected_audience or 'N/A'}"
- Primary Touchpoint: "{detected_touchpoint or 'N/A'}"
- Customer-Facing Touchpoint Phrase: "{touchpoint_phrase}"
- Customer-Facing Task Phrase: "{task_phrase}"{existing_block}

NEW FOCUS AREA / REFINEMENT INSTRUCTION:
"{focus_area}"

YOUR TASK:
Generate 3 distinct, high-quality survey templates in English ONLY that:
1. Maintain the overall survey category ({survey_type.upper()}).
2. Focus specifically on the requested focus area: "{focus_area}".
3. Keep questions relevant to the target audience ({detected_audience}) and touchpoint ({touchpoint_phrase}).
4. Name each "title" by its focus angle (NEVER append "- Template 1", "- Template 2", etc.) and NEVER leak internal strings like "targeting {detected_audience}".

QUESTION PATTERN & SEMANTIC RULES (MANDATORY):
1. FIRST question (Position 1): MUST match {survey_type.upper()} ("csat" 1–5 for CSAT/General, "ces" 1–7 for CES, "nps" 0–10 for NPS).
2. LAST question (Final Position): MUST be "text" asking the reason for the rating/effort/recommendation score.
3. Middle questions (Positions 2 to len-1): MUST be a varied mix from ["rating", "csat", "ces", "radio", "mcq", "matrix"]. DO NOT use "nps" or "text" in middle questions.
4. TYPE-WORDING AGREEMENT & OPTIONS:
   - "How satisfied..." -> ALWAYS "csat" (never "rating").
   - "How easy..." -> ALWAYS "ces".
   - Any issues/problems question -> MUST be "mcq" ending with "(Select all that apply)" and mutually exclusive options ending with "None".

OUTPUT FORMAT:
- Output a STRICT JSON array ONLY of 3 template objects.
- Each template object MUST have: "title", "purpose", "duration", and "questions" (array of EXACTLY {req_count} question objects with "question", "scale_type", and "options" for radio/mcq).
"""

    try:
        resp = client.chat.completions.create(
            model=OPENAI_MODEL,
            timeout=25,
            messages=[
                {"role": "system", "content": "You are a CX Survey AI Architect. Respond with a strict JSON array of templates ONLY."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.4,
            max_tokens=1500
        )
        text = resp.choices[0].message.content
        try:
            templates = extract_json_array(text)
        except Exception as ex:
            print("[ERROR] extract_json_array failed in generate_more_surveys:", ex)
            templates = []
    except openai.OpenAIError as e:
        print("[ERROR] OpenAI API service error during generate_more_surveys:", e)
        return jsonify({
            "error": "Service Unavailable",
            "message": "Sorry, I encountered an error. Please try again. (Service Unavailable)"
        }), 503
    except Exception as e:
        print("[ERROR] OpenAI generate_more_surveys call failed:", e)
        templates = []

    if not templates:
        print("[WARNING] Using fallback template engine for generate_more_surveys.")
        templates = build_fallback_templates(survey_type, focus_area or original_user_input)

    templates = [
        enforce_survey_pattern(
            t,
            topic_hint=focus_area or original_user_input,
            default_max=req_count,
            survey_type=survey_type,
            touchpoint_phrase=touchpoint_phrase,
            task_phrase=task_phrase,
            purpose=detected_purpose or focus_area,
            audience=detected_audience,
            touchpoint=detected_touchpoint,
        )
        for t in templates
    ]
    templates = ensure_template_distinctness(
        templates,
        touchpoint_phrase=touchpoint_phrase,
        task_phrase=task_phrase,
        topic_hint=base_topic or focus_area,
        survey_type=survey_type,
        purpose=detected_purpose or focus_area,
        audience=detected_audience,
        touchpoint=detected_touchpoint,
    )

    existing_title_set = {et.lower() for et in existing_titles}
    focus_label = focus_area.strip().title()
    for t in templates:
        cur_t = (t.get("title") or "").strip()
        if cur_t.lower() in existing_title_set:
            approach_part = cur_t.split(":", 1)[-1].strip() if ":" in cur_t else cur_t
            t["title"] = f"{focus_label}: {approach_part}" if len(focus_label) <= 35 else f"{cur_t} ({focus_label[:25]})"
        existing_title_set.add((t.get("title") or "").strip().lower())
        t["duration"] = estimate_survey_duration(t.get("questions", []))

    print(f"[ACTION: generate_more_surveys] focus_area='{truncate_text_display(focus_area)}' survey_type='{survey_type}' count={len(templates)}")
    save_history({
        "timestamp": datetime.now().isoformat(),
        "action": "generate_more_surveys",
        "focus_area": focus_area,
        "survey_type": survey_type,
        "templates": templates
    })

    return jsonify({
        "surveys": templates,
        "templates": templates,
        "focus_area": focus_area,
        "survey_type": survey_type,
        "context_used": ctx
    })


# ---------- CUSTOMIZE SELECTED TEMPLATE ----------
@survey_bp.route("/customize_selected_template", methods=["GET", "POST"])
def customize_selected_template():
    data = extract_request_payload(request)
    templates = data.get("templates")
    if isinstance(templates, str):
        try:
            import json
            templates = json.loads(templates)
        except Exception:
            templates = []
    if not isinstance(templates, list):
        templates = []

    choice = sanitize_string(data.get("choice")).lower()
    action = sanitize_string(data.get("action")).lower()
    focus_area = sanitize_string(data.get("focus_area"))
    complexity = sanitize_string(data.get("complexity"))
    scale_action = sanitize_string(data.get("scale_action")).lower()

    raw_scale_changes = data.get("scale_changes")
    if isinstance(raw_scale_changes, str):
        try:
            import json
            raw_scale_changes = json.loads(raw_scale_changes)
        except Exception:
            raw_scale_changes = {}
    scale_changes = raw_scale_changes if isinstance(raw_scale_changes, dict) else {}
    remove_input = sanitize_string(data.get("remove_input"))

    if focus_area:
        display_focus = truncate_text_display(focus_area)
        if is_greeting_input(focus_area):
            return jsonify({"error": "Invalid focus_area", "message": "⚠️ Please enter a specific focus area or requirement (e.g., Customer Satisfaction, Pricing)."}), 400

        if not is_valid_input_ai(focus_area) or is_off_topic_question(focus_area):
            return jsonify({"error": "Invalid focus_area", "message": f"⚠️ \"{display_focus}\" is not a valid focus area. Please enter a clear requirement (e.g., Customer Satisfaction, 7 questions, Pricing)."}), 400




    if not templates or not choice:
        return jsonify({"error": "Missing 'templates' or 'choice'.", "message": "⚠️ Please select a template first to customize."}), 400

    try:
        match = re.search(r"\d+", choice)
        if not match:
            return jsonify({"error": "Invalid template choice format.", "message": "⚠️ Please select a valid template choice (e.g. Template 1)."}), 400
        index = int(match.group()) - 1
        if index < 0 or index >= len(templates):
            return jsonify({"error": "Template choice out of bounds.", "message": f"⚠️ Template choice '{choice}' is out of bounds. Please select a valid template choice."}), 400
        selected = templates[index]
    except Exception:
        return jsonify({"error": "Invalid template choice format.", "message": "⚠️ Please select a valid template choice."}), 400


    if not selected or not isinstance(selected, dict):
        return jsonify({"error": "Invalid template format.", "message": "⚠️ Invalid template format."}), 400

    questions = selected.get("questions", [])
    title = selected.get("title", "General Feedback")

    custom_title = data.get("title")
    if custom_title and isinstance(custom_title, str):
        selected["title"] = custom_title.strip()

    custom_purpose = data.get("purpose")
    if custom_purpose and isinstance(custom_purpose, str):
        selected["purpose"] = custom_purpose.strip()

    edited_questions = data.get("edited_questions") or data.get("updated_questions")
    if isinstance(edited_questions, str):
        try:
            import json
            edited_questions = json.loads(edited_questions)
        except Exception:
            edited_questions = []

    if edited_questions and isinstance(edited_questions, list):
        for i, edited_q in enumerate(edited_questions):
            if i < len(questions) and isinstance(edited_q, dict):
                if "question" in edited_q and edited_q["question"]:
                    questions[i]["question"] = str(edited_q["question"]).strip()
                if "scale_type" in edited_q and edited_q["scale_type"]:
                    questions[i]["scale_type"] = edited_q["scale_type"]
                if "options" in edited_q and isinstance(edited_q["options"], list):
                    questions[i]["options"] = edited_q["options"]

    primary_survey_type = (
        questions[0].get("scale_type", "").lower()
        if questions else "general"
    )

    ai_questions_added = False

    if action == "regenerate_question":
        q_idx_raw = data.get("question_index")
        q_num_raw = data.get("q_num")
        target_idx = None
        if q_idx_raw is not None and str(q_idx_raw).isdigit():
            target_idx = int(q_idx_raw)
        elif q_num_raw is not None and str(q_num_raw).isdigit():
            target_idx = int(q_num_raw) - 1

        if target_idx is None or target_idx < 0 or target_idx >= len(questions):
            return jsonify({"error": "Invalid question index", "message": "⚠️ Invalid question index to regenerate."}), 400

        cur_q = questions[target_idx]
        cur_scale = (cur_q.get("scale_type") or "rating").lower()
        existing_texts = [q.get("question", "") for i, q in enumerate(questions) if i != target_idx]
        regen_context = focus_area or selected.get("purpose") or title

        regen_prompt = f"""
Regenerate ONE fresh, concise English survey question to replace Question {target_idx + 1} in this survey:
- Survey Title: "{title}"
- Context / Topic: "{regen_context}"
- Required scale_type: "{cur_scale}"
- Existing questions to NOT repeat: {existing_texts}

RULES:
- Output ONLY a JSON object: {{"question": "...", "scale_type": "{cur_scale}"{', "options": ["...", "...", "...", "..."]' if cur_scale in ['radio', 'mcq'] else ''}}}
- If scale_type is "csat", include "satisfied". If "ces", start with "How easy...". If "nps", ask 0-10 recommendation. If "text", ask for the main reason/feedback.
- If "mcq", include 4-5 mutually exclusive options ending with "None" and end question with "(Select all that apply)".
"""
        new_q_obj = None
        try:
            import json as _json
            r_resp = client.chat.completions.create(
                model=OPENAI_MODEL,
                timeout=12,
                messages=[
                    {"role": "system", "content": "Output a single JSON object ONLY."},
                    {"role": "user", "content": regen_prompt},
                ],
                temperature=0.7,
                max_tokens=200,
            )
            r_content = r_resp.choices[0].message.content.strip()
            m_obj = re.search(r"\{.*\}", r_content, re.DOTALL)
            if m_obj:
                parsed = _json.loads(m_obj.group())
                if isinstance(parsed, dict) and parsed.get("question"):
                    new_q_obj = {
                        "question": str(parsed["question"]).strip(),
                        "scale_type": cur_scale,
                    }
                    if cur_scale in ["radio", "mcq"] and isinstance(parsed.get("options"), list):
                        new_q_obj["options"] = [str(o).strip() for o in parsed["options"] if str(o).strip()]
        except Exception as e:
            print("[WARNING] Individual question regeneration failed:", e)

        if not new_q_obj:
            new_q_obj = {
                "question": f"How satisfied are you with your experience regarding {regen_context}?" if cur_scale == "csat"
                else f"How easy was it to navigate {regen_context}?" if cur_scale == "ces"
                else f"How would you rate {regen_context}?",
                "scale_type": cur_scale,
            }

        apply_question_metadata(new_q_obj, topic=regen_context)
        questions[target_idx] = new_q_obj
        selected["questions"] = questions
        selected["duration"] = estimate_survey_duration(questions)
        save_history({
            "timestamp": datetime.now().isoformat(),
            "action": "regenerate_question",
            "choice": choice,
            "question_index": target_idx,
            "selected_template": selected,
        })
        return jsonify({
            "message": f"🔄 Regenerated Question {target_idx + 1}.",
            "selected_template": selected,
            "regenerated_index": target_idx,
        })

    if action in ["add", "remove", "edit"]:
        if action == "add":
            topic = focus_area or title

            # Extract requested count if user typed e.g. "add 2 more random questions" or "add 2 questions"
            req_count = 3
            count_match = re.search(r"(\d+)", topic.lower() if topic else "")
            if count_match:
                try:
                    parsed_n = int(count_match.group(1))
                    if 1 <= parsed_n <= 10:
                        req_count = parsed_n
                except Exception:
                    req_count = 3

            # Clamp req_count so total questions (existing + new) does not exceed 10
            max_add_allowed = max(1, 10 - len(questions))
            req_count = min(req_count, max_add_allowed)

            # Parse position parameter or extract positional phrases from focus_area/prompt
            pos_param = data.get("position") or data.get("insert_at") or data.get("insert_after") or data.get("insert_before")
            insert_idx = None

            if pos_param and str(pos_param).isdigit():
                val_pos = int(pos_param)
                if data.get("insert_after"):
                    insert_idx = val_pos
                else:
                    insert_idx = max(1, val_pos - 1)

            if insert_idx is None and topic:
                low_top = topic.lower()
                m_after = re.search(r"after\s+(?:question|q)?\s*(\d+)", low_top)
                m_before = re.search(r"before\s+(?:question|q)?\s*(\d+)", low_top)
                m_at = re.search(r"(?:at|in|position|pos)\s+(?:position|pos|question|q)?\s*(\d+)", low_top)

                if m_after:
                    insert_idx = int(m_after.group(1))
                elif m_before:
                    insert_idx = max(1, int(m_before.group(1)) - 1)
                elif m_at:
                    insert_idx = max(1, int(m_at.group(1)) - 1)

            # Clean meta-instruction words from topic so AI focuses on real domain subject
            clean_topic = topic if topic else ""
            clean_topic = re.sub(r"\b(after|before|at|in|position|pos)\s+(?:position|pos|question|q)?\s*\d+\b", "", clean_topic, flags=re.IGNORECASE)
            clean_topic = re.sub(r"\b(add|insert|include|create|make|generate|\d+|more|random|new|extra|some|questions?)\b", "", clean_topic, flags=re.IGNORECASE).strip()

            if not clean_topic or len(clean_topic) < 3 or clean_topic.lower() in ["survey", "template"]:
                clean_topic = title or selected.get("purpose") or "overall experience"

            try:
                tone_map = {
                    "simple": "easy and straightforward",
                    "moderate": "balanced and thoughtful",
                    "detailed": "analytical and in-depth"
                }
                tone = tone_map.get(complexity.lower(), "balanced and thoughtful")

                prompt = f"""
                Generate {req_count} {tone} survey questions about '{clean_topic}'.
                Avoid numbering or prefixes. Keep them concise, neutral, and measurable.
                Example: How satisfied are you with our {clean_topic} process?
                For any yes/no or single-choice question, explicitly mention if it is radio style.
                """

                response = client.chat.completions.create(
                    model=OPENAI_MODEL,
                    timeout=15,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.7,
                    max_tokens=500
                )
                content = response.choices[0].message.content.strip()
                ai_questions = [
                    re.sub(r"^\s*(\d+[\.\)]|[-•])\s*", "", q.strip())
                    for q in content.split("\n") if q.strip()
                ]

            except openai.OpenAIError as e:
                print("[ERROR] OpenAI API service error during add customization:", e)
                return jsonify({
                    "error": "Service Unavailable",
                    "message": "Sorry, I encountered an error. Please try again. (Service Unavailable)"
                }), 503
            except Exception as e:
                print(f"[WARNING] AI question generation failed (add): {e}")
                ai_questions = [
                    f"How satisfied are you with our {clean_topic} process?",
                    f"How clear was the communication regarding {clean_topic}?",
                    f"Did you experience any difficulty with {clean_topic}?"
                ]

            def infer_add_scale(question: str) -> str:
                lower_q = question.lower()
                if "satisfied" in lower_q or "csat" in lower_q:
                    return "csat"
                if "ease" in lower_q or "ces" in lower_q or "difficult" in lower_q:
                    return "ces"
                if any(x in lower_q for x in ["rate", "rating", "score"]):
                    return "rating"
                if any(x in lower_q for x in ["choose", "select", "pick one", "yes or no", "yes/no"]):
                    return "radio"
                if any(x in lower_q for x in ["multiple", "select all", "choose all"]):
                    return "mcq"
                if "matrix" in lower_q or "compare" in lower_q:
                    return "matrix"
                if "upload" in lower_q or "file" in lower_q:
                    return "file"
                return "rating"

            new_qs = []
            for q in ai_questions[:req_count]:
                scale = infer_add_scale(q)
                if scale in ["nps", "text"]:
                    scale = "rating"

                q_obj = {"question": q, "scale_type": scale}
                if scale in ["radio", "mcq"]:
                    q_obj["options"] = get_domain_dynamic_radio_options(q, clean_topic)
                apply_question_metadata(q_obj, topic=clean_topic)

                new_qs.append(q_obj)

            # Insert at target position or default before last open text question
            if insert_idx is not None:
                insert_idx = max(1, min(insert_idx, max(1, len(questions) - 1)))
                for q_item in reversed(new_qs):
                    questions.insert(insert_idx, q_item)
                pos_info = f"at position {insert_idx + 1}"
            else:
                insert_idx = max(1, len(questions) - 1) if len(questions) > 1 else len(questions)
                for q_item in reversed(new_qs):
                    questions.insert(insert_idx, q_item)
                pos_info = f"into the survey"

            ai_questions_added = True

        elif action == "remove":
            if not remove_input:
                return jsonify({"error": "Missing remove_input", "message": "⚠️ Specify which question to remove (e.g., Q2, Q2-Q4, or keyword)."}), 400

            display_remove = truncate_text_display(remove_input)
            to_remove = []
            low_remove = remove_input.lower()

            # 1. Range matches e.g. "q2-q4", "q2 to q4", "2 to 4", "questions 2 to 4"
            m_range = re.search(r"(?:q|question)?\s*(\d+)\s*(?:-|to)\s*(?:q|question)?\s*(\d+)", low_remove)
            if m_range:
                start_q = int(m_range.group(1))
                end_q = int(m_range.group(2))
                for q_num in range(start_q, end_q + 1):
                    idx = q_num - 1
                    if 0 <= idx < len(questions):
                        to_remove.append(idx)

            # 1b. Count matching e.g. "remove 2 questions", "2 questions" (before bare number matching)
            if not to_remove:
                m_count_explicit = re.search(r"\b(\d+)\s+questions?\b", low_remove)
                if m_count_explicit:
                    n_remove = int(m_count_explicit.group(1))
                    candidate_indices = [idx for idx in range(len(questions)) if idx != 0 and idx != len(questions) - 1]
                    if not candidate_indices:
                        candidate_indices = list(range(1, len(questions)))
                    to_remove = candidate_indices[:n_remove]

            # 2. Specific question numbers e.g. "q2", "q3", "question 2", "2nd question", "q2, q4", "q2 and q3"
            if not to_remove:
                m_nums = re.findall(r"(?:q|question|item|#)?\s*(\d+)(?:st|nd|rd|th)?", low_remove)
                if m_nums:
                    for n_str in m_nums:
                        q_num = int(n_str)
                        idx = q_num - 1
                        if 0 <= idx < len(questions):
                            to_remove.append(idx)

            # 3. Keyword matching in question text e.g. "pricing", "satisfaction"
            if not to_remove:
                remove_targets = [r.strip() for r in low_remove.split(",") if r.strip()]
                for i, q in enumerate(questions):
                    q_text = q["question"].lower()
                    for target in remove_targets:
                        clean_target = re.sub(r"^(i want to remove|remove|delete|question)\s*", "", target).strip()
                        if clean_target and len(clean_target) > 1 and clean_target in q_text:
                            to_remove.append(i)

            # 4. Count matching fallback e.g. "remove 2 questions", "2 questions"
            if not to_remove:
                m_count = re.search(r"(\d+)\s*(?:questions|question)?", low_remove)
                if m_count:
                    n_remove = int(m_count.group(1))
                    candidate_indices = [idx for idx in range(len(questions)) if idx != 0 and idx != len(questions) - 1]
                    if not candidate_indices:
                        candidate_indices = list(range(1, len(questions)))
                    to_remove = candidate_indices[:n_remove]

            # 5. Fallback: if user specified "remove" or "delete" without clear target or count, remove 1 middle question
            if not to_remove and ("remove" in low_remove or "delete" in low_remove):
                if len(questions) > 2:
                    to_remove = [1]
                elif len(questions) > 1:
                    to_remove = [len(questions) - 1]

            if not to_remove:
                return jsonify({"error": "Question not found", "message": f"⚠️ No question found matching '{display_remove}'."}), 404

            unique_indices = sorted(set(to_remove), reverse=True)
            removed_labels = [f"Q{i+1}" for i in sorted(set(to_remove))]
            for i in unique_indices:
                questions.pop(i)

            # Re-enforce survey pattern to keep valid Q1=NPS and Q_last=Text
            if selected:
                selected["questions"] = questions
                selected = enforce_survey_pattern(selected, topic_hint=title, default_max=len(questions))
                questions = selected.get("questions", [])
                selected["duration"] = estimate_survey_duration(questions)

            return jsonify({
                "message": f"[DELETED] Successfully removed question(s) {', '.join(removed_labels)}.",
                "ask_add": True,
                "customization_questions": [{
                    "question": "Would you like to add any questions to this template now?",
                    "options": ["Yes", "No"]
                }],
                "selected_template": selected
            })

        elif action == "edit":
            refine_topic = focus_area or selected.get("purpose") or title
            tone_map = {
                "simple": "simple, clear, and concise",
                "moderate": "balanced and thoughtful",
                "detailed": "detailed and analytical",
            }
            tone = tone_map.get(complexity.lower(), "balanced and thoughtful")
            mid_qs = questions[1:-1] if len(questions) > 2 else questions
            if mid_qs:
                try:
                    edit_prompt = f"""
Refine and improve these {len(mid_qs)} survey questions to be {tone} and focused on "{refine_topic}":
{[q.get("question") for q in mid_qs]}

RULES:
- Output ONLY a JSON array of {len(mid_qs)} refined question strings in English.
- Keep each question's core intent and scale compatibility intact.
"""
                    e_resp = client.chat.completions.create(
                        model=OPENAI_MODEL,
                        timeout=15,
                        messages=[
                            {"role": "system", "content": "Output a JSON array of strings ONLY."},
                            {"role": "user", "content": edit_prompt},
                        ],
                        temperature=0.5,
                        max_tokens=400,
                    )
                    refined_list = extract_json_array(e_resp.choices[0].message.content)
                    offset = 1 if len(questions) > 2 else 0
                    for idx_m, new_txt in enumerate(refined_list[:len(mid_qs)]):
                        if str(new_txt).strip():
                            questions[offset + idx_m]["question"] = str(new_txt).strip()
                            apply_question_metadata(questions[offset + idx_m], topic=refine_topic)
                except Exception as e:
                    print(f"[WARNING] AI question refinement failed (edit): {e}")


    if scale_action == "yes" and scale_changes:
        for key, new_scale in scale_changes.items():
            if key.startswith("q") and key[1:].isdigit():
                idx = int(key[1:]) - 1
                if 0 <= idx < len(questions):
                    questions[idx]["scale_type"] = new_scale
                    if new_scale == "radio" and not questions[idx].get("options"):
                        questions[idx]["options"] = ["Yes", "No", "Not sure"]
                    apply_question_metadata(questions[idx], topic=title)

    selected["questions"] = questions
    selected["duration"] = estimate_survey_duration(questions)

    if ai_questions_added:
        customization_qs = [{
            "question": "Would you like to adjust individual scale_types for specific questions?",
            "options": ["Yes", "No"]
        }]
    else:
        customization_qs = [
            {
                "question": "Would you like to add or remove any questions from this template?",
                "options": ["Add", "Remove", "No Changes"]
            },
            {
                "question": "Would you like to add questions related to any specific focus area?",
                "allow_text_input": True
            },
            {
                "question": "What complexity level of questions do you prefer in this survey?",
                "options": ["Simple", "Moderate", "Detailed"]
            }
        ]

    print(f"[ACTION: customize_selected_template] choice='{choice}' action='{action}' title='{selected.get('title')}'")
    save_history({
        "timestamp": datetime.now().isoformat(),
        "action": "customize_selected_template",
        "choice": choice,
        "action_type": action,
        "focus_area": focus_area,
        "selected_template": selected
    })

    return jsonify({
        "message": "[SUCCESS] Template customization completed successfully.",
        "selected_template": selected,
        "customization_questions": customization_qs
    })


# ---------- FINALIZE TEMPLATE ----------
@survey_bp.route("/finalize_template", methods=["GET", "POST"])
def finalize_template():
    data = extract_request_payload(request)
    final_template = data.get("final_template")
    if isinstance(final_template, str):
        try:
            import json
            final_template = json.loads(final_template)
        except Exception:
            final_template = None

    if not final_template or not isinstance(final_template, dict):
        return jsonify({"error": "Missing or invalid final_template", "message": "⚠️ Please select a template first to finalize."}), 400

    final_qs = final_template.get("questions")
    if not isinstance(final_qs, list) or len(final_qs) == 0:
        return jsonify({"error": "Empty questions", "message": "⚠️ Template must contain at least one valid question before finalizing."}), 400

    for idx, q in enumerate(final_qs):
        if not isinstance(q, dict) or not (q.get("question") or "").strip():
            return jsonify({"error": "Malformed question", "message": f"⚠️ Question {idx + 1} is empty or malformed."}), 400
        q_st = (q.get("scale_type") or "").strip().lower()
        if q_st not in ALLOWED_SCALE_TYPES:
            return jsonify({"error": "Invalid scale_type", "message": f"⚠️ Question {idx + 1} has invalid scale_type '{q_st}'."}), 400
        if q_st in ["radio", "mcq"]:
            opts = q.get("options")
            if not isinstance(opts, list) or len([o for o in opts if str(o).strip()]) < 2:
                return jsonify({"error": "Invalid options", "message": f"⚠️ Question {idx + 1} ({q_st}) must have at least 2 valid options."}), 400

    if (final_qs[0].get("scale_type") or "").lower() not in ["nps", "csat", "ces"]:
        return jsonify({"error": "Invalid Q1 primary metric", "message": "⚠️ First question must be NPS, CSAT, or CES."}), 400
    if len(final_qs) >= 2 and (final_qs[-1].get("scale_type") or "").lower() != "text":
        return jsonify({"error": "Missing Text final question", "message": "⚠️ Final question must be open-ended text."}), 400

    try:
        template_id, file_path = save_finalized_template(final_template)
    except Exception as e:
        print("[ERROR] Failed to save finalized template:", e)
        return jsonify({
            "error": "Storage Error",
            "message": "⚠️ Unable to save the finalized template. Please try again."
        }), 500
    print(f"[ACTION: finalize_template] template_id='{template_id}' path='{file_path}'")

    return jsonify({
        "message": "Template finalized successfully.",
        "template_id": template_id,
        "path": file_path
    })


@survey_bp.errorhandler(Exception)
def handle_unexpected_survey_error(err):
    print(f"[ERROR] Unhandled exception in survey_bp: {err}")
    return jsonify({
        "error": "Internal Server Error",
        "message": "⚠️ Something went wrong while processing your request. Please try again."
    }), 500


@survey_bp.route("/finalized_template/<template_id>", methods=["GET"])
def get_finalized_template(template_id: str):
    tpl, err = load_finalized_template(template_id)
    if err == "not_found":
        return jsonify({
            "error": "Template not found",
            "message": f"Finalized template '{template_id}' does not exist."
        }), 404
    if err == "corrupted":
        return jsonify({
            "error": "Corrupted template",
            "message": f"Finalized template '{template_id}' is malformed or unreadable."
        }), 500
    return jsonify({
        "template_id": template_id,
        "template": tpl
    }), 200



