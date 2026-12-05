"""
VivaVoice - Adaptive Difficulty Module

Features:
1. Adaptive difficulty selection
2. Recent score analysis
3. Difficulty progression
4. Weakest topic identification
5. Topic performance analysis
6. Score validation
7. Adaptive recommendations
8. Next practice topic selection
9. Complete adaptive summary

Difficulty Levels:
Easy -> Medium -> Hard
"""

import math


# ==================================================
# 1. CONFIGURATION
# ==================================================

LEVELS = ["Easy", "Medium", "Hard"]

INCREASE_THRESHOLD = 8.0
DECREASE_THRESHOLD = 5.0

MINIMUM_ATTEMPTS = 2
RECENT_ATTEMPTS = 3

WEAK_TOPIC_THRESHOLD = 5.0
STRONG_TOPIC_THRESHOLD = 7.5


# ==================================================
# 2. SCORE VALIDATION
# ==================================================

def validate_score(score):
    """Validate scores between 0 and 10."""

    try:
        score = float(score)

        if not math.isfinite(score):
            return None

        if not 0 <= score <= 10:
            return None

        return score

    except (ValueError, TypeError):
        return None


# ==================================================
# 3. DIFFICULTY VALIDATION
# ==================================================

def validate_difficulty(current):

    if not isinstance(current, str):
        return "Medium"

    current = current.strip().title()

    if current not in LEVELS:
        return "Medium"

    return current


# ==================================================
# 4. RECENT SCORE ANALYSIS
# ==================================================

def get_recent_scores(recent_scores):
    """Return the last three valid scores."""

    valid_scores = []

    for score in (recent_scores or []):

        validated = validate_score(score)

        if validated is not None:
            valid_scores.append(validated)

    return valid_scores[-RECENT_ATTEMPTS:]


def calculate_average_score(scores):

    if not scores:
        return None

    return sum(scores) / len(scores)


# ==================================================
# 5. NEXT DIFFICULTY
# ==================================================

def next_difficulty(recent_scores, current="Medium"):
    """
    Select the next difficulty based on recent scores.

    Average >= 8: Increase difficulty.
    Average < 5: Decrease difficulty.
    Otherwise: Maintain difficulty.

    Minimum two valid attempts are required.
    """

    current = validate_difficulty(current)

    scores = get_recent_scores(recent_scores)

    if len(scores) < MINIMUM_ATTEMPTS:
        return current

    average = calculate_average_score(scores)

    index = LEVELS.index(current)

    if average >= INCREASE_THRESHOLD:

        index = min(
            index + 1,
            len(LEVELS) - 1
        )

    elif average < DECREASE_THRESHOLD:

        index = max(
            index - 1,
            0
        )

    return LEVELS[index]


# ==================================================
# 6. DIFFICULTY RECOMMENDATION
# ==================================================

def get_difficulty_recommendation(
    recent_scores,
    current="Medium"
):
    """Return difficulty recommendation and explanation."""

    current = validate_difficulty(current)

    scores = get_recent_scores(recent_scores)

    average = calculate_average_score(scores)

    next_level = next_difficulty(
        recent_scores,
        current
    )

    if average is None:

        reason = (
            "No valid scores available. "
            "Maintain the current difficulty."
        )

        status = "Insufficient Data"

    elif len(scores) < MINIMUM_ATTEMPTS:

        reason = (
            "More attempts are required "
            "before adjusting difficulty."
        )

        status = "Insufficient Data"

    elif average >= INCREASE_THRESHOLD:

        reason = (
            "Excellent performance! "
            "Increase the difficulty level."
        )

        status = "Strong Performance"

    elif average < DECREASE_THRESHOLD:

        reason = (
            "The student needs more practice. "
            "Reduce the difficulty level."
        )

        status = "Needs Improvement"

    else:

        reason = (
            "Performance is satisfactory. "
            "Maintain the current difficulty."
        )

        status = "Average Performance"

    return {
        "current_difficulty": current,
        "recommended_difficulty": next_level,
        "average_score": (
            round(average, 2)
            if average is not None
            else None
        ),
        "recent_scores": scores,
        "attempts": len(scores),
        "status": status,
        "reason": reason
    }


