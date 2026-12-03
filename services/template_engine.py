import random
import re
from config import ALLOWED_SCALE_TYPES


def build_clean_phrases(purpose: str = "", touchpoint: str = "", topic_hint: str = "") -> tuple[str, str]:
    """
    Derive short, natural, customer-facing (touchpoint_phrase, task_phrase)
    without leaking internal labels ('targeting ...', raw 'A / B' strings).
    """
    raw_tp = (touchpoint or "").strip()
    raw_purp = (purpose or "").strip()

    # Clean up raw 'A / B' labels by taking the primary part
    tp_clean = raw_tp.split("/")[0].strip() if raw_tp else ""
    purp_clean = raw_purp.split("/")[0].strip() if raw_purp else ""

    # Strip any internal 'for ... targeting ...' leakage if only topic_hint was passed
    if not tp_clean and not purp_clean and topic_hint:
        cleaned = re.sub(r"\btargeting\b.*$", "", topic_hint, flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"\bfor\b", "", cleaned, count=1, flags=re.IGNORECASE).strip()
        tp_clean = cleaned.split("/")[0].strip()

    tp_low = tp_clean.lower()
    purp_low = purp_clean.lower()

    if tp_low in ["mobile app", "app", "mobile app interface"]:
        if "checkout" in purp_low or "purchase" in purp_low:
            return ("checkout in the mobile app", "complete your purchase in the app")
        return ("our mobile app", "complete your intended task using our mobile app")
    if "website" in tp_low or "web" in tp_low:
        if "checkout" in purp_low or "purchase" in purp_low:
            return ("checkout on our website", "complete your purchase on the website")
        return ("our website", "find what you needed on our website")
    if "nurse" in tp_low:
        return ("your nurse consultation", "get the care you needed during your consultation")
    if "doctor" in tp_low or "consultation" in tp_low:
        return ("your doctor consultation", "get the care you needed during your consultation")
    if "it setup" in tp_low or "setup desk" in tp_low:
        return ("the IT Setup Desk", "complete your IT onboarding setup")
    if "store" in tp_low or "branch" in tp_low:
        return ("your recent store visit", "find what you needed during your visit")
    if "call center" in tp_low or "phone" in tp_low or "support" in tp_low:
        return ("our support team", "resolve your issue with our support team")

    if "review request" in tp_low:
        return ("the product review request", "submit your product review")
    if "social" in tp_low:
        return ("our social media channels", "interact with us on social media")
    if "email" in tp_low or "newsletter" in tp_low or "message" in tp_low:
        clean_tp = f"the {tp_clean.lower()}" if not tp_low.startswith(("the ", "our ", "your ")) else tp_clean.lower()
        return (clean_tp, f"understand and act on the information in {clean_tp}")

    if tp_clean:
        tp_lower = tp_clean.lower()
        tp_phrase = f"the {tp_lower}" if not tp_lower.startswith(("the ", "our ", "your ")) else tp_lower
        task_phrase = f"complete your {tp_lower}"
        return (tp_phrase, task_phrase)

    if purp_clean:
        return (f"your {purp_clean.lower()} experience", f"complete your {purp_clean.lower()}")

    return ("your recent experience", "complete your experience")


SURVEY_PATTERNS = {
    "nps": {
        "primary_type": "nps",
        "primary_scale": "0-10",
        "final_question": "What is the main reason for your recommendation score?",
    },
    "csat": {
        "primary_type": "csat",
        "primary_scale": "1-5",
        "final_question": "What is the main reason for your satisfaction rating?",
    },
    "ces": {
        "primary_type": "ces",
        "primary_scale": "1-7",
        "final_question": "What made completing your task easy or difficult?",
    },
    "general": {
        "primary_type": "csat",
        "primary_scale": "1-5",
        "final_question": "What is the main reason for your overall satisfaction rating?",
    },
}


def check_raw_template_compliance(template: dict, survey_type: str = "") -> dict:
    """
    Measure pre-enforcement compliance on raw LLM output before enforce_survey_pattern mutates it.
    Checks Q1 against the selected survey_type's expected primary metric.
    """
    qs = template.get("questions") if isinstance(template, dict) else []
    if not isinstance(qs, list):
        qs = []
    st_list = [(q.get("scale_type") or "").lower() for q in qs if isinstance(q, dict)]
    st = (survey_type or "general").lower()
    expected_primary = SURVEY_PATTERNS.get(st, SURVEY_PATTERNS["general"])["primary_type"]

    has_5_qs = len(qs) == 5
    q1_primary_correct = len(qs) > 0 and st_list[0] == expected_primary
    q_last_text = len(qs) > 0 and st_list[-1] == "text"
    mid_valid = all(s in ["rating", "csat", "ces", "radio", "mcq", "matrix"] for s in st_list[1:-1]) if len(qs) > 2 else False
    has_primary = q1_primary_correct or (expected_primary in st_list)
    return {
        "has_5_qs": has_5_qs,
        "q1_primary_correct": q1_primary_correct,
        "q_last_text": q_last_text,
        "mid_valid": mid_valid,
        "has_primary": has_primary,
        "all_passed": has_5_qs and q1_primary_correct and q_last_text and mid_valid and has_primary,
    }


