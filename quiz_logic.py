import json


def calculate_quiz_percentage(score, total_questions):
    try:
        total = int(total_questions)
    except (TypeError, ValueError):
        return 0

    if total <= 0:
        return 0

    try:
        score_value = int(score)
    except (TypeError, ValueError):
        score_value = 0

    percentage = round(score_value * 100 / total)
    return max(0, min(100, percentage))


def _safe_json_list(raw_value):
    if not raw_value:
        return []

    try:
        parsed = json.loads(raw_value)
    except (TypeError, ValueError):
        return []

    return parsed if isinstance(parsed, list) else []


def _option_letters(count):
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return [letters[index] if index < len(letters) else str(index + 1) for index in range(count)]


def build_quiz_results(quiz):
    questions = _safe_json_list(quiz["questions"])

    answers = _safe_json_list(quiz["student_answers"])

    results = []

    for index, question in enumerate(questions):
        if not isinstance(question, dict):
            question = {}

        options = question.get("options")
        if not isinstance(options, list):
            options = []
        options = [str(option) for option in options]

        correct_index = question.get("correct_index")
        if (
            isinstance(correct_index, int)
            and not isinstance(correct_index, bool)
            and 0 <= correct_index < len(options)
        ):
            correct = correct_index
        else:
            correct = -1

        raw_selected = answers[index] if index < len(answers) else -1
        if (
            isinstance(raw_selected, int)
            and not isinstance(raw_selected, bool)
            and 0 <= raw_selected < len(options)
        ):
            selected = raw_selected
        else:
            selected = -1

        is_unanswered = selected == -1

        results.append(
            {
                "question": str(question.get("question") or ""),
                "options": options,
                "idx": index,
                "source_id": question.get("source_id"),
                "source_name": question.get("source_name"),
                "topic": str(question.get("topic") or "").strip()[:90],
                "quote": question.get("quote") or "",
                "page": question.get("page"),
                "option_letters": _option_letters(len(options)),
                "selected": selected,
                "correct": correct,
                "explanation": str(question.get("explanation") or ""),
                "is_correct": (not is_unanswered and correct != -1 and selected == correct),
                "is_unanswered": is_unanswered,
            }
        )

    return results


def missed_quiz_questions(results):
    return [
        result
        for result in results
        if not result["is_correct"]
        and result["question"].strip()
        and result["correct"] >= 0
        and len(result["options"]) >= 2
        and len(set(result["options"])) == len(result["options"])
    ]


def validate_and_score_quiz(questions, submitted_answers):
    if not questions or len(submitted_answers) != len(questions):
        return False, "Please answer all questions.", 0

    cleaned_answers = []
    score = 0

    for index, question in enumerate(questions):
        options = question.get("options", [])
        raw_val = submitted_answers[index]

        if raw_val is None or not isinstance(raw_val, int) or isinstance(raw_val, bool):
            return False, f"Question {index + 1} has an invalid answer format.", 0

        if raw_val < 0 or raw_val >= len(options):
            return False, f"Question {index + 1} has an invalid selection.", 0

        cleaned_answers.append(raw_val)
        if raw_val == question["correct_index"]:
            score += 1

    return True, cleaned_answers, score
