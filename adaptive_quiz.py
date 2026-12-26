"""Choose difficulty and source coverage from answers available before the new quiz."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from study_sources import source_pages, verify


def difficulty_for(questions):
    if len(questions) < 3:
        return "Medium"
    accuracy = sum(q["current"] for q in questions) / len(questions)
    if accuracy < 0.65:
        return "Easy"
    if accuracy >= 0.85:
        return "Hard"
    return "Medium"


def targets(course, sources, count, level, kind):
    # Cover each selected document before giving extra questions to weak areas.
    by_source = {m["id"]: [q for q in course["bank"] if q["mid"] == m["id"]] for m in sources}
    weights = {mid: 1 + min(4, sum(not q["current"] for q in qs)) for mid, qs in by_source.items()}
    allocation = Counter({mid: 1 for mid in by_source})
    adaptive = level == "Adaptive"
    for _ in range(count - len(sources)):
        mid = min(by_source, key=lambda k: allocation[k] / (weights[k] if adaptive else 1))
        allocation[mid] += 1
    # A five-file check may only have one answer per source. Use that check's
    # overall result as a starting point until each source has enough answers.
    diagnostics = {}
    for q in course["bank"]:
        if q.get("diagnostic"):
            diagnostics.setdefault(q["qid"], []).append(q)
    for material in sources:
        mid = material["id"]
        bank = by_source[mid]
        weak = Counter(q["topic"] for q in bank if not q["current"] or q["due"])
        basis = bank
        if adaptive and len(bank) < 3:
            previous = next((q for q in reversed(bank) if q.get("diagnostic")), None)
            if previous:
                basis = diagnostics[previous["qid"]]
        difficulty = difficulty_for(basis) if adaptive else level
        focus = [title for title, _ in weak.most_common(3)] if adaptive else []
        if kind == "diagnostic":
            focus = [t["title"] for t in course["topics"]][:10]
        yield material, allocation[mid], difficulty, focus


def validated_question(item, material, pages):
    if not isinstance(item, dict):
        raise ValueError("Invalid question")
    prompt = item.get("question")
    options = item.get("options")
    correct = item.get("correct_index")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Missing question text")
    if (
        not isinstance(options, list)
        or len(options) != 4
        or not all(isinstance(opt, str) and opt.strip() for opt in options)
        or len({opt.strip().casefold() for opt in options}) != 4
    ):
        raise ValueError("Invalid answer options")
    if type(correct) is not int or not 0 <= correct < 4:
        raise ValueError("Invalid answer")
    quote, page = verify(item.get("quote"), pages)
    return dict(
        question=prompt.strip(),
        options=[o.strip() for o in options],
        correct_index=correct,
        explanation=str(item.get("explanation") or "").strip(),
        topic=str(item.get("topic") or "").strip()[:90],
        quote=quote,
        page=page,
        source_id=material["id"],
        source_name=material["filename"],
    )


def build_set(generate, course, sources, count, level, language, kind):
    plan = list(targets(course, sources, count, level, kind))

    def make(item):
        material, n, difficulty, topics = item
        pages = source_pages(material)
        kwargs = {}
        if topics:
            kwargs["focus_topics"] = topics
        if kind == "diagnostic":
            kwargs["diagnostic"] = True
        for attempt in range(3):
            try:
                candidate = generate(material["content"], n, difficulty, language, **kwargs)
                if not isinstance(candidate, list) or len(candidate) != n:
                    raise ValueError("Invalid question count")
                return [validated_question(q, material, pages) for q in candidate], difficulty
            except ValueError:
                if attempt == 2:
                    raise

    # Each source is an independent request, so ask for them at the same time.
    if len(plan) == 1:
        outcomes = [make(plan[0])]
    else:
        with ThreadPoolExecutor(max_workers=min(5, len(plan))) as pool:
            outcomes = list(pool.map(make, plan))
    result = [q for batch, _ in outcomes for q in batch]
    levels = [difficulty for _, difficulty in outcomes]
    label = level
    if level == "Adaptive":
        label = "Adaptive · " + (levels[0] if len(set(levels)) == 1 else "Mixed")
    return result, label
