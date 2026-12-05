from modules.answer_evaluator import evaluate_answer

question = "What are Python data types?"

reference = """
Integer stores whole numbers.
Float stores decimal numbers.
String stores text.
Boolean represents True or False.
"""

answer = """
Python is a programming language.
It is used to build applications.
"""

result = evaluate_answer(question, answer, reference)

print("Score:", result["score"], "/ 10")
print("Similarity:", result["similarity"])
print("Method:", result["evaluation_method"])
print("Matched Points:", result["matched_key_points"])
print("Missing Points:", result["missing_key_points"])
print("Feedback:", result["feedback"])