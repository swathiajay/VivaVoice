"""
VivaVoice - Weak Topic Detector

Features:
1. Topic-wise performance analysis
2. Weak topic identification
3. Overall performance calculation
4. Revision recommendations
5. Topic priority classification
6. Weakest topic detection
7. Performance status
8. Progress tracking
9. Invalid score handling
"""

from collections import defaultdict
import math


# ==================================================
# 1. PERFORMANCE CONFIGURATION
# ==================================================

WEAK_THRESHOLD = 5.0
STRONG_THRESHOLD = 7.5

MAX_SCORE = 10.0

WEAK_STATUS = "Weak"
PRACTICE_STATUS = "Needs Practice"
STRONG_STATUS = "Strong"


# ==================================================
# 2. HELPER: GET ATTEMPT VALUE
# ==================================================

def get_attempt_value(attempt, key, default=None):

    if isinstance(attempt, dict):
        return attempt.get(key, default)

    try:
        return attempt[key]

    except (KeyError, IndexError, TypeError):
        return default


# ==================================================
# 3. HELPER: VALIDATE SCORE
# ==================================================

def get_valid_score(attempt):

    try:

        score = float(
            get_attempt_value(attempt, "score", 0)
        )

        if not math.isfinite(score):
            return None

        if 0 <= score <= MAX_SCORE:
            return score

    except (ValueError, TypeError):
        pass

    return None


# ==================================================
# 4. HELPER: NORMALIZE TOPIC
# ==================================================

def normalize_topic(topic):

    if topic is None:
        return ""

    return " ".join(
        str(topic).strip().split()
    )


# ==================================================
# 5. GET PERFORMANCE STATUS
# ==================================================

def get_performance_status(average_score):

    if average_score < WEAK_THRESHOLD:

        return WEAK_STATUS

    elif average_score < STRONG_THRESHOLD:

        return PRACTICE_STATUS

    return STRONG_STATUS


# ==================================================
# 6. ANALYZE TOPIC PERFORMANCE
# ==================================================

def analyze_topic_performance(attempts):

    topic_scores = defaultdict(list)

    if not attempts:
        attempts = []

    for attempt in attempts:

        topic = normalize_topic(
            get_attempt_value(attempt, "topic", "")
        )

        score = get_valid_score(attempt)

        if topic and score is not None:

            topic_scores[topic].append(score)

    topic_details = []

    for topic, scores in topic_scores.items():

        average = sum(scores) / len(scores)

        status = get_performance_status(average)

        topic_details.append({

            "topic": topic,

            "average_score": round(average, 2),

            "attempts": len(scores),

            "highest_score": round(max(scores), 2),

            "lowest_score": round(min(scores), 2),

            "status": status

        })

    # Lowest-performing topics first.
    topic_details.sort(
        key=lambda item: (
            item["average_score"],
            item["topic"].lower()
        )
    )

    weak_topics = [

        item for item in topic_details

        if item["status"] == WEAK_STATUS

    ]

    practice_topics = [

        item for item in topic_details

        if item["status"] == PRACTICE_STATUS

    ]

    strong_topics = [

        item for item in topic_details

        if item["status"] == STRONG_STATUS

    ]

    # Overall recommendation.
    if weak_topics:

        recommendation = (
            "Focus on your weak topics first. "
            "Revise basic concepts and practise more viva questions."
        )

    elif practice_topics:

        recommendation = (
            "Your performance is improving. "
            "Practise topics that need additional attention."
        )

    elif strong_topics:

        recommendation = (
            "Excellent performance! Continue practising "
            "to maintain your knowledge."
        )

    else:

        recommendation = (
            "Complete more viva attempts to receive "
            "personalized learning recommendations."
        )

    return {

        "topic_details": topic_details,

        "weak_topics": weak_topics,

        "practice_topics": practice_topics,

        "strong_topics": strong_topics,

        "recommendation": recommendation

    }


# ==================================================
# 7. OVERALL PERFORMANCE
# ==================================================

def get_overall_performance(attempts):

    scores = []

    if not attempts:
        return 0.0

    for attempt in attempts:

        score = get_valid_score(attempt)

        if score is not None:
            scores.append(score)

    if not scores:
        return 0.0

    average = sum(scores) / len(scores)

    return round(average, 2)


# ==================================================
# 8. GET WEAKEST TOPIC
# ==================================================

def get_weakest_topic(attempts):

    analysis = analyze_topic_performance(attempts)

    if not analysis["topic_details"]:
        return None

    return analysis["topic_details"][0]