def get_first_question_for_type(survey_type: str, topic_hint: str | None = None) -> dict:
    """
    First question + scale_type per survey type.
    NPS → 0–10 recommendation
    CSAT → 1–5 satisfaction
    CES → 1–5 ease/effort
    """
    topic = topic_hint or "your recent experience"

    if survey_type == "nps":
        return {
            "question": (
                f"On a scale of 0–10, how likely are you to recommend us to a friend or "
                f"colleague based on {topic}?"
            ),
            "scale_type": "nps"
        }
    if survey_type == "csat":
        return {
            "question": f"On a scale of 1–5, how satisfied are you with {topic}?",
            "scale_type": "csat"
        }
    if survey_type == "ces":
        return {
            "question": f"On a scale of 1–5, how easy was it for you to complete {topic}?",
            "scale_type": "ces"
        }

    return {
        "question": f"On a scale of 1–10, how satisfied are you with {topic}?",
        "scale_type": "rating"
    }


def infer_scale_type(question: str) -> str:
    """
    Infer *intent* of the question:
    - nps / csat / ces for numeric ratings
    - radio / mcq / matrix / file / text for others
    """
    q = (question or "").lower().strip()

    # ----- numeric rating intents -----
    if any(x in q for x in ["recommend", "likely to recommend", "nps"]):
        return "nps"
    if any(x in q for x in ["satisfied", "satisfaction", "rate your", "overall satisfaction"]):
        return "csat"
    if any(x in q for x in ["easy", "effort", "difficulty", "how easy"]):
        return "ces"

    # ----- yes/no / single choice -----
    if (q.startswith("did ") or q.startswith("do ") or q.startswith("does ") or
        q.startswith("is ") or q.startswith("are ") or q.startswith("was ") or
        "yes or no" in q or "yes/no" in q):
        return "radio"

    if any(x in q for x in ["which of the following", "choose one", "select one", "single best"]):
        return "radio"

    # ----- multiple choice -----
    if any(x in q for x in ["select all", "choose all", "multiple options", "check all that apply"]):
        return "mcq"

    # ----- matrix / comparison -----
    if any(x in q for x in ["rate the following", "rate each", "for each of the following", "across these"]):
        return "matrix"

    # ----- file upload -----
    if any(x in q for x in ["upload", "attach", "file", "document", "screenshot"]):
        return "file"

    return "text"


def normalize_template_scales(template: dict, forced_type: str):
    """
    Strict scale enforcement:
    - NPS → Only 'nps', 'radio', 'mcq', 'text','matrix' ,'file'
    - CSAT → Only 'csat', 'radio', 'mcq', 'text','matrix' ,'file'
    - CES → Only 'ces', 'radio', 'mcq', 'text','matrix' ,'file'
    - GENERAL → All ok
    """
    allowed_by_type = {
        "nps": ["nps", "radio", "mcq", "text", "matrix", "file"],
        "csat": ["csat", "radio", "mcq", "text", "matrix", "file"],
        "ces": ["ces", "radio", "mcq", "text", "matrix", "file"],
        "general": ALLOWED_SCALE_TYPES,
    }.get(forced_type, ALLOWED_SCALE_TYPES)

    for q in template.get("questions", []):
        inferred = infer_scale_type(q.get("question", ""))

        if inferred not in allowed_by_type:
            if forced_type == "nps":
                q["scale_type"] = "nps"
            elif forced_type == "csat":
                q["scale_type"] = "csat"
            elif forced_type == "ces":
                q["scale_type"] = "ces"
            else:
                q["scale_type"] = "text"
        else:
            q["scale_type"] = inferred

    return template


