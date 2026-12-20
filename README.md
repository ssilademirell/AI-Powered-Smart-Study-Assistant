# Smart Study Assistant

An AI-powered smart study assistant designed to enhance students' learning experience through intelligent course material analysis, automatic summarization, interactive question answering, personalized study plans, quiz generation, and flashcards.

## Initial Prototype

The initial StudyDemo prototype was developed by Sıla (`@ssilademirell`). The team imported the shared local archive of this prototype into the repository on December 7, 2026 for collaborative development.

For additional Windows-specific notes, see the [local setup and trial guide](docs/yerel-kurulum.md).

## Features
- **Course Management:** Create and organize courses from the dashboard.
- **Study Materials (PDF & Written Notes):** Upload PDF lecture notes (max 10 MB, 200 pages) or add written notes directly. Both types can be previewed inline and opened in a new browser tab.
- **AI-Powered Learning:** Generate summaries, practice quizzes, flashcards, and ask questions about your materials using the AI Assistant.
- **Focused Review:** Revisit missed quiz questions with shuffled choices, track corrected answers, and resume pending reviews from the dashboard.
- **Study Planner & Tracker:** Organize study tasks and track upcoming items directly from the dashboard.

## Prerequisites
- Python 3.10 or higher
- A Google Gemini API key (`GEMINI_API_KEY`)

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

4. **Set your Gemini API key:**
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
     py app.py
     ```
   - **macOS / Linux:**
     ```bash
     python3 app.py
     ```

6. **Open in your browser:** http://127.0.0.1:5001

## Usage

1. **Sign Up / Sign In:** Create an account or log in to access your workspace.
2. **Create a Course:** Navigate to **My Courses** and add a new course.
3. **Add Study Materials:** Open a course and choose one of the input tabs:
   - **Upload PDF:** Select a `.pdf` file (up to 10 MB and 200 pages) and click **Upload PDF**.
   - **Add Written Note:** Enter a note title (up to 100 characters) and note content (up to 100,000 characters), then click **Save Written Note**.
4. **View & Study:**
   - Click **View Original PDF** or **View Full Note** to open the material in a new tab.
   - Use **Generate Summary**, **Quick Practice**, or **Ask AI** directly from any material card.
5. **Review Your Mistakes:** After completing a quiz, choose **Review missed questions** to practice the questions you answered incorrectly. The review result shows how many previously missed questions you corrected.
