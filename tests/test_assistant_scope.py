import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import test_workspace


class AssistantScopeTests(unittest.TestCase):
    setUp = test_workspace.StudyWorkspaceTests.setUp
    sign_in = test_workspace.StudyWorkspaceTests.sign_in
    post = test_workspace.StudyWorkspaceTests.post
    html = test_workspace.StudyWorkspaceTests.html

    def ask(self, response, question="Web nedir?", scope="auto", **extra):
        with patch("ai_service.generate_ai_response", return_value=response) as model:
            result = self.post(
                "/assistant/1", language="Auto", question=question, scope=scope, **extra
            )
        self.assertEqual(result.status_code, 302)
        return model.call_args.args[0]

    def latest(self):
        return self.execute("SELECT * FROM chat_history ORDER BY id DESC LIMIT 1").fetchone()

    def test_general_definition_is_unquoted_and_not_used_in_notes_only_history(self):
        self.assertIn('value="auto" selected', self.html("/assistant/1"))
        self.ask("GENERAL: Web bir bilgi sistemidir.")
        row = self.latest()
        self.assertEqual(row["answer"], "Web bir bilgi sistemidir.")
        self.assertTrue(row["is_general"])
        self.assertIsNone(row["citation_id"])
        self.assertIsNone(row["quote"])
        self.assertIn("General knowledge", self.html("/assistant/1"))
        context = self.ask("GENERAL: Unsupported answer", scope="notes")
        self.assertNotIn("Web bir bilgi sistemidir", context)
        self.assertFalse(self.latest()["is_general"])
        self.assertIn("yeterli bilgi", self.latest()["answer"])
        self.assertIn('value="notes" selected', self.html("/assistant/1"))

    def test_exact_passage_is_preserved_including_code(self):
        source = "The __init__ method initializes an object."
        self.execute("UPDATE materials SET content=? WHERE id=1", (source,))
        self.conn.commit()
        self.ask("It initializes an object.\nEVIDENCE: " + source, "What does __init__ do?")
        row = self.latest()
        self.assertEqual(row["quote"], source)
        self.assertEqual(row["citation_id"], 1)
        self.assertFalse(row["is_general"])
        self.assertIn("From your materials", self.html("/assistant/1"))

    def test_unverified_and_mixed_responses_never_become_general_explanations(self):
        for text in (
            "Answer only",
            "GENERAL:",
            "GENERAL: Wrong\nEVIDENCE: " + self.quote,
            "Claim\nEVIDENCE: A nonexistent quote.",
            "NO_EVIDENCE",
            "GENERAL: NO_EVIDENCE",
        ):
            with self.subTest(text=text):
                self.ask(text, "When is our exam?")
                row = self.latest()
                self.assertFalse(row["is_general"])
                self.assertIsNone(row["quote"])
                self.assertIn("couldn't verify", row["answer"])

    def test_legacy_request_defaults_to_notes_only(self):
        with patch("ai_service.generate_ai_response", return_value="GENERAL: Not permitted"):
            self.post("/assistant/1", question="What is the web?")
        self.assertEqual(self.latest()["scope"], "notes")
        self.assertNotIn("Not permitted", self.latest()["answer"])

    def test_retry_form_preserves_draft_settings_and_sources_without_saving_an_answer(self):
        self.execute(
            "INSERT INTO materials(course_id,filename,content,pdf_data,page_count) VALUES(1,'More',?,X'',0)",
            (self.quote,),
        )
        self.conn.commit()
        for failure in (TimeoutError(), ValueError("empty")):
            with patch("ai_service.generate_ai_response", side_effect=failure):
                result = self.post(
                    "/assistant/1",
                    language="Turkish",
                    scope="notes",
                    question="Web <test>?",
                    extra_id=2,
                )
            page = result.get_data(as_text=True)
            self.assertIn("AI service unavailable", page)
            self.assertIn("Web &lt;test&gt;?", page)
            self.assertIn('value="notes" selected', page)
            self.assertIn("selected>Turkish", page)
            self.assertRegex(page, r'name="extra_id" value="2"[^>]+checked')
            self.assertIsNone(self.latest())


class AssistantServiceTests(unittest.TestCase):
    def test_empty_and_transport_failure_handling(self):
        import ai_service

        with patch.object(ai_service, "client") as client:
            generate = client.models.generate_content
            generate.side_effect = [
                httpx.ReadTimeout("timeout"),
                SimpleNamespace(text="Second model"),
            ]
            self.assertEqual(ai_service.generate_ai_response("Question"), "Second model")
            self.assertEqual(generate.call_count, 2)
            generate.side_effect = [SimpleNamespace(text="  ")]
            with self.assertRaises(ValueError):
                ai_service.generate_ai_response("Another question")
