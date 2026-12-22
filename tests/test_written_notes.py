import importlib
import json
import os
import unittest
from contextlib import closing
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pymupdf
from flask import template_rendered

import database


class MaterialForms(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.forms = {}
        self.current_form = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "form":
            self.current_form = attributes.get("id")
            if self.current_form:
                self.forms[self.current_form] = (attributes, {})
        elif self.current_form and tag in {"input", "textarea"} and attributes.get("name"):
            self.forms[self.current_form][1][attributes["name"]] = attributes

    def handle_endtag(self, tag):
        if tag == "form":
            self.current_form = None


class WrittenNotesTests(unittest.TestCase):
    materials_path = "/courses/1/materials"
    csrf_token = "test-csrf-token"
    note_title = "Transaction résumé"
    note_content = "  TRANSACTIONS\n\n  Rollback undoes uncommitted changes.\n<b>Résumé</b>\n"

    def setUp(self):
        temporary_directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(database, "DATABASE", Path(temporary_directory) / "study.db"))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "offline-test-key"}), patch("dotenv.load_dotenv"):
            self.app_module = importlib.import_module("app")

        self.enterContext(patch.dict(self.app_module.app.config, {"TESTING": True}))
        self.enterContext(patch("ai_service.generate_ai_response", side_effect=AssertionError("Unexpected AI request")))
        database.init_db()
        with closing(database.get_db_connection()) as connection:
            connection.executemany(
                "INSERT INTO users (id, name, email, password) VALUES (?, ?, ?, ?)",
                [(1, "Student", "student@example.test", "unused"), (2, "Other", "other@example.test", "unused")],
            )
            connection.execute("INSERT INTO courses (id, user_id, name, code) VALUES (1, 1, 'Databases', 'DB101')")
            connection.commit()
        self.client = self.client_for(1)

    def client_for(self, user_id):
        client = self.app_module.app.test_client()
        with client.session_transaction() as session:
            session.update(user_id=user_id, user_name="Student", csrf_token=self.csrf_token)
        return client

    def note_form(self, **changes):
        return {
            "csrf_token": self.csrf_token,
            "material_type": "text",
            "note_title": self.note_title,
            "note_content": self.note_content,
            **changes,
        }

    def query(self, sql, parameters=()):
        with closing(database.get_db_connection()) as connection:
            return connection.execute(sql, parameters).fetchall()

    def save_note(self):
        response = self.client.post(self.materials_path, data=self.note_form(), follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Written note saved successfully!", response.get_data(as_text=True))
        return self.query("SELECT * FROM materials WHERE filename = ?", (self.note_title,))[0]

    def make_pdf(self):
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((72, 72), "A transaction can be rolled back.")
            return document.tobytes()

    def upload_pdf(self, pdf_bytes):
        response = self.client.post(self.materials_path, data={
            "csrf_token": self.csrf_token,
            "pdf_file": (BytesIO(pdf_bytes), "lecture.pdf"),
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("PDF uploaded successfully!", response.get_data(as_text=True))
        return self.query("SELECT * FROM materials WHERE filename = 'lecture.pdf'")[0]

    def test_rendered_material_forms_save_and_reopen_a_pdf_and_note(self):
        page = self.client.get(self.materials_path)
        self.assertEqual(page.status_code, 200)
        forms = MaterialForms(page.get_data(as_text=True)).forms
        note_form, note_fields = forms["textNoteForm"]
        pdf_form, pdf_fields = forms["pdfUploadForm"]

        for form in (note_form, pdf_form):
            self.assertEqual(form["action"], self.materials_path)
            self.assertEqual(form["method"].lower(), "post")
        self.assertEqual(pdf_form["enctype"], "multipart/form-data")
        self.assertEqual(note_fields["material_type"]["value"], "text")
        self.assertEqual(note_fields["note_title"]["maxlength"], "100")
        self.assertEqual(note_fields["note_content"]["maxlength"], "100000")
        self.assertEqual(pdf_fields["pdf_file"]["type"], "file")

        shared_name = "lecture.pdf"
        saved_note = self.client.post(note_form["action"], data={
            "csrf_token": note_fields["csrf_token"]["value"],
            "material_type": note_fields["material_type"]["value"],
            "note_title": shared_name,
            "note_content": self.note_content,
        }, follow_redirects=True)
        self.assertEqual(saved_note.status_code, 200)
        self.assertIn("Written note saved successfully!", saved_note.get_data(as_text=True))

        pdf_bytes = self.make_pdf()
        saved_pdf = self.client.post(pdf_form["action"], data={
            "csrf_token": pdf_fields["csrf_token"]["value"],
            "pdf_file": (BytesIO(pdf_bytes), shared_name),
        }, follow_redirects=True)
        self.assertEqual(saved_pdf.status_code, 200)
        listing = saved_pdf.get_data(as_text=True)
        self.assertIn("PDF uploaded successfully!", listing)
        materials = self.query(
            "SELECT id, filename, page_count FROM materials WHERE course_id = ? ORDER BY page_count", (1,),
        )
        self.assertEqual([row["filename"] for row in materials], [shared_name, shared_name])
        self.assertEqual([row["page_count"] for row in materials], [0, 1])

        expected_views = (
            ("View Full Note", "text/plain", self.note_content.encode("utf-8")),
            ("View Original PDF", "application/pdf", pdf_bytes),
        )
        for material, (label, mime_type, content) in zip(materials, expected_views, strict=True):
            with self.subTest(material=mime_type):
                url = f"/materials/view/{material['id']}"
                self.assertRegex(listing, rf'<a\b[^>]*\bhref="{url}"[^>]*>\s*{label}\s*</a>')
                opened = self.client.get(url)
                self.addCleanup(opened.close)
                self.assertEqual(opened.status_code, 200)
                self.assertEqual(opened.mimetype, mime_type)
                self.assertEqual(opened.data, content)

    def test_note_is_saved_to_its_course_and_reopens_as_utf8_text(self):
        contexts = []

        def record_context(sender, template, context, **extra):
            contexts.append(context)

        with template_rendered.connected_to(record_context, self.app_module.app):
            note = self.save_note()
        self.assertEqual(note["course_id"], 1)
        self.assertEqual(note["content"], self.note_content)
        self.assertEqual(note["pdf_data"], b"")
        self.assertEqual(note["page_count"], 0)
        self.assertEqual(contexts[0]["materials"][0]["material_type"], "text")

        response = self.client.get(f"/materials/view/{note['id']}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content_type, "text/plain; charset=utf-8")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.get_data(as_text=True), self.note_content)

    def test_blank_or_overlong_notes_are_rejected_without_inserting_rows(self):
        invalid_forms = (
            ("note_title", " \t\n", "Please enter a title for the note."),
            ("note_content", " \t\n", "Please enter some text for the note."),
            ("note_title", "a" * 101, "Note titles must be 100 characters or fewer."),
            ("note_content", "a" * 100_001, "Notes must be 100,000 characters or fewer."),
        )
        for field, value, message in invalid_forms:
            with self.subTest(field=field, length=len(value)):
                response = self.client.post(
                    self.materials_path, data=self.note_form(**{field: value}), follow_redirects=True,
                )
                self.assertEqual(response.status_code, 200)
                self.assertIn(message, response.get_data(as_text=True))
                self.assertEqual(self.query("SELECT COUNT(*) FROM materials")[0][0], 0)

    def test_preexisting_and_new_pdfs_reopen_with_original_bytes(self):
        pdf_bytes = self.make_pdf()
        with closing(database.get_db_connection()) as connection:
            saved_pdf_id = connection.execute(
                "INSERT INTO materials (course_id, filename, content, pdf_data, page_count) VALUES (1, ?, ?, ?, 1)",
                ("previous.pdf", "A transaction can be rolled back.", pdf_bytes),
            ).lastrowid
            connection.commit()

        self.save_note()
        uploaded = self.upload_pdf(pdf_bytes)
        self.assertEqual(uploaded["page_count"], 1)
        for material_id in (saved_pdf_id, uploaded["id"]):
            with self.subTest(material_id=material_id):
                response = self.client.get(f"/materials/view/{material_id}")
                self.addCleanup(response.close)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.mimetype, "application/pdf")
                self.assertEqual(response.data, pdf_bytes)

    def test_owner_check_and_csrf_apply_to_written_notes(self):
        note = self.save_note()
        other_client = self.client_for(2)
        self.assertEqual(other_client.get(f"/materials/view/{note['id']}").status_code, 404)
        self.assertEqual(other_client.post(self.materials_path, data=self.note_form()).status_code, 404)

        missing_token = self.note_form()
        del missing_token["csrf_token"]
        self.assertEqual(self.client.post(self.materials_path, data=missing_token).status_code, 400)
        self.assertEqual(self.query("SELECT COUNT(*) FROM materials")[0][0], 1)

    def test_both_material_types_feed_summary_assistant_and_quiz(self):
        note = self.save_note()
        pdf = self.upload_pdf(self.make_pdf())
        language = "English"
        question = "How can a transaction be rolled back?"
        summary_responses = ("Written note summary", "PDF lecture summary")
        assistant_responses = ("Rollback answer from the note", "Rollback answer from the PDF")
        quiz_questions = [
            {
                "question": f"Question {index}",
                "options": ["A", "B", "C", "D"],
                "correct_index": 0,
                "explanation": "Example explanation",
            }
            for index in range(1, 6)
        ]

        with (
            patch.object(self.app_module, "generate_summary", side_effect=summary_responses) as summary,
            patch.object(self.app_module, "answer_question", side_effect=assistant_responses) as assistant,
            patch.object(self.app_module, "generate_quiz", return_value=quiz_questions) as quiz,
        ):
            for material in (note, pdf):
                material_id = material["id"]
                content = material["content"]
                with self.subTest(material_id=material_id):
                    options = {"csrf_token": self.csrf_token, "language": language}
                    result = self.client.post(f"/materials/{material_id}/summary", data=options)
                    self.assertEqual(result.status_code, 302)
                    summary.assert_called_with(content.strip(), language)

                    result = self.client.post(f"/assistant/{material_id}", data={**options, "question": question})
                    self.assertEqual(result.status_code, 302)
                    assistant.assert_called_with(content, question, language, "")

                    result = self.client.post("/quizzes", data={**options, "material_id": material_id})
                    self.assertEqual(result.status_code, 302)
                    quiz.assert_called_with(content, 5, "Medium", language)
            for fake in (summary, assistant, quiz):
                self.assertEqual(fake.call_count, 2)

        for table in ("summaries", "chat_history", "quizzes"):
            with self.subTest(table=table):
                self.assertEqual(
                    [row["material_id"] for row in self.query(f"SELECT material_id FROM {table} ORDER BY material_id")],
                    [note["id"], pdf["id"]],
                )

        for index, material in enumerate((note, pdf)):
            material_id = material["id"]
            with self.subTest(saved_workflow=material_id):
                for path, responses in (
                    (f"/materials/{material_id}/summary", summary_responses),
                    (f"/assistant/{material_id}", assistant_responses),
                ):
                    page = self.client.get(path)
                    self.assertEqual(page.status_code, 200)
                    html = page.get_data(as_text=True)
                    self.assertIn(responses[index], html)
                    self.assertNotIn(responses[1 - index], html)

                quiz_id = self.query("SELECT id FROM quizzes WHERE material_id = ?", (material_id,))[0]["id"]
                correct_count = (4, 3)[index]
                answers = {
                    f"question_{position}": 0 if position < correct_count else 1
                    for position in range(len(quiz_questions))
                }
                result = self.client.post(
                    f"/quizzes/{quiz_id}",
                    data={"csrf_token": self.csrf_token, **answers},
                    follow_redirects=True,
                )
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.request.path, f"/quizzes/{quiz_id}/result")
                self.assertRegex(
                    result.get_data(as_text=True),
                    rf"You answered {correct_count}\s+out of 5\s+questions correctly\.",
                )

    def test_focused_review_reuses_missed_questions_and_tracks_recovery(self):
        self.app_module.init_study_tracker()
        self.app_module.init_flashcards()
        self.app_module.init_study_planner()
        note = self.save_note()
        questions = [
            {
                "question": f"Source question {index}",
                "options": ["Correct answer", "Incorrect A", "Incorrect B", "Incorrect C"],
                "correct_index": 0,
                "explanation": "Review the source material.",
            }
            for index in range(5)
        ]
        with patch.object(self.app_module, "generate_quiz", return_value=questions):
            generated = self.client.post("/quizzes", data={
                "csrf_token": self.csrf_token,
                "material_id": note["id"],
            })
        self.assertEqual(generated.status_code, 302)
        source = self.query("SELECT id FROM quizzes")[0]
        source_id = source["id"]
        scored = self.client.post(f"/quizzes/{source_id}", data={
            "csrf_token": self.csrf_token,
            **{f"question_{index}": 0 if index < 4 else 1 for index in range(5)},
        }, follow_redirects=True)
        self.assertIn("80%", scored.get_data(as_text=True))
        self.assertIn("Review 1 missed question", scored.get_data(as_text=True))

        # Existing quiz rows remain available when an older database gains the review table.
        with closing(database.get_db_connection()) as connection:
            connection.execute("DROP TABLE quiz_reviews")
            connection.commit()
        database.init_db()
        dashboard = self.client.get("/dashboard").get_data(as_text=True)
        self.assertIn("1 missed question to revisit", dashboard)
        self.assertIn("Review My Mistakes", dashboard)

        review_url = f"/quizzes/{source_id}/review"
        other_client = self.client_for(2)
        self.assertEqual(other_client.post(review_url, data={"csrf_token": self.csrf_token}).status_code, 404)
        created = self.client.post(review_url, data={"csrf_token": self.csrf_token})
        self.assertEqual(created.status_code, 302)
        link = self.query("SELECT * FROM quiz_reviews WHERE source_quiz_id = ?", (source_id,))[0]
        review_id = link["review_quiz_id"]
        self.assertTrue(created.headers["Location"].endswith(f"/quizzes/{review_id}"))

        review = self.query("SELECT * FROM quizzes WHERE id = ?", (review_id,))[0]
        self.assertEqual(review["question_count"], 1)
        reviewed_question = json.loads(review["questions"])[0]
        self.assertEqual(reviewed_question["question"], questions[-1]["question"])
        self.assertEqual(reviewed_question["options"][reviewed_question["correct_index"]], "Correct answer")

        repeated = self.client.post(review_url, data={"csrf_token": self.csrf_token})
        self.assertEqual(repeated.headers["Location"], created.headers["Location"])
        self.assertEqual(self.query("SELECT COUNT(*) FROM quizzes")[0][0], 2)
        self.assertIn("Continue Review", self.client.get("/dashboard").get_data(as_text=True))
        self.assertIn("Focused Review", self.client.get(f"/quizzes/{review_id}").get_data(as_text=True))

        completed = self.client.post(f"/quizzes/{review_id}", data={
            "csrf_token": self.csrf_token,
            "question_0": reviewed_question["correct_index"],
        }, follow_redirects=True)
        self.assertEqual(completed.status_code, 200)
        self.assertIn("1 of 1 previously missed questions corrected", completed.get_data(as_text=True))
        self.assertEqual([row["score"] for row in self.query("SELECT score FROM quizzes ORDER BY id")], [4, 1])
        self.assertNotIn('id="quiz-review-heading"', self.client.get("/dashboard").get_data(as_text=True))
        self.assertIn("Focused Review", self.client.get("/quizzes").get_data(as_text=True))
        self.client.post(f"/quizzes/{review_id}/review", data={"csrf_token": self.csrf_token})
        self.assertEqual(self.query("SELECT COUNT(*) FROM quizzes")[0][0], 2)


if __name__ == "__main__":
    unittest.main()
