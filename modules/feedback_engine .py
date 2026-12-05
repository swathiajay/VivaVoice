"""
VivaVoice - Personalised Feedback Engine

Builds feedback from the student's ACTUAL answer and ACTUAL history
(no generic tips, no LLM needed):

    - what was right / missed / wrong in this answer
    - strengths, weaknesses and "not understood" topics
    - gaps that keep repeating across attempts
    - mistakes to avoid
    - a short, ordered study plan
"""

import re
from collections import Counter


STRONG_AVG = 7.0
WEAK_AVG = 5.0
NOT_UNDERSTOOD_AVG = 3.5

MISTAKE_PREFIX = "You wrote"


def _score(item):
    try:
        return float(item.get("score"))
    except (TypeError, ValueError, AttributeError):
        return None


def _norm(text):
    return re.sub(r"\W+", " ", str(text or "").lower()).strip()


def _mean(values):
    return sum(values) / len(values) if values else 0.0


def _topic_stats(attempts):
    """attempts are assumed NEWEST FIRST (as returned by get_all_attempts)."""

    grouped = {}

    for item in attempts or []:

        score = _score(item)

        if score is None:
            continue

        name = str(item.get("topic") or "General").strip() or "General"

        grouped.setdefault(_norm(name), {"name": name, "scores": []})
        grouped[_norm(name)]["scores"].append(score)

    stats = []

    for entry in grouped.values():

        scores = entry["scores"]

        stats.append({
            "topic": entry["name"],
            "attempts": len(scores),
            "average": round(_mean(scores), 1),
            "latest": scores[0],
            "best": max(scores),
            "worst": min(scores),
        })

    return stats


def _overall_trend(attempts):

    scores = [s for s in (_score(a) for a in attempts or []) if s is not None]

    if len(scores) < 4:
        return "new" if len(scores) < 2 else "steady"

    recent = _mean(scores[:3])
    earlier = _mean(scores[3:6])

    if recent - earlier >= 1.0:
        return "improving"

    if earlier - recent >= 1.0:
        return "declining"

    return "steady"


def _recurring_gaps(attempts, minimum=2):

    counter = Counter()
    display = {}

    for item in attempts or []:

        for point in item.get("missed_points") or []:

            point = str(point).strip()

            if not point or point.startswith(MISTAKE_PREFIX):
                continue

            key = _norm(point)

            counter[key] += 1
            display.setdefault(key, point)

    return [
        {"point": display[key], "times": times}
        for key, times in counter.most_common()
        if times >= minimum
    ][:4]


def _past_mistakes(attempts):

    seen = []

    for item in attempts or []:

        for point in item.get("missed_points") or []:

            point = str(point).strip()

            if point.startswith(MISTAKE_PREFIX) and point not in seen:
                seen.append(point)

    return seen[:3]


def build_personalised_feedback(
    evaluation,
    attempts,
    topic,
    source_page=None
):
    """
    evaluation : dict returned by evaluate_answer()
    attempts   : get_all_attempts(student_id) AFTER saving this attempt
    topic      : topic of the current question
    """

    evaluation = evaluation or {}

    score = float(evaluation.get("score") or 0.0)

    matched = list(evaluation.get("matched_key_points") or [])
    partial = list(evaluation.get("partial_key_points") or [])
    missing = list(evaluation.get("missing_key_points") or [])
    mistakes = list(evaluation.get("incorrect_key_points") or [])

    stats = _topic_stats(attempts)

    strengths = sorted(
        [
            s for s in stats
            if s["average"] >= STRONG_AVG and s["latest"] >= 6.5
        ],
        key=lambda s: -s["average"]
    )

    weaknesses = sorted(
        [
            s for s in stats
            if s["average"] < WEAK_AVG or s["latest"] < 4
        ],
        key=lambda s: s["average"]
    )

    not_understood = [
        s for s in stats
        if s["attempts"] >= 2 and s["average"] < NOT_UNDERSTOOD_AVG
    ]

    gaps = _recurring_gaps(attempts)

    old_mistakes = [
        m for m in _past_mistakes(attempts) if m not in mistakes
    ]

    trend = _overall_trend(attempts)

    # ---------------- summary ----------------

    total = len(matched) + len(partial) + len(missing) + len(
        [m for m in mistakes if m.startswith(MISTAKE_PREFIX)]
    )

    summary = (
        f"You scored {score:.1f}/10 on {topic or 'this question'}. "
        f"You fully covered {len(matched)} of {max(total, 1)} key points"
    )

    if partial:
        summary += f" and partly covered {len(partial)}"

    summary += "."

    this_topic = next(
        (s for s in stats if _norm(s["topic"]) == _norm(topic)),
        None
    )

    if this_topic and this_topic["attempts"] >= 2:
        summary += (
            f" Your average on {this_topic['topic']} is "
            f"{this_topic['average']}/10 over "
            f"{this_topic['attempts']} attempts."
        )

    if trend == "improving":
        summary += " Your recent scores are improving - keep going."

    elif trend == "declining":
        summary += " Your recent scores have dropped; slow down and revise."

    # ---------------- study plan ----------------

    steps = []

    page_text = f" (page {source_page})" if source_page else ""

    if mistakes:
        steps.append(
            "Fix the wrong statement first - " + mistakes[0]
            + ". Re-read that line" + page_text + " and say it aloud."
        )

    gap_list = (missing + partial)[:3]

    if gap_list:
        steps.append(
            "Re-read" + page_text + " and write one sentence for each of: "
            + "; ".join(f'"{g[:80]}"' for g in gap_list) + "."
        )

    if gaps:
        steps.append(
            "You keep missing: \"" + gaps[0]["point"][:90]
            + f"\" ({gaps[0]['times']} attempts). Make a one-line note "
            "of it and revise it before your next attempt."
        )

    other_weak = [
        w for w in weaknesses if _norm(w["topic"]) != _norm(topic)
    ]

    if other_weak:
        steps.append(
            f"Practise {other_weak[0]['topic']} next "
            f"(average {other_weak[0]['average']}/10)."
        )

    if score >= 8 and not mistakes:
        steps.append(
            "Strong answer - try a Hard question on this topic, or move "
            "to a topic you have not practised yet."
        )

    elif score < 4:
        steps.append(
            "Try an Easy question on this topic again after revising; "
            "build up to Medium."
        )

    return {
        "summary": summary,
        "trend": trend,
        "correct": matched,
        "partly_correct": partial,
        "missed": missing,
        "mistakes": mistakes,
        "mistakes_to_avoid": mistakes + old_mistakes,
        "strengths": strengths[:4],
        "weaknesses": weaknesses[:4],
        "not_understood": not_understood[:4],
        "recurring_gaps": gaps,
        "next_steps": steps[:5],
        "topic_stats": stats,
    }
