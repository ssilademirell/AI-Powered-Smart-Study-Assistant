# Smart Study Assistant demo

## Rehearsal on 17 December

1. Start a clean checkout containing the PDF flow, the integrated written-note form and storage, and the Dashboard card. Follow the [local setup guide](yerel-kurulum.md) and set your own `GEMINI_API_KEY` in the local `.env` file.
2. Sign in with a demo account and create a **Databases** course. Upload `test-data/sample_lecture_note.pdf` if it is available. Save the text below as a written note titled **Transaction basics**.
3. Generate an **English** summary and ask “Which operation cancels a transaction according to this note?” Check that the answer names **ROLLBACK**. Complete a short quiz and keep its actual score ready to show.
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
| 40–55 s | Open the completed quiz result. State the score shown from the real run. |
| 55–70 s | Show the topics in **Study Tracker** and explain how they feed the course study plan. |
| 70–90 s | On Dashboard, point to the **Next Study Task** card’s course, topic, date, and minutes. Choose **Open Study Plan**, mark the task complete, and return to Dashboard to show the next pending task. |
