# Smart Study Assistant demo

## Optional level check and personalized study

Start with a student who has five minutes before class. Use a demonstration account and materials you can share.

1. Save a note and show the automatically prepared topics. Start a short session immediately. Return to the course to show that **Check my level** is optional.
2. Open a saved example that draws from two sources. Follow the verified quote to its highlighted PDF page. Point out that the quote can be checked independently.
3. Correct a mistake in **Mistake notebook**. Compare the first and latest answers on **Progress**, then show the next review date. If time permits, miss that question in a mock exam and show that it reopens.
4. In **Study planner**, share a weekly limit across two courses and leave a day free. Show the distribution before the nearer exam. Rebalance unfinished work and point out a completed task that stayed in place.

Keep a saved quiz and summary available for the presentation. Live generation depends on network access and Gemini availability. A five-question check gives a starting point, not an exam prediction.

## Presentation walkthrough

Prepare a course with a note, one completed quiz, several cards and a future exam. Use the sample text below if needed. Keep the saved summary and an existing quiz available in case the network is unavailable.

1. In **My courses**, open the material. Ask what ROLLBACK does. Compare the quoted passage with the source. Ask an unrelated question to demonstrate the unsupported-answer response.
2. Complete a practice quiz with a missed answer. Show the first score and the new entry in **Mistake notebook**.
3. Open the dashboard. Read the reasons for the recommendation and choose a five-minute session. Save and exit after the first step, then resume.
4. Open **Progress**. A corrected answer changes recovery while the initial score remains visible. Show the next card date after rating a card.
5. Open **Exam prep** and start a short mock exam. Answers appear when the session ends. Show how **Study planner** moves unfinished work when there is enough time.
6. Show the Python rules in `learning.py`, the tests and the team's actual commits.

## Rehearsal on 17 December

1. Start a clean checkout containing the PDF flow, the integrated written-note form and storage, and the Dashboard card. Follow the [local setup guide](yerel-kurulum.md) and set your own `GEMINI_API_KEY` in the local `.env` file.
2. Sign in with a demo account and create a **Databases** course. Upload `test-data/sample_lecture_note.pdf` if it is available. Save the text below as a written note titled **Transaction basics**.
3. Generate an **English** summary and ask “Which operation cancels a transaction according to this note?” Check that the answer names **ROLLBACK**. Complete a short quiz, then choose **Review missed questions** from its results. Correct the missed answer in the focused review and keep both scores ready to show.
4. Extract topics from a course material in **Study Tracker** and create a **Study Planner** plan with at least two pending tasks. Check that the Dashboard card shows the earliest task and that completing it advances the card. Reset the task to pending for the demo.

```text
TRANSACTIONS
A transaction groups operations into one unit of work.

COMMIT AND ROLLBACK
COMMIT saves the changes made by a transaction.
ROLLBACK cancels a transaction and undoes its uncommitted changes.
```

## 90-second live demo on 18 December

| Time | Show |
| --- | --- |
| 0–15 s | Open the Databases course. Show where a student adds a PDF or a written note and open **Transaction basics**. |
| 15–40 s | Open the saved English summary and the assistant answer. Point to **ROLLBACK** in the answer and in the source note. |
| 40–60 s | Open the completed quiz result and its focused review. Show how the review contains only missed questions and reports the corrected answers. |
| 60–75 s | Show the topics in **Study Tracker** and explain how they feed the course study plan. |
| 75–90 s | On Dashboard, open the next saved study task, mark it complete, and return to show the next pending task. |