def get_domain_dynamic_radio_options(question_text: str = "", topic_hint: str = "") -> list:
    """
    Generates dynamic, industry and topic-tailored options for radio questions.
    Analyzes question text and topic keywords (e.g., E-commerce, Healthcare, Banking, Food, Education, Software, Travel).
    """
    q_lower = (question_text or "").lower()
    t_lower = (topic_hint or "").lower()
    combined = f"{q_lower} {t_lower}"

    # Try OpenAI dynamic option generation first
    try:
        from services.ai_service import generate_dynamic_radio_options_with_openai
        ai_opts = generate_dynamic_radio_options_with_openai(question_text, topic_hint)
        if ai_opts and isinstance(ai_opts, list) and len(ai_opts) >= 2:
            return ai_opts
    except Exception as e:
        print("[WARNING] AI option generation fallback to heuristic:", e)


    # E-commerce / Retail / Delivery / Product
    if any(k in combined for k in ["delivery", "shipping", "courier", "dispatch", "order"]):
        if "time" in q_lower or "how fast" in q_lower or "when" in q_lower:
            return ["Same day delivery", "1–2 business days", "3–5 business days", "More than a week"]
        return ["Home Delivery", "Store Pickup / Click & Collect", "Locker Pickup", "Express Shipping"]

    if any(k in combined for k in ["return", "refund", "exchange"]):
        return ["Defective / Damaged item", "Wrong size / color", "Item not as described", "Changed mind"]

    if any(k in combined for k in ["shop", "store", "buy", "purchase", "e-commerce", "ecommerce", "retail"]):
        if "channel" in q_lower or "where" in q_lower or "how did you" in q_lower:
            return ["Online Website", "Mobile App", "Physical Store", "Social Media Marketplace"]
        return ["Very convenient", "Moderately convenient", "Difficult", "Extremely difficult"]

    # Food / Restaurant / Café / Dining
    if any(k in combined for k in ["food", "restaurant", "cafe", "café", "dining", "meal", "order", "eat", "menu", "pizza", "burger"]):
        if "channel" in q_lower or "how" in q_lower or "order" in q_lower:
            return ["Dine-in", "Takeaway / Pickup", "Home Delivery", "Drive-thru"]
        if "time" in q_lower or "meal" in q_lower:
            return ["Breakfast", "Lunch", "Dinner", "Snack / Beverages"]
        return ["Food Taste & Quality", "Portion Size", "Packaging & Hygiene", "Delivery Speed"]

    # Healthcare / Hospital / Clinic / Medical
    if any(k in combined for k in ["health", "hospital", "clinic", "medical", "doctor", "patient", "nurse", "pharmacy"]):
        if "department" in q_lower or "who" in q_lower or "staff" in q_lower:
            return ["Doctor / Specialist", "Nursing Staff", "Reception / Front Desk", "Billing & Insurance"]
        if "type" in q_lower or "channel" in q_lower or "visit" in q_lower:
            return ["In-person Clinic Visit", "Telehealth / Video Consultation", "Emergency Room", "Pharmacy / Lab"]
        return ["Fully recovered", "Significantly improved", "No change", "Needs follow-up"]


    # Banking / Finance / Payments / Billing
    if any(k in combined for k in ["bank", "banking", "finance", "payment", "billing", "loan", "card", "atm", "account"]):
        if "channel" in q_lower or "how" in q_lower:
            return ["Mobile Banking App", "Online Web Portal", "ATM", "Branch Visit", "Phone Customer Care"]
        if "payment" in q_lower or "method" in q_lower:
            return ["Credit / Debit Card", "UPI / Instant Transfer", "Net Banking", "Cash on Delivery / Cash"]
        return ["Instant / Immediate", "Within 24 hours", "2–3 business days", "Delayed / Over 3 days"]

    # Education / Learning / Course / School / Student
    if any(k in combined for k in ["education", "school", "university", "college", "course", "learning", "student", "teacher"]):
        if "mode" in q_lower or "how" in q_lower:
            return ["Online / Remote", "In-person Classroom", "Hybrid / Blended Learning"]
        return ["Video Lectures", "Interactive Assignments", "Reading Materials", "Live Sessions / Webinars"]

    # Software / App / SaaS / Tech Support
    if any(k in combined for k in ["app", "software", "website", "system", "tech", "laptop", "repair", "device"]):
        if "device" in q_lower or "platform" in q_lower:
            return ["Mobile App (iOS/Android)", "Desktop / Laptop Web", "Tablet", "In-Store Kiosk"]
        if "issue" in q_lower or "problem" in q_lower:
            return ["Login / Password Issue", "Navigation / UI Confusion", "System Lag / Slow Speed", "Payment Error"]

    # Travel / Hotel / Stay / Transport
    if any(k in combined for k in ["hotel", "travel", "flight", "booking", "trip", "stay", "room"]):
        if "purpose" in q_lower or "type" in q_lower:
            return ["Business Trip", "Leisure / Vacation", "Family Trip", "Solo Travel"]
        return ["Direct Hotel Website", "Mobile App", "Third-party Agent (OTA)", "Walk-in Desk"]

    # Frequency questions across any industry
    if any(k in q_lower for k in ["how often", "frequency", "how frequently", "how many times"]):
        return ["Daily", "2–3 times a week", "Monthly", "Rarely / First time"]

    # Default Yes/No/Partially for direct binary questions
    if q_lower.startswith(("did ", "do ", "does ", "is ", "are ", "was ", "were ", "have ", "has ", "can ")):
        return ["Yes, completely", "Partially", "No, not at all"]

    # Fallback balanced industry single choice options
    return ["Exceeded expectations", "Met expectations", "Below expectations", "Uncertain"]


def build_nps_subject(
    touchpoint: str = "",
    touchpoint_phrase: str = "",
    purpose: str = "",
    audience: str = "",
) -> str:
    """
    Resolve the recommendable entity for Q1 NPS, distinguishing between:
    1. The entity being recommended (company, store, clinic, hospital, doctor, care team, etc.).
    2. The interaction being evaluated (consultation, checkout, onboarding, account manager interaction).
    3. The communication channel used to collect feedback (portal, email, call center, support ticket).
    """
    tp_low = f"{touchpoint} {touchpoint_phrase}".lower().strip()
    purp_low = (purpose or "").lower().strip()
    aud_low = (audience or "").lower().strip()
    ctx_low = f"{tp_low} {purp_low} {aud_low}".strip()

    # 1. Healthcare: context-aware targets (hospital, clinic, care team, or doctor only when explicit)
    if "hospital" in ctx_low:
        return "our hospital"
    if "nurse" in tp_low or "care team" in ctx_low:
        if any(w in purp_low for w in ["care team", "nurse", "nursing", "staff", "caregiver", "bedside"]):
            return "our care team"
        return "our clinic"
    if "doctor" in tp_low or "physician" in tp_low:
        if any(w in purp_low for w in ["doctor", "physician", "specialist", "provider"]):
            return "this doctor"
        return "our clinic"
    if any(w in ctx_low for w in ["clinic", "patient", "prescription", "reception check-in"]) or "consultation" in tp_low:
        return "our clinic"

    # 2. E-commerce / Retail store (brand/company-level purpose overrides store-level target)
    if any(w in purp_low for w in ["brand", "company"]):
        return "our company"
    if any(w in tp_low for w in ["store", "branch", "checkout"]) or any(w in ctx_low for w in ["e-commerce", "ecommerce", "online store", "retail"]):
        return "our store"

    # 3. Digital channels (mobile app defaults to our mobile app unless purpose is company/brand loyalty)
    if "mobile app" in tp_low or tp_low.strip() == "app":
        if any(w in purp_low for w in ["brand", "company", "loyalty", "relationship"]):
            return "our company"
        return "our mobile app"
    if "website" in tp_low or "online portal" in tp_low or "portal" in tp_low:
        if any(w in purp_low for w in ["portal", "website", "self-service", "platform"]):
            return "our online portal" if "portal" in tp_low else "our website"
        return "our company"

    # 4. IT Setup / internal service desks
    if "it setup" in tp_low or "setup desk" in tp_low:
        return "the IT Setup Desk"

    # 5. Product-specific review/feedback
    if "product" in tp_low and any(w in tp_low for w in ["review", "feedback", "quality", "request"]):
        return "our products and services"

    # 6. Interaction, communication channel, process, or study touchpoints -> default to our company
    non_entity_nouns = [
        "request", "form", "email", "claim", "application", "dispute",
        "survey", "ticket", "onboarding", "checkout", "billing", "payment",
        "delivery", "engagement", "interaction", "experience", "process", "flow",
        "assessment", "evaluation", "study", "analysis", "account manager",
        "call center", "call centre", "chat", "support", "training", "orientation",
        "mentorship", "meeting", "follow-up", "feedback", "communication",
    ]
    if any(w in tp_low for w in non_entity_nouns):
        return "our company"

    cleaned = re.split(r"\s+-\s+|\s*/\s*", (touchpoint_phrase or touchpoint or "").strip())[-1].strip()
    if not cleaned or "targeting" in cleaned.lower():
        return "our company"
    return cleaned.lower() if cleaned.lower().startswith(("the ", "our ", "your ")) else cleaned


