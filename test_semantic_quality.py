import os
import re
import sys
import unittest
import app
from services.template_engine import (
    enforce_survey_pattern, ensure_template_distinctness, build_clean_phrases,
    check_raw_template_compliance, build_nps_subject
)

SKIP_LIVE_TESTS = os.getenv("SKIP_LIVE_TESTS") == "1" or "--fast" in sys.argv
if "--fast" in sys.argv:
    sys.argv.remove("--fast")


class TestSemanticSurveyQuality(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()

    def _assert_template_semantic_rules(self, template: dict, survey_type: str):
        qs = template.get("questions", [])
        self.assertEqual(len(qs), 5)
        expected_q1 = {"nps": "nps", "csat": "csat", "ces": "ces"}.get(survey_type, "nps")
        expected_range = {"nps": "0-10", "csat": "1-5", "ces": "1-7"}.get(survey_type, "0-10")
        self.assertEqual(qs[0]["scale_type"], expected_q1)
        self.assertEqual(qs[0].get("scale_range"), expected_range)
        self.assertEqual(qs[-1]["scale_type"], "text")

        # Rule: No mechanical '- Template N' suffix in title
        self.assertNotRegex(template.get("title", ""), r"Template\s*\d+\s*$", f"Title has Template N suffix: {template.get('title')}")

        # Rule: Survey-type-specific Q5 follow-up
        q5_low = qs[-1]["question"].lower()
        if expected_q1 == "csat":
            self.assertIn("satisfaction", q5_low)
        elif expected_q1 == "ces":
            self.assertTrue("easy" in q5_low or "difficult" in q5_low)
        else:
            self.assertIn("recommendation score", q5_low)

        # Rule: Scale ranges present on middle scored questions
        for q in qs[1:-1]:
            st = q["scale_type"]
            if st in ["csat", "rating"]:
                self.assertEqual(q.get("scale_range"), "1-5")
                if "expectation" in q["question"].lower():
                    self.assertIn("expectations", q.get("scale_labels", {}).get("max", "").lower())
            elif st == "ces":
                self.assertEqual(q.get("scale_range"), "1-7")
            elif st == "mcq":
                self.assertIn("(select all that apply)", q["question"].lower())
                opts_low = [o.lower() for o in q.get("options", [])]
                self.assertIn(opts_low[-1], ("none", "none of the above"))
                self.assertFalse(any(o.startswith("no issues") or o.startswith("no challenges") for o in opts_low))

        # Rule: No leaked internal strings
        for q in qs:
            q_text = q["question"]
            self.assertNotRegex(q_text, r"\btargeting\b", f"Leaked 'targeting' in: {q_text}")
            self.assertNotIn(" / ", q_text, f"Leaked raw slash label in: {q_text}")

        # Rule: Type and wording agree (including cross-type exclusions)
        for q in qs[1:-1]:
            st = q["scale_type"]
            low = q["question"].lower()
            self.assertFalse(st == "csat" and low.startswith("how easy"), f"csat must not start with 'How easy': {q['question']}")
            self.assertFalse(st == "ces" and low.startswith("how satisfied"), f"ces must not start with 'How satisfied': {q['question']}")
            if "satisfied" in low or "satisfaction" in low:
                self.assertEqual(st, "csat", f"Expected csat for: {q['question']}")
            if "how easy" in low or "easy was it" in low:
                self.assertEqual(st, "ces", f"Expected ces for: {q['question']}")

        # Rule: Primary metric present in Q1
        self.assertEqual(qs[0]["scale_type"], expected_q1)

        # Rule: No duplicate overall question within a template
        overall_count = sum(
            1 for q in qs[1:-1]
            if any(p in q["question"].lower() for p in [
                "overall experience", "overall satisfaction", "overall quality",
                "overall service", "meet your expectations", "rate your overall", "rate the overall"
            ])
        )
        self.assertLessEqual(overall_count, 1, f"Duplicate overall questions in: {[q['question'] for q in qs]}")

    def test_enforcer_fixes_leaks_mismatches_and_issues_options(self):
        tp, task = build_clean_phrases("Checkout / Purchase Ease", "Mobile App")
        raw = {
            "title": "Test",
            "questions": [
                {"question": "Recommend?", "scale_type": "nps"},
                {"question": "How satisfied were you with speed?", "scale_type": "rating"},
                {"question": "What features do you like?", "scale_type": "text"},
                {
                    "question": "Did you encounter any issues?",
                    "scale_type": "radio",
                    "options": ["Yes, technical issues", "Yes, payment issues", "No issues", "Other"],
                },
                {"question": "Any suggestions?", "scale_type": "text"},
            ],
        }
        compliance = check_raw_template_compliance(raw, survey_type="ces")
        self.assertFalse(compliance["all_passed"])

        fixed = enforce_survey_pattern(
            raw,
            topic_hint="Checkout / Purchase Ease for Mobile App targeting Customers",
            default_max=5,
            survey_type="ces",
            touchpoint_phrase=tp,
            task_phrase=task,
        )
        self._assert_template_semantic_rules(fixed, survey_type="ces")
        # Mixed yes/no + issue-type options should become clean multi-select mcq ending in None
        issue_q = fixed["questions"][3]
        self.assertEqual(issue_q["scale_type"], "mcq")
        self.assertEqual(issue_q["options"][-1], "None")
        # Idempotent '(Select all that apply)' check
        fixed_twice = enforce_survey_pattern(fixed, topic_hint="Mobile App", default_max=5, survey_type="ces", touchpoint_phrase=tp, task_phrase=task)
        self.assertEqual(fixed_twice["questions"][3]["question"].lower().count("(select all that apply)"), 1)
        # Unseen touchpoints for build_nps_subject (entity vs interaction vs channel distinction)
        self.assertEqual(build_nps_subject("Loan Application - Online Portal"), "our company")
        self.assertEqual(build_nps_subject("Loan Application - Online Portal", purpose="Online Portal NPS"), "our online portal")
        self.assertEqual(build_nps_subject("Billing Dispute / Call Centre"), "our company")
        self.assertEqual(build_nps_subject("Product review request"), "our products and services")

        # Healthcare & B2B / E-commerce regression cases
        self.assertEqual(build_nps_subject("Nurse consultation"), "our clinic")
        self.assertEqual(build_nps_subject("Nurse consultation", purpose="Care team feedback"), "our care team")
        self.assertEqual(build_nps_subject("Doctor appointment"), "our clinic")
        self.assertEqual(build_nps_subject("Doctor appointment", purpose="Doctor-specific NPS"), "this doctor")
        self.assertEqual(build_nps_subject("Hospital discharge"), "our hospital")
        self.assertEqual(build_nps_subject("Account manager interaction"), "our company")
        self.assertEqual(build_nps_subject("Client portal"), "our company")
        self.assertEqual(build_nps_subject("Client portal", purpose="Portal-specific NPS"), "our online portal")
        self.assertEqual(build_nps_subject("Checkout process"), "our store")

        # Conflicting purpose & touchpoint combinations
        self.assertEqual(build_nps_subject("Nurse consultation", purpose="Doctor-specific NPS"), "our clinic")
        self.assertIn(build_nps_subject("Doctor appointment", purpose="Care team feedback"), ("our clinic", "our care team"))
        self.assertIn(build_nps_subject("Client portal", purpose="Product quality"), ("our company", "our products and services"))
        self.assertEqual(build_nps_subject("Checkout process", purpose="Brand loyalty"), "our company")
        self.assertEqual(build_nps_subject("Mobile app", purpose="Overall Experience"), "our mobile app")
        self.assertEqual(build_nps_subject("Mobile app", purpose="Company loyalty"), "our company")

        # Verify survey methodology names are rejected as audience inputs
        for bad_aud in ("NPS", "CSAT", "CES", "General", "General / Not sure"):
            r_aud = self.client.post("/validate_input", json={"user_input": bad_aud, "question_id": "audience"})
            self.assertEqual(r_aud.status_code, 200)
            self.assertFalse((r_aud.get_json() or {}).get("is_valid"), f"Survey type {bad_aud!r} should be rejected as audience")

        # Verify all 3 NPS templates preserve explicit 0-10 scale and resolved subject
        nps_templates = [
            {"title": "T1", "questions": [{"question": "Based on your experience with our nurse consultation, how likely are you to recommend our services?", "scale_type": "nps"}, {"question": "What is the main reason for your recommendation score?", "scale_type": "text"}]},
            {"title": "T2", "questions": [{"question": "How likely are you to recommend us?", "scale_type": "nps"}, {"question": "What is the main reason for your recommendation score?", "scale_type": "text"}]},
            {"title": "T3", "questions": [{"question": "On a scale of 0–10, how likely are you to recommend our clinic?", "scale_type": "nps"}, {"question": "What is the main reason for your recommendation score?", "scale_type": "text"}]},
        ]
        tp_hc, task_hc = build_clean_phrases("Care Quality Satisfaction", "Nurse consultation")
        nps_templates = [
            enforce_survey_pattern(t, topic_hint="Nurse consultation", default_max=5, survey_type="nps", touchpoint_phrase=tp_hc, task_phrase=task_hc, purpose="Care Quality Satisfaction", audience="Patients")
            for t in nps_templates
        ]
        nps_templates = ensure_template_distinctness(
            nps_templates, touchpoint_phrase=tp_hc, task_phrase=task_hc, topic_hint="Nurse consultation", survey_type="nps", purpose="Care Quality Satisfaction", audience="Patients"
        )
        for idx, t in enumerate(nps_templates):
            q1_text = t["questions"][0]["question"]
            self.assertTrue("0–10" in q1_text or "0-10" in q1_text, f"T{idx+1} missing 0-10 scale: {q1_text}")
            self.assertIn("our clinic", q1_text.lower(), f"T{idx+1} missing resolved subject 'our clinic': {q1_text}")

        # Verify General / Not sure uses CSAT Q1 + mixed middle + general Q5 (no mandatory NPS)
        tp_web, task_web = build_clean_phrases("Website Navigation", "Website navigation")
        general_templates = [
            {"title": "Overall Experience", "questions": [{"question": "How likely are you to recommend us?", "scale_type": "nps"}, {"question": "What is the main reason for your recommendation score?", "scale_type": "text"}]},
            {"title": "Quality Assessment", "questions": [{"question": "How satisfied are you with website navigation?", "scale_type": "csat"}, {"question": "What is the main reason for your recommendation score?", "scale_type": "text"}]},
            {"title": "Feedback and Improvement", "questions": [{"question": "How satisfied are you with website navigation?", "scale_type": "csat"}, {"question": "What is the main reason for your recommendation score?", "scale_type": "text"}]},
        ]
        general_templates = [
            enforce_survey_pattern(t, topic_hint="Website navigation", default_max=5, survey_type="general", touchpoint_phrase=tp_web, task_phrase=task_web, purpose="Website Navigation", audience="Customers")
            for t in general_templates
        ]
        general_templates = ensure_template_distinctness(
            general_templates, touchpoint_phrase=tp_web, task_phrase=task_web, topic_hint="Website navigation", survey_type="general", purpose="Website Navigation", audience="Customers"
        )
        expected_general_q5 = [
            "What is the main reason for your overall satisfaction rating?",
            "Which aspect of the experience needs the most improvement?",
            "What one change would most improve your experience?",
        ]
        for idx, t in enumerate(general_templates):
            qs = t["questions"]
            self.assertEqual(len(qs), 5)
            self.assertEqual(qs[0]["scale_type"], "csat")
            self.assertTrue(all(q["scale_type"] != "nps" for q in qs), f"General T{idx+1} should not contain NPS: {qs}")
            self.assertEqual(qs[-1]["scale_type"], "text")
            self.assertEqual(qs[-1]["question"], expected_general_q5[idx])
            self.assertTrue(check_raw_template_compliance(t, survey_type="general")["all_passed"])
        tp_rev, task_rev = build_clean_phrases("Customer Satisfaction", "Product review request")
        self.assertEqual(tp_rev, "the product review request")
        self.assertEqual(task_rev, "submit your product review")
        self.assertNotIn("customer satisfaction", task_rev)

    def _assert_scenario_distinctness(self, templates: list):
        """Ensure at least 3 of 5 questions differ between every pair of templates in a scenario."""
        for i in range(len(templates)):
            for j in range(i + 1, len(templates)):
                q_i = [q["question"].strip().lower() for q in templates[i]["questions"]]
                q_j = [q["question"].strip().lower() for q in templates[j]["questions"]]
                diff_count = sum(1 for a, b in zip(q_i, q_j) if a != b)
                self.assertGreaterEqual(
                    diff_count, 3,
                    f"Templates {i} and {j} share too many questions (diff={diff_count}/5)"
                )

    @unittest.skipIf(SKIP_LIVE_TESTS, "Skipping live OpenAI API tests (--fast)")
    def test_live_scenarios_semantic_pass(self):
        scenarios = [
            ("csat", "Employees", "Onboarding Experience", "IT Setup Desk"),
            ("nps", "Patients", "Care & Treatment Quality", "Doctor Consultation"),
            ("ces", "Customers", "Checkout / Purchase Ease", "Mobile App"),
        ]
        raw_total = 0
        raw_passed = 0
        for st, aud, purp, tp in scenarios:
            res = self.client.post("/generate_survey", json={
                "survey_type": st,
                "audience": aud,
                "purpose": purp,
                "touchpoint": tp,
            })
            self.assertEqual(res.status_code, 200)
            checks = app.app.config.get("LAST_PRE_ENFORCEMENT_COMPLIANCE", [])
            raw_total += len(checks)
            raw_passed += sum(1 for c in checks if c.get("all_passed"))

            surveys = res.get_json()["surveys"]
            self.assertEqual(len(surveys), 3)
            self._assert_scenario_distinctness(surveys)
            for tpl in surveys:
                self._assert_template_semantic_rules(tpl, survey_type=st)

        # Pre-enforcement raw compliance threshold (>= 60% on 9-template run to avoid LLM single-sample flake)
        self.assertGreater(raw_total, 0)
        self.assertGreaterEqual(
            raw_passed / raw_total, 0.60,
            f"Pre-enforcement raw compliance dropped to {raw_passed}/{raw_total}"
        )

    @unittest.skipIf(SKIP_LIVE_TESTS, "Skipping live OpenAI API tests (--fast)")
    def test_english_only_input_and_unusual_english_inputs(self):
        # 1. Non-English inputs must be rejected by /validate_input and /generate_question_flow
        for non_en in ["Satisfacción del cliente con la aplicación móvil", "ग्राहक संतुष्टि सर्वेक्षण"]:
            v_res = self.client.post("/validate_input", json={"text": non_en, "question_id": "purpose"})
            self.assertEqual(v_res.status_code, 200)
            self.assertFalse(v_res.get_json()["is_valid"], f"Non-English input should be rejected: {non_en}")

            q_res = self.client.post("/generate_question_flow", json={"user_input": non_en})
            self.assertEqual(q_res.status_code, 200)
            self.assertTrue(q_res.get_json().get("is_invalid"), f"Non-English prompt should be invalid: {non_en}")

        # 2. Unusual valid English inputs (very long topic & special characters) must succeed in English
        unusual_cases = [
            {
                "name": "very_long_topic",
                "payload": {
                    "survey_type": "csat",
                    "audience": "Customers",
                    "purpose": "Evaluating end-to-end post-purchase customer onboarding, documentation clarity, live chat responsiveness, packaging sustainability, warranty registration, and proactive follow-up across all regional fulfillment hubs during peak holiday season",
                    "touchpoint": "Website",
                },
            },
            {
                "name": "special_characters",
                "payload": {
                    "survey_type": "ces",
                    "audience": "B2B Clients",
                    "purpose": "API & Billing (v2.0) #1",
                    "touchpoint": "Developer Portal @support!",
                },
            },
        ]
        for case in unusual_cases:
            res = self.client.post("/generate_survey", json=case["payload"])
            self.assertEqual(res.status_code, 200, f"Failed on {case['name']}")
            surveys = res.get_json().get("surveys", [])
            self.assertEqual(len(surveys), 3, f"Expected 3 templates for {case['name']}")
            for tpl in surveys:
                self.assertEqual(len(tpl["questions"]), 5)
                expected_q1 = {"nps": "nps", "csat": "csat", "ces": "ces"}.get(case["payload"]["survey_type"], "nps")
                self.assertEqual(tpl["questions"][0]["scale_type"], expected_q1)
                self.assertEqual(tpl["questions"][-1]["scale_type"], "text")

    def test_customize_scale_changes_and_add_metadata(self):
        base_tpl = [{
            "title": "Checkout Feedback",
            "purpose": "Checkout review",
            "duration": "~2 mins",
            "questions": [
                {"question": "Recommend?", "scale_type": "nps", "scale_range": "0-10"},
                {"question": "Rate checkout speed", "scale_type": "rating", "scale_range": "1-5"},
                {"question": "Which issues occurred?", "scale_type": "radio", "options": ["Delay", "Crash", "None"]},
                {"question": "Main reason for your recommendation score?", "scale_type": "text"},
            ],
        }]
        res = self.client.post("/customize_selected_template", json={
            "templates": base_tpl,
            "choice": "Template 1",
            "scale_action": "yes",
            "scale_changes": {"q2": "ces", "q3": "mcq"},
        })
        self.assertEqual(res.status_code, 200)
        qs = res.get_json()["selected_template"]["questions"]
        self.assertEqual(qs[1]["scale_range"], "1-7")
        self.assertEqual(qs[1]["scale_labels"]["max"], "7 = Very easy")
        self.assertNotIn("scale_range", qs[2])
        self.assertIn("(select all that apply)", qs[2]["question"].lower())

        # Individual question regeneration
        regen_res = self.client.post("/customize_selected_template", json={
            "templates": base_tpl,
            "choice": "Template 1",
            "action": "regenerate_question",
            "question_index": 1,
        })
        self.assertEqual(regen_res.status_code, 200)
        regen_qs = regen_res.get_json()["selected_template"]["questions"]
        self.assertEqual(len(regen_qs), 4)
        self.assertEqual(regen_qs[1]["scale_type"], "rating")

        # Finalize validation rejects empty/malformed/invalid-options templates
        bad_empty = self.client.post("/finalize_template", json={"final_template": {"title": "Empty", "questions": []}})
        self.assertEqual(bad_empty.status_code, 400)
        bad_opts = self.client.post("/finalize_template", json={
            "final_template": {
                "title": "Bad",
                "questions": [
                    {"question": "Recommend?", "scale_type": "nps"},
                    {"question": "Pick one", "scale_type": "radio", "options": []},
                    {"question": "Reason?", "scale_type": "text"},
                ],
            }
        })
        self.assertEqual(bad_opts.status_code, 400)


if __name__ == "__main__":
    unittest.main()
