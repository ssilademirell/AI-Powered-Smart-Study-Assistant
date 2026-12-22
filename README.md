# Smart Study Assistant

Smart Study Assistant turns a student's own PDFs and notes into a daily study session. A missed question creates a review opportunity. A correct retry records recovery while preserving the original score.

![Example dashboard with a 15-minute study session and an upcoming exam](docs/dashboard.png)

The screenshot uses a demonstration account and sample data. [Open the dashboard in dark mode](docs/dashboard-dark.png) or [view the mobile exam screen](docs/exam-mobile.png).

## Initial Prototype

The initial StudyDemo prototype was developed by Sıla (`@ssilademirell`). The team imported the shared local archive of this prototype into the repository on December 7, 2026 for collaborative development.

For additional Windows-specific notes, see the [local setup and trial guide](docs/yerel-kurulum.md).

## What students can do

- **Study by course.** Add a text-based PDF (up to 10 MB and 200 pages) or a written note (up to 100,000 characters). Search filenames and text within a course.
- **Check an explanation.** Ask about one material. The server matches an excerpt to the note or extracted PDF text before linking to the page. The link verifies the passage. Students still need to evaluate the interpretation.
- **Prepare a revision sheet.** Choose Detailed, Quick, Key concepts, Exam revision, Simple or Comparison in English or Turkish. Reopen a saved version, generate a fresh one or export it as a PDF.
- **Practice deliberately.** Resume saved answers, review a missed set, turn a question into a flashcard or try a new scenario. New scenarios require a different prompt, the same answer target and a matching quotation.
- **Plan a session.** Pick 5, 15, 30 or 60 minutes. Suggested activities include missed questions, due cards, scheduled work and reading. Estimates are upper budgets. A session with limited material can finish early.
- **Prepare for an exam.** Track coverage and task completion, reorganize unfinished work and start a timed or untimed mock exam using a mix of topics from completed quizzes.

## Prerequisites

- Python 3.12 is the tested version.
- A Gemini API key is required only for new AI output. The app starts without a key. Saved summaries, questions, the planner, reviews and locally generated flashcards remain available.

## Installation & Setup

1. **Clone the repository:**
   ```bash
   git clone https://github.com/ssilademirell/AI-Powered-Smart-Study-Assistant.git
   cd AI-Powered-Smart-Study-Assistant
   ```

2. **Create and activate a virtual environment (optional, recommended):**
   - **Windows (PowerShell):**
     ```powershell
     py -m venv .venv
     .\.venv\Scripts\Activate.ps1
     ```
   - **macOS / Linux:**
     ```bash
     python3 -m venv .venv
     source .venv/bin/activate
     ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Set your Gemini API key for generation, if needed.**
   - **Windows (PowerShell):**
     ```powershell
     $env:GEMINI_API_KEY="your_gemini_api_key_here"
     ```
   - **macOS / Linux:**
     ```bash
     export GEMINI_API_KEY="your_gemini_api_key_here"
     ```

5. **Run the application:**
   - **Windows:**
     ```powershell
     python app.py
     ```
   - **macOS / Linux:**
     ```bash
     python3 app.py
     ```

6. **Open in your browser:** http://127.0.0.1:5001

## First study session

1. Create an account, choose **My courses** and create a course.
2. Under **Add a material**, upload [the example lecture](test-data/sample_lecture_note.pdf) or paste a written note. Select **Ask AI**, **Summarize**, **Quiz** or **Flashcards**.
3. Complete a quiz. Open **Mistake notebook** and try a missed set. The dashboard updates after a successful retry.
4. Use **Topic tracker** to extract headings or enter topics manually. Create an exam plan in **Study planner**. **Reorganize plan** prioritizes unfinished tasks whose titles match weak topics. It keeps completed tasks and the daily limit for that plan. If the remaining work cannot fit, the original schedule is preserved.
5. Return to **Dashboard** to start a short focus session. Progress saves after each step. A timed mock exam continues to count down after leaving the page.

See the [guided demo](docs/demo-walkthrough.md) for a reproducible example.

## How it works

| Module | Responsibility |
| --- | --- |
| Flask and Jinja | Account sessions, CSRF checks, course ownership, search, forms and responsive pages |
| `database.py` | SQLite tables, foreign keys and additive upgrades of existing databases |
| `learning.py` | Ranks courses by mistakes, exam proximity, due reviews, incomplete tasks and first-attempt accuracy |
| `study_runs.py` and `workspace_routes.py` | Build sessions, record each answer, enforce exam deadlines and serve personalized reports |
| `quiz_logic.py` and `flashcards_routes.py` | Score answers, track review outcomes and update recall intervals |
| `ai_service.py` and `study_sources.py` | Request Gemini output, handle temporary server errors, check source text and create PDFs |

First-attempt accuracy counts the original questions in each newly generated quiz. Focused reviews, repeated practice and mock exams are tracked separately. Topic labels require at least three questions. Below 65% is marked **Needs review**, 65–84% **Developing**, and 85% or above **Strong**. Course materials act as a fallback when older questions have no topic label. None of these measures predicts an exam grade.

The first flashcard ratings schedule **Again** in ten minutes, **Hard** in one day, **Good** in three days and **Easy** in seven days. Later intervals adapt to prior ratings. Due times use UTC. Quiz generation may sample long documents. Scanned PDFs require text extraction before upload. A revision sheet can span multiple pages for long responses.

## Development and verification

Run the offline suites with a temporary database and mocked AI calls. Node.js is only needed for the optional JavaScript syntax check.

```bash
python -m unittest discover -s tests -v
python -m unittest test_quiz -v
node --check static/js/script.js
```

[GitHub Actions](.github/workflows/tests.yml) runs these checks on pushes and pull requests. No Gemini secret is needed in CI. The optional scripts `test_ai.py` and `test_summary_qa.py` make live requests when invoked directly.

The local server is for development. Set a stable, private `SECRET_KEY` if sessions must survive restarts. Keep secrets and `study.db` out of Git. Back up an existing database before upgrading. AI actions send the selected material and relevant prompts to Gemini. Only use material you are permitted to share.

## Team

| Contributor | Areas of work |
| --- | --- |
| Rümeysa · @rsultancemaloglu | Written notes, integration, dashboard, personalized study workflows and testing |
| Sıla · @ssilademirell | Original prototype, summaries, source-based Q&A and demo materials |
| Ebrar · @ebrartaspinar | Quiz validation, retries, scoring and feedback |
| Elif · @elifbozdemir | Material forms, PDF and note interactions, setup documentation |

[Repository and development history](https://github.com/ssilademirell/AI-Powered-Smart-Study-Assistant)