def _stem_for_scale(scale_type: str, touchpoint_phrase: str, task_phrase: str, topic_hint: str = "") -> dict:
    """Return a clean, customer-facing question dict with aligned stem and scale_type."""
    if scale_type == "csat":
        return {
            "question": f"How satisfied are you with your overall experience of {touchpoint_phrase}?",
            "scale_type": "csat",
        }
    if scale_type == "ces":
        return {
            "question": f"How easy was it to {task_phrase}?",
            "scale_type": "ces",
        }
    if scale_type == "radio":
        q_r = f"Did {touchpoint_phrase} meet your expectations?"
        return {
            "question": q_r,
            "scale_type": "radio",
            "options": get_domain_dynamic_radio_options(q_r, topic_hint or touchpoint_phrase),
        }
    return {
        "question": f"How would you rate {touchpoint_phrase}?",
        "scale_type": "rating",
    }


def _align_type_and_stem(q: dict) -> None:
    """Ensure question wording and scale_type agree (check 'how easy' before 'satisfied')."""
    st = (q.get("scale_type") or "").lower()
    low = (q.get("question") or "").lower()
    if any(w in low for w in ["how easy", "easy was it", "how effortless"]):
        q["scale_type"] = "ces"
    elif st in ["rating", "ces"] and any(w in low for w in ["satisfied", "satisfaction"]):
        q["scale_type"] = "csat"
    elif st == "ces" and ("rate " in low or "how would you rate" in low) and "easy" not in low:
        q["scale_type"] = "rating"


def align_title_to_questions(template: dict) -> None:
    """Ensure any 'Prefix: Keyword1 and Keyword2' title matches keywords actually in the questions."""
    title = (template.get("title") or "").strip()
    qs = template.get("questions") or []
    if ":" not in title or len(qs) < 3:
        return
    prefix, suffix = title.split(":", 1)
    q_blob = " ".join((q.get("question") or "").lower() for q in qs)
    stop = {"and", "or", "the", "of", "for", "with", "your"}
    keywords = [w for w in re.findall(r"[a-z]+", suffix.lower()) if w not in stop and len(w) > 2]
    if keywords and all(k in q_blob for k in keywords):
        return
    # Derive accurate angle from actual middle question types/words
    angles = []
    if any((q.get("scale_type") or "").lower() == "csat" for q in qs[1:-1]):
        angles.append("Satisfaction")
    if any((q.get("scale_type") or "").lower() == "ces" for q in qs[1:-1]):
        angles.append("Ease")
    if any("clarity" in (q.get("question") or "").lower() for q in qs[1:-1]):
        angles.append("Clarity")
    elif any((q.get("scale_type") or "").lower() == "rating" for q in qs[1:-1]):
        angles.append("Quality")
    if any((q.get("scale_type") or "").lower() == "mcq" for q in qs[1:-1]):
        angles.append("Issues")
    if len(angles) >= 2:
        template["title"] = f"{prefix.strip()}: {angles[0]} and {angles[1]}"
    elif len(angles) == 1:
        template["title"] = f"{prefix.strip()}: {angles[0]}"


def _is_overall_question(q_text: str) -> bool:
    low = (q_text or "").lower()
    return any(p in low for p in [
        "overall experience", "overall satisfaction", "overall quality",
        "overall service", "meet your expectations", "rate your overall", "rate the overall"
    ])


_SCALE_RANGES = {"nps": "0-10", "csat": "1-5", "rating": "1-5", "ces": "1-7"}
_SCALE_LABELS_MAP = {
    "nps": {"min": "0 = Not at all likely", "max": "10 = Extremely likely"},
    "csat": {"min": "1 = Very dissatisfied", "max": "5 = Very satisfied"},
    "rating": {"min": "1 = Very poor", "max": "5 = Excellent"},
    "ces": {"min": "1 = Very difficult", "max": "7 = Very easy"},
}


def _contextual_scale_labels(st: str, q_text: str) -> dict:
    """Return scale_labels aligned to both scale_type and question wording."""
    low = (q_text or "").lower()
    if st in ("csat", "rating"):
        if "expectation" in low:
            return {"min": "1 = Fell far below expectations", "max": "5 = Exceeded expectations"}
        if "clear" in low or "clarity" in low:
            return {"min": "1 = Very unclear", "max": "5 = Very clear"}
        if "helpful" in low or "useful" in low:
            return {"min": "1 = Not at all helpful", "max": "5 = Extremely helpful"}
        if "reliable" in low or "reliability" in low:
            return {"min": "1 = Very unreliable", "max": "5 = Very reliable"}
    return _SCALE_LABELS_MAP[st]


