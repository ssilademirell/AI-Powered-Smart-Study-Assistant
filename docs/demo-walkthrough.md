# Smart Study Assistant demo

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