# ==================================================
# 9. GET TOP WEAK TOPICS
# ==================================================

def get_top_weak_topics(attempts, limit=3):

    analysis = analyze_topic_performance(attempts)

    return analysis["weak_topics"][:max(0, int(limit))]


# ==================================================
# 10. REVISION RECOMMENDATIONS
# ==================================================

def get_revision_recommendations(attempts):

    analysis = analyze_topic_performance(attempts)

    recommendations = []

    for item in analysis["topic_details"]:

        if item["status"] == WEAK_STATUS:

            priority = "High"

            message = (
                "Revise the basic concepts and practise "
                "more questions on this topic."
            )

        elif item["status"] == PRACTICE_STATUS:

            priority = "Medium"

            message = (
                "Review important concepts and practise "
                "additional viva questions."
            )

        else:

            priority = "Low"

            message = (
                "Good performance. Continue practising "
                "to maintain your score."
            )

        recommendations.append({

            "topic": item["topic"],

            "average_score": item["average_score"],

            "attempts": item["attempts"],

            "priority": priority,

            "recommendation": message

        })

    return recommendations


# ==================================================
# 11. TOPIC PERFORMANCE SUMMARY
# ==================================================

def get_topic_summary(attempts):

    analysis = analyze_topic_performance(attempts)

    return {

        "total_topics": len(
            analysis["topic_details"]
        ),

        "weak_topics_count": len(
            analysis["weak_topics"]
        ),

        "practice_topics_count": len(
            analysis["practice_topics"]
        ),

        "strong_topics_count": len(
            analysis["strong_topics"]
        ),

        "overall_average": get_overall_performance(
            attempts
        ),

        "weakest_topic": get_weakest_topic(
            attempts
        ),

        "recommendation": analysis["recommendation"]

    }


# ==================================================
# 12. GET NEXT REVISION TOPIC
# ==================================================

def get_next_revision_topic(attempts):

    recommendations = get_revision_recommendations(
        attempts
    )

    if not recommendations:
        return None

    # High priority first, then lowest average score.
    priority_order = {
        "High": 1,
        "Medium": 2,
        "Low": 3
    }

    recommendations.sort(
        key=lambda item: (
            priority_order[item["priority"]],
            item["average_score"]
        )
    )

    return recommendations[0]


# ==================================================
# 13. COMPARE TOPIC PERFORMANCE
# ==================================================

def compare_topic_performance(attempts, topic):

    target_topic = normalize_topic(topic).lower()

    analysis = analyze_topic_performance(attempts)

    for item in analysis["topic_details"]:

        if item["topic"].lower() == target_topic:

            return item

    return None


# ==================================================
# 14. TEST WEAK TOPIC DETECTOR
# ==================================================

def test_weak_topic_detector():

    sample_attempts = [

        {
            "topic": "Python Functions",
            "score": 4.0
        },

        {
            "topic": "Python Functions",
            "score": 3.5
        },

        {
            "topic": "Python Functions",
            "score": 5.0
        },

        {
            "topic": "Python Loops",
            "score": 8.0
        },

        {
            "topic": "Python Loops",
            "score": 9.0
        },

        {
            "topic": "Python Variables",
            "score": 6.0
        },

        {
            "topic": "Python Variables",
            "score": 6.5
        }

    ]

    print("\nVIVAVOICE WEAK TOPIC DETECTOR")
    print("=" * 50)

    analysis = analyze_topic_performance(
        sample_attempts
    )

    print("\nTOPIC PERFORMANCE")

    for item in analysis["topic_details"]:

        print(
            f"\nTopic: {item['topic']}"
        )

        print(
            f"Average: {item['average_score']}/10"
        )

        print(
            f"Attempts: {item['attempts']}"
        )

        print(
            f"Status: {item['status']}"
        )

    print("\nWEAKEST TOPIC")

    print(
        get_weakest_topic(sample_attempts)
    )

    print("\nOVERALL PERFORMANCE")

    print(
        get_overall_performance(sample_attempts)
    )

    print("\nREVISION RECOMMENDATIONS")

    for item in get_revision_recommendations(
        sample_attempts
    ):

        print(item)

    print("\nNEXT REVISION TOPIC")

    print(
        get_next_revision_topic(sample_attempts)
    )

    print("\nOVERALL RECOMMENDATION")

    print(
        analysis["recommendation"]
    )


if __name__ == "__main__":

    test_weak_topic_detector()