def apply_question_metadata(q: dict, topic: str = "") -> dict:
    """
    Attach scale_range / context-aligned scale_labels for scored types,
    ensure mcq questions have clean non-redundant options + '(Select all that apply)',
    and normalize radio options.
    """
    st = (q.get("scale_type") or "").lower()
    if st in _SCALE_RANGES:
        q["scale_range"] = _SCALE_RANGES[st]
        q["scale_labels"] = _contextual_scale_labels(st, q.get("question", ""))
    else:
        q.pop("scale_range", None)
        q.pop("scale_labels", None)

    if st == "mcq":
        raw_opts = [str(o).strip() for o in (q.get("options") or []) if str(o).strip()]
        # Remove redundant 'No issues...' / 'No challenges...' when 'None' / 'None of the above' is appended
        filtered = []
        seen = set()
        for o in raw_opts:
            ol = o.lower()
            if ol in ("none", "none of the above", "no issues", "no issues encountered", "no challenges", "no challenges faced", "no problems", "no barriers"):
                continue
            if ol not in seen:
                filtered.append(o)
                seen.add(ol)
        if not filtered:
            filtered = ["Speed & performance", "Ease of use", "Communication & clarity", "Other"]

        q_txt = (q.get("question") or "").strip()
        q_low = q_txt.lower()
        is_positive_mcq = (
            any(p in q_low for p in ("met your expectations", "stood out", "liked", "appreciated", "worked well", "valued", "most satisfied", "most helpful"))
            and not any(n in q_low for n in ("issue", "problem", "difficult", "missing", "unclear", "defect", "challenge", "barrier", "improve"))
        )
        filtered.append("None of the above" if is_positive_mcq else "None")
        q["options"] = filtered

        if q_txt and "(select all that apply)" not in q_low:
            q["question"] = f"{q_txt} (Select all that apply)"
    elif st == "radio" and not q.get("options"):
        q["options"] = get_domain_dynamic_radio_options(q.get("question", ""), topic)
    return q


def validate_and_fix_question(
    q: dict,
    idx: int,
    total_len: int,
    seen_texts: set,
    touchpoint_phrase: str,
    task_phrase: str,
    topic: str,
    purpose: str = "",
    audience: str = "",
) -> dict:
    """
    Per-question validation layer:
    Checks non-empty text, internal leakage ('targeting', ' / '), type-wording agreement,
    duplication within the template, and valid options. Repairs only the failing question.
    """
    q_text = (q.get("question") or "").strip() if isinstance(q, dict) else ""
    st = (q.get("scale_type") or "").strip().lower() if isinstance(q, dict) else ""

    has_leak = bool(re.search(r"\btargeting\b", q_text, re.IGNORECASE)) or (" / " in q_text)
    has_bad_phrase = any(
        p in q_text.lower()
        for p in ["complete customer satisfaction", "complete overall experience", "quality of ease"]
    )
    norm = re.sub(r"[^a-z0-9 ]", "", q_text.lower()).strip()
    is_dup = bool(norm) and norm in seen_texts and 0 < idx < total_len - 1

    if not q_text or len(q_text) < 8 or has_leak or has_bad_phrase or is_dup:
        if idx == 0:
            q = {
                "question": f"On a scale of 0–10, how likely are you to recommend {build_nps_subject(topic, touchpoint_phrase, purpose=purpose, audience=audience)} to a friend or colleague?",
                "scale_type": "nps",
            }
        elif idx == total_len - 1:
            q = {"question": "What is the main reason for your recommendation score?", "scale_type": "text"}
        else:
            fallback_cycle = ["csat", "ces", "rating", "radio"]
            chosen = fallback_cycle[idx % len(fallback_cycle)]
            q = _stem_for_scale(chosen, touchpoint_phrase, task_phrase, topic)
    else:
        _align_type_and_stem(q)

    norm_final = re.sub(r"[^a-z0-9 ]", "", (q.get("question") or "").lower()).strip()
    if norm_final:
        seen_texts.add(norm_final)
    return q


