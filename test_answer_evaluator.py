"""
VivaVoice - answer evaluator acceptance tests (10 reviewed answers)

Run from the project folder:
    python test_answer_evaluator.py        (prints a score table, then asserts)
    python -m pytest test_answer_evaluator.py

Targets from the project plan:
    good answers  >= 8 / 10
    wrong answers <= 4 / 10
    partial answers fall between them
    same input -> same score (repeatability)
"""

from modules.answer_evaluator import evaluate_answer


QUESTION = "What is a variable in Python?"

REFERENCE = (
    "A variable is a named memory location used to store a value. "
    "In Python, a variable is created when a value is assigned to it."
)

KEY_POINTS = [
    "A variable is a named memory location",
    "A variable is used to store a value",
    "In Python, a variable is created when a value is assigned to it",
]


GOOD = {
    "good_1_close": (
        "A variable is a named location in memory that is used to store a "
        "value. In Python it is created as soon as you assign a value to it."
    ),
    "good_2_paraphrase": (
        "It is a name that refers to a place in memory where data is kept, "
        "and Python creates it the moment a value gets assigned."
    ),
    "good_3_short": (
        "A variable is a named memory location that stores a value, created "
        "when a value is assigned in Python."
    ),
    "good_4_plural": (
        "Variables are named storage locations in memory. They hold values, "
        "and in Python a variable comes into existence when you assign a "
        "value to it."
    ),
}

PARTIAL = {
    "partial_1_one_idea": (
        "A variable is a named place in memory."
    ),
    "partial_2_two_ideas": (
        "A variable is a named memory location used to store data."
    ),
    "partial_3_creation": (
        "Variables are created when you assign values to them in Python and "
        "they store data."
    ),
}

WRONG = {
    "wrong_1_confused": (
        "A variable is a loop that repeats a block of code until a "
        "condition becomes false."
    ),
    "wrong_2_unrelated": (
        "Python is a programming language created by Guido van Rossum."
    ),
    "wrong_3_keyword_stuffing": (
        "variable memory location store value named created assigned Python"
    ),
}


def score(answer):

    return evaluate_answer(
        QUESTION, answer, REFERENCE, key_points=KEY_POINTS
    )


def print_table():

    groups = (("GOOD", GOOD), ("PARTIAL", PARTIAL), ("WRONG", WRONG))

    method = score(next(iter(GOOD.values())))["evaluation_method"]

    print(f"\nEvaluation method: {method}\n")

    print(f"{'answer':28} {'score':>5}  {'matched/partial/missing':>24}  result")

    for name, answers in groups:

        for key, answer in answers.items():

            result = score(answer)

            counts = "{}/{}/{}".format(
                len(result["matched_key_points"]),
                len(result["partial_key_points"]),
                len(result["missing_key_points"]),
            )

            print(
                f"{key:28} {result['score']:5.1f}  {counts:>24}  "
                f"{result['result']}"
            )

    print()


def test_good_answers_score_at_least_8():

    for key, answer in GOOD.items():

        assert score(answer)["score"] >= 8, key


def test_wrong_answers_score_at_most_4():

    for key, answer in WRONG.items():

        assert score(answer)["score"] <= 4, key


def test_partial_answers_fall_between():

    for key, answer in PARTIAL.items():

        value = score(answer)["score"]

        assert 4 < value < 8, (key, value)


def test_keyword_stuffing_is_not_rewarded():

    stuffed = score(WRONG["wrong_3_keyword_stuffing"])["score"]

    explained = score(GOOD["good_3_short"])["score"]

    assert stuffed < explained - 3


def test_paraphrase_is_rewarded():

    assert score(GOOD["good_2_paraphrase"])["score"] >= 8


def test_scores_are_repeatable():

    answer = GOOD["good_1_close"]

    assert score(answer)["score"] == score(answer)["score"]


def test_empty_answer_is_an_error_not_a_zero_score():

    result = evaluate_answer(QUESTION, "   ", REFERENCE)

    assert result["evaluation_status"] == "error"


def test_missing_reference_is_an_error():

    result = evaluate_answer(QUESTION, "A variable stores a value.", "")

    assert result["evaluation_status"] == "error"


def test_key_points_derived_when_not_supplied():

    result = evaluate_answer(QUESTION, GOOD["good_1_close"], REFERENCE)

    assert result["evaluation_status"] == "completed"
    assert len(result["key_points"]) >= 1


def test_result_has_all_keys_used_by_the_examiner_page():

    result = score(GOOD["good_1_close"])

    for key in (
        "score", "result", "feedback", "evaluation_method",
        "matched_key_points", "partial_key_points",
        "missing_key_points", "incorrect_key_points", "key_points"
    ):

        assert key in result, key


if __name__ == "__main__":

    print_table()

    for name, function in list(globals().items()):

        if name.startswith("test_") and callable(function):

            function()

            print("PASS", name)
