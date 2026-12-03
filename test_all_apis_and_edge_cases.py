import json
import unittest
from app import app


class TestAllAPIsAndEdgeCases(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()

    # ==========================================
    # 1. /validate_input ENDPOINT & EDGE CASES
    # ==========================================
    def test_validate_input_success_aliases(self):
        """Test /validate_input with all dynamic input parameter aliases (text, user_input, user_prompt, answer, prompt, topic, input)."""
        aliases = ["text", "user_input", "user_prompt", "answer", "prompt", "topic", "input"]
        for alias in aliases:
            res = self.client.post("/validate_input", json={alias: "Customer Satisfaction"})
            self.assertEqual(res.status_code, 200, f"Failed for alias: {alias}")
            data = res.get_json()
            self.assertTrue(data["is_valid"])
            self.assertEqual(data["input"], "Customer Satisfaction")

    def test_validate_input_query_and_form(self):
        """Test GET query params and form data for /validate_input."""
        # Query Param
        res = self.client.get("/validate_input?text=Laptop%20Repair%20Feedback")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data["is_valid"])

        # Form Data
        res = self.client.post("/validate_input", data={"text": "E-commerce Shopping Experience"})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data["is_valid"])

    def test_validate_input_edge_cases(self):
        """Test null, empty, invalid types, gibberish, off-topic, and greetings on /validate_input."""
        # Empty string -> 400
        res = self.client.post("/validate_input", json={"text": ""})
        self.assertEqual(res.status_code, 400)

        # None -> 400
        res = self.client.post("/validate_input", json={"text": None})
        self.assertEqual(res.status_code, 400)

        # Pure numbers -> 200, invalid
        res = self.client.post("/validate_input", json={"text": 123456})
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.get_json()["is_valid"])

        # List datatype -> 400
        res = self.client.post("/validate_input", json={"text": ["invalid"]})
        self.assertEqual(res.status_code, 400)

        # Greetings -> 200, invalid
        res = self.client.post("/validate_input", json={"text": "hello"})
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.get_json()["is_valid"])

        # Long Gibberish -> 200, invalid with truncated display message
        long_gibberish = "asdfghjklqwertyuiopzxcvbnm1234567890asdfghjkl"
        res = self.client.post("/validate_input", json={"text": long_gibberish})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertFalse(data["is_valid"])
        self.assertIn("...", data["message"])
        self.assertNotIn(long_gibberish, data["message"])

        # Off-topic -> 200, invalid
        res = self.client.post("/validate_input", json={"text": "What is the capital of France?"})
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.get_json()["is_valid"])


    def test_validate_input_question_id_field_types(self):
        """Test question_id specific validation branches (survey_type, audience, purpose, touchpoint)."""
        # Valid survey_type
        res = self.client.post("/validate_input", json={"question_id": "survey_type", "text": "NPS"})
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.get_json()["is_valid"])

        # Invalid survey_type
        res = self.client.post("/validate_input", json={"question_id": "survey_type", "text": "hello"})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertFalse(data["is_valid"])
        self.assertIn("options", data)

        # Audience invalid
        res = self.client.post("/validate_input", json={"question_id": "audience", "text": "asdfghjkl"})
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.get_json()["is_valid"])

    # ==================================================
    # 2. /generate_question_flow ENDPOINT & EDGE CASES
    # ==================================================
    def test_generate_question_flow_valid_and_greeting(self):
        """Test /generate_question_flow for valid input, greetings, and query params."""
        # Greeting
        res = self.client.post("/generate_question_flow", json={"user_input": "hi"})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("is_greeting"))
        self.assertIn("question_flow", data)

        # Valid input via GET
        res = self.client.get("/generate_question_flow?user_input=Hospital%20Feedback")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["original_user_input"], "Hospital Feedback")

    def test_generate_question_flow_invalid(self):
        """Test /generate_question_flow for gibberish and off-topic questions."""
        res = self.client.post("/generate_question_flow", json={"user_input": "asdfghjkl"})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("is_invalid"))

    # ==========================================
    # 3. /generate_survey ENDPOINT & EDGE CASES
    # ==========================================
    def test_generate_survey_valid_and_pattern_rules(self):
        """Test /generate_survey template generation and pattern rules (Q0 = NPS, Q_last = Text)."""
        res = self.client.post("/generate_survey", json={"user_input": "Food Delivery Feedback"})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn("templates", data)
        templates = data["templates"]
        self.assertGreaterEqual(len(templates), 1)

        expected_q1 = {"nps": "nps", "csat": "csat", "ces": "ces", "general": "csat"}.get(
            (data.get("detected_survey_type") or "general").lower(), "csat"
        )
        for t in templates:
            qs = t["questions"]
            self.assertEqual(qs[0]["scale_type"], expected_q1)
            self.assertEqual(qs[-1]["scale_type"], "text")

    def test_generate_survey_edge_cases(self):
        """Test missing input, stringified answers payload, and invalid input on /generate_survey."""
        # Missing input -> 400
        res = self.client.post("/generate_survey", json={})
        self.assertEqual(res.status_code, 400)

        # Stringified JSON answers parameter
        answers_str = json.dumps({"purpose": "Laptop Repair", "audience": "Customers"})
        res = self.client.post("/generate_survey", json={"user_input": "hi", "answers": answers_str})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn("templates", data)

    # ===============================================
    # 4. /generate_more_surveys ENDPOINT & EDGE CASES
    # ===============================================
    def test_generate_more_surveys_valid_and_edge_cases(self):
        """Test /generate_more_surveys for focus area generation and stringified context."""
        # Missing focus area -> 400
        res = self.client.post("/generate_more_surveys", json={})
        self.assertEqual(res.status_code, 400)

        # Invalid focus area -> 400
        res = self.client.post("/generate_more_surveys", json={"focus_area": "asdfghjkl"})
        self.assertEqual(res.status_code, 400)

        # Valid focus area with stringified context payload
        context_str = json.dumps({"original_user_input": "Food Delivery", "detected_survey_type": "csat"})
        res = self.client.post("/generate_more_surveys", json={"focus_area": "Packaging", "context": context_str})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn("surveys", data)

    # =======================================================
    # 5. /customize_selected_template ENDPOINT & EDGE CASES
    # =======================================================
    def test_customize_selected_template_edge_cases(self):
        """Test /customize_selected_template for missing parameters, out of bounds index, scale updates, and stringified payloads."""
        # Missing parameters -> 400
        res = self.client.post("/customize_selected_template", json={})
        self.assertEqual(res.status_code, 400)

        # Choice out of bounds -> 400
        mock_template = {
            "title": "CSAT Survey",
            "purpose": "Test",
            "duration": "2 mins",
            "questions": [
                {"question": "How likely are you to recommend us?", "scale_type": "nps"},
                {"question": "How satisfied are you with our service?", "scale_type": "csat"},
                {"question": "Any other feedback?", "scale_type": "text"}
            ]
        }
        res = self.client.post("/customize_selected_template", json={
            "choice": "Template 99",
            "templates": [mock_template]
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("out of bounds", res.get_json()["message"])

        # Focus area greeting check -> 400
        res = self.client.post("/customize_selected_template", json={
            "choice": "Template 1",
            "focus_area": "hello",
            "templates": [mock_template]
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("please enter", res.get_json()["message"].lower())

        # Focus area gibberish check -> 400
        res = self.client.post("/customize_selected_template", json={
            "choice": "Template 1",
            "focus_area": "asdfghjkl",
            "templates": [mock_template]
        })
        self.assertEqual(res.status_code, 400)

        # Valid customization with scale changes and title update
        res = self.client.post("/customize_selected_template", json={
            "choice": "Template 1",
            "title": "Customized CSAT Survey",
            "scale_action": "yes",
            "scale_changes": json.dumps({"q2": "radio"}),
            "templates": [mock_template]
        })

        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["selected_template"]["title"], "Customized CSAT Survey")
        self.assertEqual(data["selected_template"]["questions"][1]["scale_type"], "radio")

    def test_customize_positional_addition_and_multi_format_removal(self):
        """Test positional addition (e.g. at position 2 / after Q2) and multi-format removal (ranges, lists, counts, keywords)."""
        mock_template = {
            "title": "E-Commerce Survey",
            "purpose": "Evaluate shopping experience",
            "duration": "2.5 mins",
            "questions": [
                {"question": "On a scale of 0 to 10, how likely are you to recommend us?", "scale_type": "nps"},
                {"question": "How satisfied are you with product quality?", "scale_type": "csat"},
                {"question": "How clear was the delivery communication?", "scale_type": "rating"},
                {"question": "How easy was the checkout process?", "scale_type": "ces"},
                {"question": "What improvements do you suggest?", "scale_type": "text"}
            ]
        }

        # 1. Test Removal by Question Range "Q2-Q3"
        res = self.client.post("/customize_selected_template", json={
            "choice": "Template 1",
            "action": "remove",
            "remove_input": "Q2-Q3",
            "templates": [mock_template]
        })
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn("DELETED", data["message"])
        self.assertEqual(len(data["selected_template"]["questions"]), 3)

        # 2. Test Removal by Question List "Q2 and Q3"
        res = self.client.post("/customize_selected_template", json={
            "choice": "Template 1",
            "action": "remove",
            "remove_input": "Q2 and Q3",
            "templates": [mock_template]
        })
        self.assertEqual(res.status_code, 200)
        self.assertIn("DELETED", res.get_json()["message"])

        # 3. Test Removal by Count "remove 2 questions"
        res = self.client.post("/customize_selected_template", json={
            "choice": "Template 1",
            "action": "remove",
            "remove_input": "i want to remove 2 questions from selected template",
            "templates": [mock_template]
        })
        self.assertEqual(res.status_code, 200)
        self.assertIn("DELETED", res.get_json()["message"])

        # 4. Test Positional Addition "Add pricing question at position 2"
        res = self.client.post("/customize_selected_template", json={
            "choice": "Template 1",
            "action": "add",
            "focus_area": "Add pricing question at position 2",
            "complexity": "simple",
            "templates": [mock_template]
        })
        self.assertEqual(res.status_code, 200)
        added_qs = res.get_json()["selected_template"]["questions"]
        self.assertGreater(len(added_qs), 5)

        # 5. Test Direct Field Edits (edited_questions, title, purpose)
        edited_q_payload = [
            {"question": "Updated Q1 NPS?", "scale_type": "nps"},
            {"question": "Updated Q2 Radio?", "scale_type": "radio", "options": ["Option A", "Option B"]}
        ]
        res = self.client.post("/customize_selected_template", json={
            "choice": "Template 1",
            "title": "Renamed Survey Title",
            "purpose": "Updated Purpose Statement",
            "edited_questions": edited_q_payload,
            "templates": [mock_template]
        })
        self.assertEqual(res.status_code, 200)
        final_tpl = res.get_json()["selected_template"]
        self.assertEqual(final_tpl["title"], "Renamed Survey Title")
        self.assertEqual(final_tpl["purpose"], "Updated Purpose Statement")
        self.assertEqual(final_tpl["questions"][0]["question"], "Updated Q1 NPS?")
        self.assertEqual(final_tpl["questions"][1]["options"], ["Option A", "Option B"])

    def test_custom_add_2_questions_and_max_10_ceiling(self):
        """Test adding 2 questions to 5-question template (yielding exactly 7 questions) and capping at max 10 ceiling."""
        five_q_template = {
            "title": "Website Usability Survey",
            "purpose": "Evaluate usability",
            "duration": "2 mins",
            "questions": [
                {"question": "On a scale of 0 to 10, recommend us?", "scale_type": "nps"},
                {"question": "How satisfied are you with website speed?", "scale_type": "rating"},
                {"question": "How easy was it to navigate?", "scale_type": "ces"},
                {"question": "How clear was the layout?", "scale_type": "csat"},
                {"question": "Any other feedback?", "scale_type": "text"}
            ]
        }

        # 1. Add 2 more random questions to 5-question template -> EXACTLY 7 questions
        res = self.client.post("/customize_selected_template", json={
            "choice": "Template 1",
            "action": "add",
            "focus_area": "i want to add 2 more random questions",
            "complexity": "simple",
            "templates": [five_q_template]
        })
        self.assertEqual(res.status_code, 200)
        tpl_7 = res.get_json()["selected_template"]
        self.assertEqual(len(tpl_7["questions"]), 7)
        self.assertEqual(tpl_7["questions"][0]["scale_type"], "nps")
        self.assertEqual(tpl_7["questions"][-1]["scale_type"], "text")
        # Ensure middle added questions do NOT use nps
        for q in tpl_7["questions"][1:-1]:
            self.assertNotEqual(q["scale_type"], "nps")

        # 2. Add 5 questions to an 8-question template -> MUST be capped at max 10 questions
        eight_q_template = {
            "title": "Extended Survey",
            "purpose": "Testing 10 ceiling",
            "questions": [{"question": f"Question {i+1}?", "scale_type": "nps" if i==0 else ("text" if i==7 else "rating")} for i in range(8)]
        }
        res = self.client.post("/customize_selected_template", json={
            "choice": "Template 1",
            "action": "add",
            "focus_area": "add 5 questions",
            "templates": [eight_q_template]
        })
        self.assertEqual(res.status_code, 200)
        tpl_10 = res.get_json()["selected_template"]
        self.assertLessEqual(len(tpl_10["questions"]), 10)



    # ============================================
    # 6. /finalize_template ENDPOINT & EDGE CASES
    # ============================================
    def test_finalize_template_valid_and_edge_cases(self):
        """Test /finalize_template for missing final_template, dict payload, and stringified JSON payload."""
        # Missing payload -> 400
        res = self.client.post("/finalize_template", json={})
        self.assertEqual(res.status_code, 400)

        # Dict payload -> 200
        mock_template = {
            "title": "Finalized Survey",
            "purpose": "Test Finalization",
            "questions": [{"question": "On a scale of 0-10, recommend us?", "scale_type": "nps"}]
        }
        res = self.client.post("/finalize_template", json={"final_template": mock_template})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["message"], "Template finalized successfully.")
        self.assertIn("template_id", data)

        # Stringified JSON payload -> 200
        res = self.client.get(f"/finalize_template?final_template={json.dumps(mock_template)}")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["message"], "Template finalized successfully.")

    # ============================================
    # 7. SERVICE UNAVAILABLE & 500/503 ERROR HANDLERS
    # ============================================
    def test_service_unavailable_error_handlers(self):
        """Test 500 and 503 HTTP error handlers return the expected Service Unavailable message."""
        from werkzeug.exceptions import InternalServerError, ServiceUnavailable
        from routes.main_routes import internal_server_error, service_unavailable_error

        with app.app_context():
            res_500, code_500 = internal_server_error(InternalServerError())
            self.assertEqual(code_500, 500)
            self.assertEqual(res_500.get_json()["message"], "Sorry, I encountered an error. Please try again. (Service Unavailable)")

            res_503, code_503 = service_unavailable_error(ServiceUnavailable())
            self.assertEqual(code_503, 503)
            self.assertEqual(res_503.get_json()["message"], "Sorry, I encountered an error. Please try again. (Service Unavailable)")



    def test_openai_service_unavailable_api_response(self):
        """Test that API endpoints return HTTP 503 and proper JSON message when OpenAI service is unavailable."""
        from unittest.mock import patch
        import openai

        with patch("config.client.chat.completions.create", side_effect=openai.APIConnectionError(request=None)):
            res = self.client.post("/generate_survey", json={"user_input": "Customer Satisfaction"})
            self.assertEqual(res.status_code, 503)
            data = res.get_json()
            self.assertEqual(data["error"], "Service Unavailable")
            self.assertEqual(data["message"], "Sorry, I encountered an error. Please try again. (Service Unavailable)")

            res_more = self.client.post("/generate_more_surveys", json={"focus_area": "Pricing"})
            self.assertEqual(res_more.status_code, 503)
            data_more = res_more.get_json()
            self.assertEqual(data_more["error"], "Service Unavailable")
            self.assertEqual(data_more["message"], "Sorry, I encountered an error. Please try again. (Service Unavailable)")


if __name__ == "__main__":
    unittest.main()