def enforce_survey_pattern(
    template: dict,
    topic_hint: str = "",
    default_max: int = 5,
    survey_type: str = "",
    touchpoint_phrase: str = "",
    task_phrase: str = "",
    purpose: str = "",
    audience: str = "",
    touchpoint: str = "",
) -> dict:
    """
    Enforces strict structural and semantic rules on survey templates:
    1. Default template length is 5 questions (unless customized).
    2. Q1 is NPS ('nps'), Q_last is Text ('text') asking for the main reason for the score.
    3. Clean customer-facing stems (no leaked internal 'targeting ...' or raw 'A / B' strings).
    4. Type and wording always agree ('How satisfied...' -> csat, 'How easy...' -> ces).
    5. Primary metric for survey_type is present (csat -> overall csat, ces -> task effort ces).
    6. Issues questions use multi-select ('mcq') with mutually exclusive options + 'None'.
    7. No duplicate overall question inside a single template.
    """
    questions = template.get("questions", [])
    if not isinstance(questions, list):
        questions = []

    if not touchpoint_phrase or not task_phrase:
        tp_auto, task_auto = build_clean_phrases(topic_hint=topic_hint)
        touchpoint_phrase = touchpoint_phrase or tp_auto
        task_phrase = task_phrase or task_auto

    topic = topic_hint or touchpoint_phrase
    allowed_middle_scales = ["rating", "csat", "ces", "radio", "mcq"]
    target_count = min(10, max(2, default_max))

    # Step 1: Ensure question count matches target_count using clean stems
    filler_cycle = ["csat", "ces", "rating", "radio"]
    while len(questions) < target_count:
        r_scale = filler_cycle[len(questions) % len(filler_cycle)]
        questions.append(_stem_for_scale(r_scale, touchpoint_phrase, task_phrase, topic))
    if len(questions) > target_count:
        questions = questions[:target_count]

    # Step 2: Ensure Question 1 (index 0) matches the selected survey_type's primary metric
    st_req = (survey_type or "general").lower()
    pattern_cfg = SURVEY_PATTERNS.get(st_req, SURVEY_PATTERNS["general"])
    expected_q1_type = pattern_cfg["primary_type"]

    if expected_q1_type == "csat":
        standard_q1 = {
            "question": f"How satisfied are you with your overall experience of {touchpoint_phrase}?",
            "scale_type": "csat",
        }
    elif expected_q1_type == "ces":
        standard_q1 = {
            "question": f"How easy was it to {task_phrase}?",
            "scale_type": "ces",
        }
    else:
        nps_subj = build_nps_subject(touchpoint or topic, touchpoint_phrase, purpose=purpose, audience=audience)
        standard_q1 = {
            "question": f"On a scale of 0–10, based on your recent experience, how likely are you to recommend {nps_subj} to a friend or colleague?",
            "scale_type": "nps",
        }

    if (questions[0].get("scale_type") or "").lower() != expected_q1_type:
        q1_idx = next((i for i, q in enumerate(questions) if (q.get("scale_type") or "").lower() == expected_q1_type), -1)
        if q1_idx > 0:
            questions.insert(0, questions.pop(q1_idx))
        else:
            questions[0] = standard_q1
    elif expected_q1_type == "nps":
        q1_text_cur = questions[0].get("question") or ""
        if ("0–10" not in q1_text_cur and "0-10" not in q1_text_cur) or nps_subj.lower() not in q1_text_cur.lower():
            questions[0]["question"] = standard_q1["question"]

    # Step 3: Ensure Last Question (index -1) is Text and matches the survey_type's follow-up context
    expected_final_q = pattern_cfg["final_question"]
    standard_text_q = {
        "question": expected_final_q,
        "scale_type": "text",
    }
    if (questions[-1].get("scale_type") or "").lower() != "text":
        text_idx = next((i for i in range(len(questions) - 1, 0, -1) if (questions[i].get("scale_type") or "").lower() == "text"), -1)
        if text_idx > 0:
            questions.append(questions.pop(text_idx))
        else:
            questions[-1] = standard_text_q

    last_low = (questions[-1].get("question") or "").lower()
    if expected_q1_type == "csat" and "satisfaction" not in last_low:
        questions[-1]["question"] = expected_final_q
    elif expected_q1_type == "ces" and not any(w in last_low for w in ["easy", "difficult", "effort"]):
        questions[-1]["question"] = expected_final_q
    elif expected_q1_type == "nps" and ("reason" not in last_low or "recommendation score" not in last_low):
        questions[-1]["question"] = expected_final_q

    # Step 4: Per-question validation & repair for middle questions (index 1 to len-2)
    seen_q_texts = {re.sub(r"[^a-z0-9 ]", "", (questions[0].get("question") or "").lower()).strip()}
    for i in range(1, len(questions) - 1):
        q = questions[i]
        st = q.get("scale_type")
        q_text = (q.get("question") or "").strip()

        if st in ["nps", "text"]:
            inferred = infer_scale_type(q_text)
            if inferred in allowed_middle_scales:
                q["scale_type"] = inferred
                if inferred in ["radio", "mcq"] and not q.get("options"):
                    q["options"] = get_domain_dynamic_radio_options(q_text, topic)
            else:
                questions[i] = _stem_for_scale(
                    random.choice(["csat", "ces", "rating", "radio"]),
                    touchpoint_phrase, task_phrase, topic
                )
        questions[i] = validate_and_fix_question(
            questions[i], i, len(questions), seen_q_texts, touchpoint_phrase, task_phrase, topic
        )

        # Convert mixed yes/no + issue-type questions into clean multi-select ('mcq')
        q_cur = questions[i]
        q_cur_low = (q_cur.get("question") or "").lower()
        opts_cur = [str(o).lower() for o in (q_cur.get("options") or [])]
        if ("issue" in q_cur_low or "problem" in q_cur_low) and any("yes" in o for o in opts_cur) and len(opts_cur) >= 3:
            q_cur["question"] = "Which issues did you encounter?"
            q_cur["scale_type"] = "mcq"
            if any(k in (topic + " " + touchpoint_phrase).lower() for k in ["checkout", "payment", "app", "website"]):
                q_cur["options"] = ["Technical issue", "Payment issue", "Discount or coupon problem", "Other", "None"]
            else:
                q_cur["options"] = ["Process delay", "Technical issue", "Unclear instructions", "Other", "None"]

    # Step 5: Deduplicate overall questions within a template (preserving Q0 primary)
    overall_indices = [i for i in range(1, len(questions) - 1) if _is_overall_question(questions[i].get("question", ""))]
    if len(overall_indices) > 1:
        keep_idx = overall_indices[0]
        for i in overall_indices:
            if i != keep_idx:
                questions[i] = {
                    "question": f"How would you rate the clarity and helpfulness of {touchpoint_phrase}?",
                    "scale_type": "rating",
                }

    # Step 6: Enforce final strict Q0 and Q_last scale types
    questions[0]["scale_type"] = expected_q1_type
    questions[-1]["scale_type"] = "text"

    # Step 8: Ensure radio/mcq options exist, add multi-select cue on mcq, & attach scale_range
    generic_sets = [
        {"yes", "no", "not sure"},
        {"option 1", "option 2", "option 3"},
        {"yes", "no"}
    ]
    for q in questions:
        st = (q.get("scale_type") or "").lower()
        if st == "radio":
            raw_opts = [str(o).strip() for o in q.get("options", []) if str(o).strip()]
            opts_set = set(o.lower() for o in raw_opts)
            if not raw_opts or opts_set in generic_sets:
                q["options"] = get_domain_dynamic_radio_options(q.get("question", ""), topic)
            else:
                q["options"] = raw_opts
        apply_question_metadata(q, topic=topic)

    # Clean mechanical '- Template N' suffixes and align title keywords to actual questions
    if isinstance(template.get("title"), str):
        template["title"] = re.sub(r"\s*[-–—:]\s*Template\s*\d+\s*$", "", template["title"], flags=re.IGNORECASE).strip()
        align_title_to_questions(template)

    template["questions"] = questions
    return template


