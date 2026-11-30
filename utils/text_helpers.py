import json
import re


def extract_json_array(text: str):
    """
    Robust JSON array extractor from model output.
    """
    if not text:
        raise ValueError("Empty text received from model")

    # Clean markdown code blocks if present
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"```$", "", cleaned, flags=re.MULTILINE).strip()

    # Try parsing cleaned text directly
    try:
        data = json.loads(cleaned)
        if isinstance(data, list):
            return data
    except Exception:
        pass

    # Fallback to regex matching
    m = re.search(r"\[\s*\{.*\}\s*\]", cleaned, re.DOTALL)
    if not m:
        m = re.search(r"\[.*\]", cleaned, re.DOTALL)
    if not m:
        raise ValueError("No JSON array found in model response")

    raw_match = m.group().strip()
    try:
        return json.loads(raw_match)
    except Exception:
        # Try cleaning trailing commas before ] or }
        fixed = re.sub(r",\s*([\]}])", r"\1", raw_match)
        return json.loads(fixed)


def normalize_survey_type(raw: str | None) -> str | None:
    """
    Exact normalized mapping for explicit user/UI survey_type selections.
    Returns 'nps', 'csat', 'ces', 'general', or None.
    """
    if not raw or not isinstance(raw, str):
        return None
    val = re.sub(r"\s+", " ", raw.strip().lower())
    exact_map = {
        "nps": "nps",
        "net promoter": "nps",
        "net promoter score": "nps",
        "csat": "csat",
        "customer satisfaction": "csat",
        "ces": "ces",
        "customer effort": "ces",
        "customer effort score": "ces",
        "general": "general",
        "not sure": "general",
        "general / not sure": "general",
        "general/not sure": "general",
    }
    return exact_map.get(val)


def clamp_duration(duration: str | None) -> str:
    """
    Force duration within ~2–2.5 minutes.
    """
    if not duration:
        return "2–2.5 mins"
    d = duration.lower()
    if any(x in d for x in ["2–2.5", "2-2.5", "2 to 2.5"]):
        return duration
    return "2–2.5 mins"


def estimate_survey_duration(questions: list) -> str:
    """
    Estimate completion time from the actual question count and scale mix.
    """
    if not questions:
        return "~1.5 mins"
    weights_sec = {
        "nps": 20,
        "csat": 20,
        "ces": 20,
        "rating": 20,
        "radio": 20,
        "mcq": 30,
        "matrix": 40,
        "file": 45,
        "text": 45,
    }
    total_sec = sum(weights_sec.get((q.get("scale_type") or "rating").lower(), 25) for q in questions if isinstance(q, dict))
    mins = max(1.0, round((total_sec / 60.0) * 2) / 2)
    if mins == int(mins):
        return f"~{int(mins)} min" if int(mins) == 1 else f"~{int(mins)} mins"
    return f"~{mins} mins"


def extract_requested_question_count(text: str) -> int | None:
    if not text:
        return None
    m = re.search(r"(\d+)\s*(?:questions?|q\b)", text, re.IGNORECASE)
    if m:
        try:
            val = int(m.group(1))
            if 1 <= val <= 50:
                return min(val, 10)
        except ValueError:
            pass
    words_map = {
        "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
        "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10
    }
    m2 = re.search(r"\b(one|two|three|four|five|six|seven|eight|nine|ten)\s*questions?", text, re.IGNORECASE)
    if m2:
        val = words_map.get(m2.group(1).lower())
        return min(val, 10) if val else None
    return None


def truncate_text_display(text: str, max_chars: int = 35) -> str:
    """
    Truncate long user input text for UI warning messages (e.g. 35 chars max + '...').
    Prevents bloated UI error messages when users input long text/gibberish.
    """
    if not text:
        return ""
    clean = str(text).strip()
    if len(clean) <= max_chars:
        return clean
    return clean[:max_chars].strip() + "..."

