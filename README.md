# Smart Study Assistant

Smart Study Assistant turns a student's own PDFs and notes into a daily study session. Start with a note and a few free minutes. The dashboard uses the student's course deadlines and previous answers to suggest what to do next. A correct retry changes the review queue while preserving the original score. The level check and weekly schedule are both optional.

![Example dashboard with a 15-minute study session and an upcoming exam](docs/dashboard.png)

The screenshot uses a demonstration account and sample data. [Open the dashboard in dark mode](docs/dashboard-dark.png) or [view the mobile exam screen](docs/exam-mobile.png).

## Initial Prototype

The initial StudyDemo prototype was developed by Sıla (`@ssilademirell`). The team imported the shared local archive of this prototype into the repository on December 7, 2026 for collaborative development.

For additional Windows-specific notes, see the [local setup and trial guide](docs/yerel-kurulum.md).

## What students can do

Use **Find materials** or press **Ctrl + K** (**Cmd + K** on macOS) outside a session to search by course name, code or file title. Open a result directly in **Ask AI**, **Summarize**, **Quiz** or **Flashcards**. Switching between these tools keeps the main material selected. **Study tools** groups the less frequent destinations in the sidebar.

- **Study by course.** Upload up to five text-based PDFs together (10 MB, 200 pages and 500,000 extracted characters each) or save a written note (up to 100,000 characters). The app extracts headings and up to five starter cards per material locally when possible. Course topics stay editable in Topic tracker.
- **Ask a question.** In the assistant, **Notes first** looks for a passage in your selected materials. For a concept the notes do not explain, it can give a separate **General knowledge** answer without a citation. **Notes only** requires a matching passage and excludes general replies from follow-up context. Use this mode to check what your instructor actually provided. **Auto** follows the language of the question, or you can select English or Turkish. If both models are unavailable, your question stays in the form for a retry.
- **Check an explanation.** Choose a main material and up to four more from the same course for chat, summaries or quizzes. History retains the source selection. When the server matches an excerpt, **Open source** shows the sentence in context without leaving the question. The original note or highlighted PDF page is a second click away. If precise highlighting fails, the link opens the original page. The original file stays unchanged. Students still need to evaluate the interpretation.
- **Prepare a revision sheet.** Choose Detailed, Quick, Key concepts, Exam revision, Simple or Comparison in English or Turkish. Reopen a saved version, generate a fresh one or export it as a PDF.
- **Choose a starting point.** Start studying immediately or expand **Optional level check** on a course and select **Check my level**. This generates five questions from up to five recent sources. Unfinished checks can be resumed or ignored. Only submitted answers affect progress.
- **Practice deliberately.** Resume saved answers, review a missed set, turn a question into a flashcard or try a new scenario. New scenarios require a different prompt, the same answer target and a matching quotation.
- **Plan a session.** Pick 5, 15, 30 or 60 minutes. The preview counts the activities that fit. These can include missed questions, due cards, scheduled work, reading and unaided recall. A wrong answer with a verified quote can lead directly to its passage. Longer readings continue from the last completed excerpt. Use Alt + 1–4 to select an answer during a session, then confirm it. Estimates are upper budgets. A session with limited material can finish early.
- **Prepare for an exam.** See tracked topics with no matching quiz label, revisit weak topics and start a timed or untimed mock exam. The planner can share a weekly time budget across courses.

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

1. Create an account. Select **Create your first course**, enter its name and save it.
2. Upload [the example lecture](test-data/sample_lecture_note.pdf) or select **Write a note**. Later, use **Add material** on the dashboard to skip the course list.
3. Choose **Quiz** beside a material and generate a quiz. After submitting, check the missed questions first. Use **Open source** on a verified quote to read the surrounding passage.
4. From **Dashboard**, choose **Review My Mistakes** to retry all unresolved questions in one course. **Mistake notebook** also lets you retry one question or **Try a new scenario**. A successful correction shows the original and latest course totals and the next check date.
5. Choose 5 minutes under **Today’s focus**. Check the activity counts, start a session, then use **Save & exit** after a step. **Resume** picks up the saved work. Timed exams keep counting down while you are away.

See the [guided demo](docs/demo-walkthrough.md) for a reproducible example.

## Optional planning and practice

- **Adaptive quiz.** Every chosen source gets a question. Sources with unresolved errors receive more of the remaining questions. The generator receives weak topics to prioritize. Difficulty starts at Medium and uses the latest answers for each material. With fewer than three questions, a completed level check that covered this material can supply an initial estimate. Students can also choose Easy, Medium or Hard at any time.
- **Review timing.** A later error in practice, a new scenario or a completed mock exam brings the question back. Correct answers after a mistake schedule checks after 1, 3, 7, 14 and 30 days. Another miss restarts the sequence. An unfinished mock exam keeps answers private until it ends.
- **One record of completed work.** Edit the headings in **Study tools** under **Topic tracker**. Create an exam plan in **Study planner**. Marking a linked task **Done** on the dashboard updates its topic. Checking a topic updates its linked tasks for upcoming exams. When upgrading, the app links existing tasks only if their normalized title matches a single topic in that course.
- **Weekly availability.** Set minutes for each weekday and use zero for a day off. **Save & rebalance** moves unfinished tasks for upcoming exams into available slots. It respects per-plan limits, shared limits and completed tasks. Nearer exams and weak topics get priority. **Rebalance all plans** reruns the schedule when work is overdue. A new plan can use shorter sessions down to ten minutes. If the scheduler cannot place all tasks, existing dates and limits stay unchanged.
- **Source limits.** Summaries and chat accept up to 100,000 combined characters including document labels. Quizzes accept up to 100,000 characters per source and can make multiple AI requests. Removing a material also removes saved outputs that used it in a set. Course-level topics remain available for manual editing.

## How it works

| Module | Responsibility |
| --- | --- |
| Flask and Jinja | Account sessions, CSRF checks, course ownership, search, forms and responsive pages |
| `database.py` | SQLite tables, foreign keys and additive upgrades of existing databases |
| `learning.py` and `attempts.py` | Rank courses by mistakes, exam proximity, due reviews, incomplete tasks and latest answers |
| `adaptive_quiz.py` and `availability.py` | Allocate questions to materials and schedule unfinished tasks across courses |
| `course_setup.py` and `source_sets.py` | Validate uploads, prepare local study aids and track selected sources |
| `study_runs.py` and `workspace_routes.py` | Build sessions, record each answer, enforce exam deadlines and serve personalized reports |
| `quiz_logic.py` and `flashcards_routes.py` | Score answers, track review outcomes and update recall intervals |
| `ai_service.py` and `study_sources.py` | Request Gemini output, handle temporary server errors, check source text and create PDFs |

First-attempt accuracy counts the original questions in each submitted quiz or level check. Focused reviews, new scenarios, repeated practice and mock exams update the latest outcome for the same question. Topic ratings use the latest answers and require at least three distinct questions. Below 65% is marked **Needs review**, 65–84% **Developing**, and 85% or above **Strong**. Course materials act as a fallback when older questions have no topic label. None of these measures predicts an exam grade.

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