def ensure_template_distinctness(
    templates: list,
    touchpoint_phrase: str = "your recent experience",
    task_phrase: str = "complete your experience",
    topic_hint: str = "",
    survey_type: str = "",
    purpose: str = "",
    audience: str = "",
    touchpoint: str = "",
) -> list:
    """
    Ensure templates in the same scenario are meaningfully distinct:
    - Vary Q1 NPS phrasing across templates.
    - Replace middle questions (Q2-Q4) that duplicate another template's question
      with alternative stems so at least 3 of 5 questions differ across templates,
      while preserving the primary metric for survey_type.
    """
    if len(templates) < 2:
        return templates

    st_req = (survey_type or "general").lower()
    expected_q1_type = SURVEY_PATTERNS.get(st_req, SURVEY_PATTERNS["general"])["primary_type"]
    nps_entity = build_nps_subject(
        touchpoint=touchpoint or topic_hint,
        touchpoint_phrase=touchpoint_phrase,
        purpose=purpose,
        audience=audience,
    )
    audience_ref = "a friend or family member" if "doctor" in nps_entity.lower() else "a friend or colleague"
    if expected_q1_type == "csat":
        q1_variants = [
            f"How satisfied are you with your overall experience of {touchpoint_phrase}?",
            f"Overall, how satisfied are you with {touchpoint_phrase}?",
            f"Taking everything into account, how satisfied are you overall with {touchpoint_phrase}?",
        ]
    elif expected_q1_type == "ces":
        q1_variants = [
            f"How easy was it to {task_phrase}?",
            f"How easy was it to navigate {touchpoint_phrase}?",
            f"Overall, how easy was it to complete your task with {touchpoint_phrase}?",
        ]
    else:
        q1_variants = [
            f"On a scale of 0–10, based on your overall experience, how likely are you to recommend {nps_entity} to {audience_ref}?",
            f"On a scale of 0–10, how likely are you to recommend {nps_entity} to others?",
            f"On a scale of 0–10, how likely are you to recommend {nps_entity} based on your experience?",
        ]
    alt_pool = [
        {"question": f"How satisfied are you with your overall experience of {touchpoint_phrase}?", "scale_type": "csat", "scale_range": "1-5"},
        {"question": f"Overall, how satisfied are you with {touchpoint_phrase}?", "scale_type": "csat", "scale_range": "1-5"},
        {"question": f"Taking everything into account, how satisfied are you overall with {touchpoint_phrase}?", "scale_type": "csat", "scale_range": "1-5"},
        {
            "question": (
                f"How satisfied are you with the relevance of the information in {touchpoint_phrase}?"
                if any(w in touchpoint_phrase.lower() for w in ["email", "message", "newsletter"])
                else f"How satisfied are you with the speed and responsiveness of {touchpoint_phrase}?"
            ),
            "scale_type": "csat",
            "scale_range": "1-5",
        },
        {"question": f"How easy was it to {task_phrase}?", "scale_type": "ces", "scale_range": "1-7"},
        {"question": f"How easy was it to navigate {touchpoint_phrase}?", "scale_type": "ces", "scale_range": "1-7"},
        {"question": f"How would you rate the clarity of information during {touchpoint_phrase}?", "scale_type": "rating", "scale_range": "1-5"},
        {"question": f"How would you rate the overall quality of {touchpoint_phrase}?", "scale_type": "rating", "scale_range": "1-5"},
        {
            "question": f"Did {touchpoint_phrase} meet your expectations?",
            "scale_type": "radio",
            "options": get_domain_dynamic_radio_options(f"Did {touchpoint_phrase} meet your expectations?", topic_hint or touchpoint_phrase),
        },
        {
            "question": "Which issues did you encounter? (Select all that apply)",
            "scale_type": "mcq",
            "options": ["Technical issue", "Process delay", "Unclear instructions", "Other", "None"],
        },
    ]

    raw_domain = (touchpoint or purpose or "").split("/")[0].strip()
    raw_domain = re.sub(r"\btargeting\b.*$", "", raw_domain, flags=re.IGNORECASE).strip()
    domain_prefix = raw_domain.title() if raw_domain and len(raw_domain) <= 35 else ""
    generic_approaches = {"overall experience", "quality assessment", "feedback and improvement"}

    seen_titles = set()
    seen_q1 = set()
    seen_mid_questions = set()
    for idx, tpl in enumerate(templates):
        cur_title = (tpl.get("title") or "").strip()
        title_norm = cur_title.lower()
        if domain_prefix and title_norm in generic_approaches:
            cur_title = f"{domain_prefix}: {cur_title}"
            tpl["title"] = cur_title
            title_norm = cur_title.lower()
        if not title_norm or title_norm in seen_titles:
            approach = (tpl.get("approach") or ["Overall Experience", "Quality Assessment", "Feedback and Improvement"][idx % 3]).strip()
            if ":" in cur_title:
                cur_title = f"{cur_title.split(':', 1)[0].strip()}: {approach}"
            elif domain_prefix:
                cur_title = f"{domain_prefix}: {approach}"
            else:
                cur_title = approach
            tpl["title"] = cur_title
            title_norm = cur_title.lower()
        seen_titles.add(title_norm)

        qs = tpl.get("questions", [])
        if not qs:
            continue
        if (qs[0].get("scale_type") or "").lower() == expected_q1_type:
            q1_raw = qs[0].get("question") or ""
            q1_norm = re.sub(r"[^a-z0-9 ]", "", q1_raw.lower()).strip()
            nps_needs_fix = (
                expected_q1_type == "nps"
                and (("0–10" not in q1_raw and "0-10" not in q1_raw) or nps_entity.lower() not in q1_raw.lower())
            )
            if not q1_norm or q1_norm in seen_q1 or nps_needs_fix:
                qs[0]["question"] = q1_variants[idx % len(q1_variants)]
                q1_norm = re.sub(r"[^a-z0-9 ]", "", qs[0]["question"].lower()).strip()
            seen_q1.add(q1_norm)

        for qi in range(1, len(qs) - 1):
            norm = re.sub(r"[^a-z0-9 ]", "", (qs[qi].get("question") or "").lower()).strip()
            if norm in seen_mid_questions:
                cur_scale = (qs[qi].get("scale_type") or "").lower()
                cur_low = (qs[qi].get("question") or "").lower()
                other_scales = [(qs[k].get("scale_type") or "").lower() for k in range(1, len(qs) - 1) if k != qi]
                must_keep_scale = cur_scale if (cur_scale == st_req and cur_scale not in other_scales) else None
                must_keep_overall = (st_req == "csat" and cur_scale == "csat" and "overall" in cur_low)

                if must_keep_overall:
                    ordered_pool = [c for c in alt_pool if c["scale_type"] == "csat" and "overall" in c["question"].lower()]
                elif must_keep_scale:
                    ordered_pool = [c for c in alt_pool if c["scale_type"] == must_keep_scale]
                else:
                    has_overall_already = any(_is_overall_question(qs[k].get("question", "")) for k in range(1, len(qs) - 1) if k != qi)
                    ordered_pool = [c for c in alt_pool if not (has_overall_already and _is_overall_question(c["question"]))]
                for cand in ordered_pool:
                    cand_norm = re.sub(r"[^a-z0-9 ]", "", cand["question"].lower()).strip()
                    if cand_norm not in seen_mid_questions:
                        qs[qi] = dict(cand)
                        norm = cand_norm
                        break
            seen_mid_questions.add(norm)
        if st_req == "general" and len(qs) >= 2:
            general_q5_variants = [
                "What is the main reason for your overall satisfaction rating?",
                "Which aspect of the experience needs the most improvement?",
                "What one change would most improve your experience?",
            ]
            qs[-1] = {
                "question": general_q5_variants[idx % len(general_q5_variants)],
                "scale_type": "text",
            }
    return templates