# ==================================================
# 7. PICK WEAKEST TOPIC
# ==================================================

def pick_weakest_topic(topic_details):
    """
    Identify the topic with the lowest average score.

    Expected input:

    [
        {"topic": "Lists", "average_score": 4.5},
        {"topic": "Tuples", "average_score": 8.0}
    ]

    Returns topic name or None.
    """

    if not topic_details:
        return None

    valid_topics = []

    for item in topic_details:

        if not isinstance(item, dict):
            continue

        topic = item.get("topic")

        if not isinstance(topic, str):
            continue

        topic = topic.strip()

        if not topic:
            continue

        score = validate_score(
            item.get("average_score")
        )

        if score is None:
            continue

        valid_topics.append(
            (score, topic)
        )

    if not valid_topics:
        return None

    weakest = min(
        valid_topics,
        key=lambda item: item[0]
    )

    return weakest[1]


# ==================================================
# 8. TOPIC PERFORMANCE ANALYSIS
# ==================================================

def analyze_topic_performance(topic_details):
    """
    Categorize topics into weak, average and strong.
    """

    weak_topics = []
    average_topics = []
    strong_topics = []

    if not topic_details:

        return {
            "weak_topics": [],
            "average_topics": [],
            "strong_topics": [],
            "total_topics": 0
        }

    for item in topic_details:

        if not isinstance(item, dict):
            continue

        topic = item.get("topic")

        if not isinstance(topic, str):
            continue

        topic = topic.strip()

        if not topic:
            continue

        score = validate_score(
            item.get("average_score")
        )

        if score is None:
            continue

        result = {
            "topic": topic,
            "average_score": round(score, 2)
        }

        if score < WEAK_TOPIC_THRESHOLD:

            weak_topics.append(result)

        elif score >= STRONG_TOPIC_THRESHOLD:

            strong_topics.append(result)

        else:

            average_topics.append(result)

    return {
        "weak_topics": weak_topics,
        "average_topics": average_topics,
        "strong_topics": strong_topics,
        "total_topics": (
            len(weak_topics)
            + len(average_topics)
            + len(strong_topics)
        )
    }


# ==================================================
# 9. NEXT PRACTICE TOPIC
# ==================================================

def get_next_practice_topic(topic_details):
    """
    Recommend the weakest topic for revision.
    """

    weakest = pick_weakest_topic(
        topic_details
    )

    if weakest:

        return {
            "topic": weakest,
            "reason": (
                "This topic has the lowest "
                "average performance."
            )
        }

    return {
        "topic": None,
        "reason": (
            "No valid topic performance data available."
        )
    }


# ==================================================
# 10. COMPLETE ADAPTIVE SUMMARY
# ==================================================

def get_adaptive_summary(
    recent_scores,
    current_difficulty,
    topic_details
):
    """
    Generate a complete adaptive learning summary.
    """

    difficulty = get_difficulty_recommendation(
        recent_scores,
        current_difficulty
    )

    topic_analysis = analyze_topic_performance(
        topic_details
    )

    next_topic = get_next_practice_topic(
        topic_details
    )

    return {
        "difficulty": difficulty,
        "topic_analysis": topic_analysis,
        "next_practice_topic": next_topic
    }


# ==================================================
# 11. ADAPTIVE DIFFICULTY TEST
# ==================================================

if __name__ == "__main__":

    print("\n===== VIVAVOICE ADAPTIVE TEST =====")

    scores = [9, 8, 9]

    topics = [
        {
            "topic": "Lists",
            "average_score": 8.5
        },
        {
            "topic": "Tuples",
            "average_score": 4.2
        },
        {
            "topic": "Dictionary",
            "average_score": 6.5
        }
    ]

    result = get_adaptive_summary(
        recent_scores=scores,
        current_difficulty="Medium",
        topic_details=topics
    )

    print("\nDifficulty Recommendation:")

    print(
        result["difficulty"]
    )

    print("\nTopic Performance:")

    print(
        result["topic_analysis"]
    )

    print("\nNext Practice Topic:")

    print(
        result["next_practice_topic"]
    )

    print("\n===== TEST COMPLETED =====")