from modules.weak_topic_detector import (
    analyze_topic_performance,
    get_overall_performance
)

attempts = [
    {"topic": "Python Basics", "score": 9},
    {"topic": "Python Basics", "score": 8},
    {"topic": "Loops", "score": 7},
    {"topic": "Loops", "score": 6},
    {"topic": "Functions", "score": 3},
    {"topic": "Functions", "score": 4},
    {"topic": "OOP", "score": 2},
    {"topic": "OOP", "score": 3}
]

result = analyze_topic_performance(attempts)

print("STRONG TOPICS:")
print(result["strong_topics"])

print("\nWEAK TOPICS:")
print(result["weak_topics"])

print("\nTOPICS NEEDING PRACTICE:")
print(result["practice_topics"])

print("\nRECOMMENDATION:")
print(result["recommendation"])

print("\nOVERALL SCORE:")
print(get_overall_performance(attempts))