def build_fallback_templates(survey_type: str, user_input: str) -> list:
    """
    Production fallback template engine in case of OpenAI API limits or outages.
    """
    topic = user_input or "our services"
    st_upper = (survey_type or "general").upper()
    nps_q = {
        "question": f"On a scale of 0–10, how likely are you to recommend us to a friend or colleague based on {topic}?",
        "scale_type": "nps"
    }
    fallback_templates = [
        {
            "title": f"Quick {st_upper} Pulse Check - {topic.title()}",
            "purpose": f"Quick pulse check survey for {topic}",
            "duration": "2 mins",
            "questions": [
                nps_q,
                {"question": f"How clear and easy to understand was the information provided about {topic}?", "scale_type": "rating"},
                {"question": "Did you encounter any issues during your experience?", "scale_type": "radio", "options": ["Yes", "No", "Not sure"]},
                {"question": "How likely are you to continue using our services?", "scale_type": "rating"},
                {"question": "What improvements or suggestions do you have for us?", "scale_type": "text"}
            ]
        },
        {
            "title": f"Standard {st_upper} Survey - {topic.title()}",
            "purpose": f"Capture balanced feedback related to {topic}",
            "duration": "2–2.5 mins",
            "questions": [
                nps_q,
                {"question": "How satisfied are you with the overall speed and quality of service?", "scale_type": "csat"},
                {"question": "Were your expectations met during this interaction?", "scale_type": "radio", "options": ["Yes", "No", "Partially"]},
                {"question": "How easy was it to complete your transaction or request?", "scale_type": "ces"},
                {"question": "Please share any additional comments or ideas.", "scale_type": "text"}
            ]
        },
        {
            "title": f"Core {st_upper} Feedback - {topic.title()}",
            "purpose": f"Core evaluation survey for {topic}",
            "duration": "2 mins",
            "questions": [
                nps_q,
                {"question": "How would you rate the overall quality of service?", "scale_type": "rating"},
                {"question": "How satisfied are you with the support provided?", "scale_type": "csat"},
                {"question": "Which aspect of our service stood out most to you?", "scale_type": "mcq", "options": ["Quality", "Speed", "Reliability", "Support"]},
                {"question": "Is there anything specific we could do to improve your overall experience?", "scale_type": "text"}
            ]
        }
    ]
    return [enforce_survey_pattern(t, topic, default_max=5, survey_type=survey_type) for t in fallback_templates]
