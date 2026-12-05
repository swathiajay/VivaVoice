"""
VivaVoice - AI Semantic Answer Evaluator

Features:
- Key-point coverage
- SBERT semantic similarity
- TF-IDF fallback
- Basic contradiction detection
- Automatic scoring out of 10
- Detailed feedback
- Fast evaluation without mandatory Ollama calls
"""

import logging
import re

import numpy as np

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from modules.semantic_model import (
    embed_texts,
    is_sbert_available
)

from modules.text_utils import (
    STOP_WORDS,
    analyze,
    content_terms,
    tokenize
)

from modules.manual_structure import stem as _stem


logger = logging.getLogger(__name__)


# ============================================================
# 1. CONFIGURATION
# ============================================================

MAX_KEY_POINTS = 6

KEY_POINT_WEIGHT = 0.85
SEMANTIC_WEIGHT = 0.15

MATCH_THRESHOLD = 0.65
PARTIAL_THRESHOLD = 0.25

MAX_SCORE_TOO_SHORT = 2.0
MAX_SCORE_UNRELATED = 1.5
MAX_SCORE_KEYWORD_LIST = 3.0


# ============================================================
# 2. RESULT HELPERS
# ============================================================

def get_result_label(score):

    if score >= 8:
        return "Excellent"

    if score >= 6:
        return "Good"

    if score >= 4:
        return "Partially Correct"

    if score >= 2:
        return "Poor"

    return "Incorrect"


def _blank_result():

    return {
        "score": 0.0,
        "result": "Incorrect",
        "feedback": "",
        "evaluation_method": "Not evaluated",
        "evaluation_status": "error",
        "matched_keywords": [],
        "missing_keywords": [],
        "matched_key_points": [],
        "partial_key_points": [],
        "missing_key_points": [],
        "incorrect_key_points": [],
        "contradictions": [],
        "factual_verification": {},
        "factual_verdict": "uncertain",
        "incorrect_claims": [],
        "correct_points": [],
        "ai_missing_points": [],
        "key_points": [],
        "point_details": [],
        "similarity": 0.0,
        "semantic_similarity": 0.0,
        "key_point_coverage": 0.0
    }


def error_result(message):

    result = _blank_result()

    result["feedback"] = message
    result["result"] = "Evaluation Error"

    return result


empty_result = error_result


# ============================================================
# 3. TEXT CLEANING
# ============================================================

def _clean_answer(answer):

    return re.sub(
        r"\s+",
        " ",
        str(answer or "")
    ).strip()


def _clean_reference(reference):

    return re.sub(
        r"\s+",
        " ",
        str(reference or "")
    ).strip()


def clean_points(points):

    cleaned = []
    seen = set()

    for point in points or []:

        point = re.sub(
            r"\[Page\s+\d+\]\s*",
            "",
            str(point)
        ).strip()

        key = re.sub(
            r"\W+",
            "",
            point.lower()
        )

        if len(point.split()) >= 2 and key not in seen:

            if key not in seen:
                seen.add(key)
                cleaned.append(point)

    return cleaned[:MAX_KEY_POINTS]


# ============================================================
# 4. AUTOMATIC KEY-POINT EXTRACTION
# ============================================================

def extract_key_points(reference, limit=MAX_KEY_POINTS):
    """
    Local fallback key-point extraction.
    Does not require Ollama or another model.
    """

    reference = _clean_reference(reference)

    if not reference:
        return []

    sentences = re.split(
        r"(?<=[.!?])\s+",
        reference
    )

    results = []
    seen = set()

    for sentence in sentences:

        sentence = sentence.strip()

        if len(sentence.split()) < 3:
            continue

        key = re.sub(
            r"\W+",
            "",
            sentence.lower()
        )

        if key and key not in seen:

            seen.add(key)
            results.append(sentence)

        if len(results) >= limit:
            break

    if not results:
        results = [reference]

    return results[:limit]


# ============================================================
# 5. ANSWER SEGMENTATION
# ============================================================

def _answer_units(answer):

    units = [answer]

    sentences = re.split(
        r"(?<=[.!?;])\s+|\n+",
        answer
    )

    for sentence in sentences:

        sentence = sentence.strip()

        if len(sentence.split()) >= 3:
            units.append(sentence)

        clauses = re.split(
            r",\s+|\s+and\s+|\s+but\s+|\s+because\s+|\s+(?:where|when|while|which)\s+",
            sentence
        )

        for clause in clauses:

            clause = clause.strip()

            if len(clause.split()) >= 3:
                units.append(clause)

    unique = []
    seen = set()

    for unit in units:

        key = unit.lower()

        if key not in seen:
            seen.add(key)
            unique.append(unit)

    return unique[:40]


# ============================================================
# 6. KEYWORD LIST DETECTION
# ============================================================

def _looks_like_keyword_list(answer):

    words = tokenize(answer)

    if len(words) < 5:
        return False

    function_words = sum(
        1 for word in words
        if word in STOP_WORDS
    )

    ratio = function_words / max(1, len(words))

    return ratio < 0.12


# ============================================================
# 7. SIMILARITY CALCULATION
# ============================================================

def _normalise(vectors):

    vectors = np.asarray(
        vectors,
        dtype=float
    )

    norms = np.linalg.norm(
        vectors,
        axis=1,
        keepdims=True
    )

    return vectors / np.maximum(norms, 1e-9)


def _tfidf_similarity(points, units, answer, reference):

    corpus = (
        list(points)
        + list(units)
        + [answer, reference]
    )

    try:

        vectorizer = TfidfVectorizer(
            analyzer=analyze,
            sublinear_tf=True
        )

        matrix = vectorizer.fit_transform(corpus)

    except ValueError:

        return (
            np.zeros((len(points), len(units))),
            0.0
        )

    p = len(points)
    u = len(units)

    similarity = cosine_similarity(
        matrix[:p],
        matrix[p:p + u]
    )

    whole = cosine_similarity(
        matrix[p + u],
        matrix[p + u + 1]
    )[0][0]

    return similarity, float(whole)


def _sbert_similarity(points, units, answer, reference):

    texts = (
        list(points)
        + list(units)
        + [answer, reference]
    )

    vectors = embed_texts(texts)

    if vectors is None:
        return None

    vectors = _normalise(vectors)

    p = len(points)
    u = len(units)

    similarity = (
        vectors[:p]
        @ vectors[p:p + u].T
    )

    whole = float(
        vectors[-2] @ vectors[-1]
    )

    return similarity, max(0.0, whole)


def _calculate_similarity(points, units, answer, reference):

    try:

        if is_sbert_available():

            result = _sbert_similarity(
                points,
                units,
                answer,
                reference
            )

            if result is not None:

                return (
                    result[0],
                    result[1],
                    True
                )

    except Exception:

        logger.exception(
            "SBERT failed. Using TF-IDF fallback."
        )

    similarity, whole = _tfidf_similarity(
        points,
        units,
        answer,
        reference
    )

    return similarity, whole, False


def _ramp(value, low, high):

    if high <= low:
        return 0.0

    return max(
        0.0,
        min(
            1.0,
            (value - low) / (high - low)
        )
    )


# ============================================================
# 8. BASIC CONTRADICTION DETECTION
# ============================================================

ANTONYMS = [
    ("ordered", "unordered"),
    ("mutable", "immutable"),
    ("true", "false"),
    ("dynamic", "static"),
    ("compiled", "interpreted"),
    ("maximum", "minimum"),
    ("largest", "smallest"),
    ("positive", "negative"),
    ("odd", "even"),
    ("ascending", "descending"),
    ("increase", "decrease"),
    ("public", "private"),
    ("local", "global"),
    ("synchronous", "asynchronous"),
    ("fifo", "lifo"),
    ("supervised", "unsupervised"),
    ("stateless", "stateful"),
]

# Distinct programming/CS concepts used to flag misdefinitions
# (e.g., defining a variable as a loop).
CONCEPT_GROUPS = {
    "variable", "loop", "function", "class", "object", "list", "tuple",
    "dictionary", "set", "recursion", "exception", "compiler", "interpreter",
    "stack", "queue", "array", "inheritance", "polymorphism", "encapsulation",
    "abstraction", "module", "decorator", "generator",
}

_NEGATION_WORDS = {
    "not", "never", "no", "cannot", "cant", "isnt", "arent",
    "doesnt", "dont", "wont", "wasnt", "werent", "neither", "nor",
}


def _raw_tokens(text):

    return re.findall(
        r"[a-z0-9_]+",
        str(text).lower()
    )


def _has_negation(text):

    tokens = {
        word.replace("'", "")
        for word in re.findall(r"[a-z0-9']+", str(text).lower())
    }
    return bool(tokens & _NEGATION_WORDS)


def _find_conflict(reference, answer):

    reference_tokens = {
        _stem(word)
        for word in _raw_tokens(reference)
    }

    answer_tokens = {
        _stem(word)
        for word in _raw_tokens(answer)
    }

    for first, second in ANTONYMS:

        first = _stem(first)
        second = _stem(second)

        if (
            first in reference_tokens
            and second in answer_tokens
            and first not in answer_tokens
        ):

            return (
                f"'{second}' contradicts "
                f"the expected concept '{first}'"
            )

        if (
            second in reference_tokens
            and first in answer_tokens
            and second not in answer_tokens
        ):

            return (
                f"'{first}' contradicts "
                f"the expected concept '{second}'"
            )

    # Check direct negation polarity mismatch on matching concepts.
    ref_neg = _has_negation(reference)
    ans_neg = _has_negation(answer)
    if ref_neg != ans_neg:
        shared_terms = content_terms(reference) & content_terms(answer)
        if len(shared_terms) >= 2:
            return "negation contradicts the expected statement"

    return None


def _find_concept_confusion(question, reference, answer):
    """Detect when a student defines the target concept as a different concept."""

    q_tokens = {_stem(w) for w in _raw_tokens(question)}
    r_tokens = {_stem(w) for w in _raw_tokens(reference)}
    a_tokens = {_stem(w) for w in _raw_tokens(answer)}

    concept_stems = {_stem(c): c for c in CONCEPT_GROUPS}

    target_concepts = [
        name for stem_val, name in concept_stems.items()
        if stem_val in q_tokens and stem_val not in _NEGATION_WORDS
    ]

    if not target_concepts:
        return None

    # Look for definitional phrases in the student's answer: "X is a/an Y"
    def_matches = re.findall(
        r"\b(?:is|are|means|refers\s+to)\s+(?:a|an|the)?\s*([a-z][a-z0-9_]*)",
        str(answer).lower()
    )
    defined_stems = {_stem(w) for w in def_matches}

    for stem_val, name in concept_stems.items():
        if (
            stem_val in defined_stems
            and stem_val not in q_tokens
            and stem_val not in r_tokens
        ):
            return (
                f"'{name}' does not correctly define "
                f"'{target_concepts[0]}'"
            )

    # Fallback: answer introduces a foreign concept while missing expected terms.
    expected_terms = content_terms(reference) - content_terms(question)
    if expected_terms and not (expected_terms & content_terms(answer)):
        for stem_val, name in concept_stems.items():
            if (
                stem_val in a_tokens
                and stem_val not in q_tokens
                and stem_val not in r_tokens
            ):
                return (
                    f"answer describes '{name}' instead of "
                    f"'{target_concepts[0]}'"
                )

    return None


# ============================================================
# 9. KEY-POINT EVALUATION
# ============================================================

def _evaluate_key_points(
    points,
    units,
    similarity,
    answer,
    sbert,
    keyword_list,
    question=""
):

    details = []

    answer_terms = content_terms(answer)
    question_terms = content_terms(question)

    for index, point in enumerate(points):

        row = similarity[index]

        best_index = int(np.argmax(row))

        best_similarity = float(
            row[best_index]
        )

        best_unit = units[best_index]

        point_terms = content_terms(point)
        predicate_terms = (point_terms - question_terms) or point_terms

        lexical = (
            len(point_terms & answer_terms)
            / max(1, len(point_terms))
        )
        pred_lexical = (
            len(predicate_terms & answer_terms)
            / max(1, len(predicate_terms))
        )

        if keyword_list:
            lexical = min(lexical, 0.3)
            pred_lexical = min(pred_lexical, 0.3)
            effective_lexical = pred_lexical
        elif pred_lexical >= 0.5:
            effective_lexical = max(lexical, pred_lexical)
        else:
            effective_lexical = pred_lexical

        if sbert:

            # Allow a gentler floor only when predicate concepts match via synonyms.
            if pred_lexical >= 0.95 and not keyword_list:
                low_floor, high_ceil = 0.38, 0.76
            elif pred_lexical >= 0.75 and not keyword_list:
                low_floor, high_ceil = 0.44, 0.78
            else:
                low_floor, high_ceil = 0.56, 0.80

            semantic_credit = _ramp(
                best_similarity,
                low_floor,
                high_ceil
            )

            if pred_lexical == 0 and best_similarity < 0.78:
                # Prevent topic-level SBERT bleed when none of the point's
                # specific concepts appear in the answer.
                credit = min(0.20, 0.25 * semantic_credit)
            else:
                credit = (
                    0.50 * semantic_credit
                    + 0.50 * effective_lexical
                )

        else:

            semantic_credit = _ramp(
                best_similarity,
                0.10,
                0.45
            )

            if pred_lexical == 0 and best_similarity < 0.40:
                credit = min(0.20, 0.25 * semantic_credit)
            else:
                credit = (
                    0.50 * semantic_credit
                    + 0.50 * effective_lexical
                )

        credit = min(
            1.0,
            max(0.0, credit)
        )

        conflict = _find_conflict(
            point,
            best_unit
        )

        if conflict and (best_similarity > 0.20 or pred_lexical > 0):

            status = "incorrect"
            credit = 0.0

        elif credit >= MATCH_THRESHOLD:

            status = "matched"

        elif credit >= PARTIAL_THRESHOLD:

            status = "partial"

        else:

            status = "missing"

        details.append({

            "point": point,
            "status": status,
            "credit": round(credit, 3),
            "similarity": round(best_similarity, 3),
            "evidence": best_unit,
            "conflict": conflict

        })

    return details


# ============================================================
# 10. KEYWORD REPORT
# ============================================================

def _keywords(reference, answer):

    reference_words = tokenize(reference)

    answer_terms = content_terms(answer)

    matched = []
    missing = []

    for word in reference_words:

        if word not in STOP_WORDS and len(word) > 2:

            if content_terms(word) & answer_terms:

                if word not in matched:
                    matched.append(word)

            else:

                if word not in missing:
                    missing.append(word)

    return matched[:12], missing[:10]


# ============================================================
# 11. FEEDBACK GENERATION
# ============================================================

def _build_feedback(
    label,
    matched,
    partial,
    missing,
    incorrect,
    total
):

    messages = {

        "Excellent":
            "Excellent answer! You explained the main concepts correctly.",

        "Good":
            "Good answer! You understood most of the concepts.",

        "Partially Correct":
            "Your answer is partially correct. Some important concepts are missing.",

        "Poor":
            "Your answer needs improvement. Revise the important concepts.",

        "Incorrect":
            "Your answer is incorrect. Please revise the topic."

    }

    feedback = messages[label]

    feedback += (
        f" You covered {len(matched)} "
        f"of {total} key points."
    )

    if partial:

        feedback += (
            f" {len(partial)} points were "
            "partially explained."
        )

    if incorrect:

        feedback += (
            " Incorrect statement detected: "
            + incorrect[0]
            + "."
        )

    suggestions = (missing + partial)[:2]

    if suggestions:

        feedback += (
            " Revise these concepts: "
            + "; ".join(suggestions)
            + "."
        )

    return feedback


# ============================================================
# 12. MAIN ANSWER EVALUATOR
# ============================================================

def evaluate_answer(
    question,
    student_answer,
    reference_answer,
    key_points=None,
    use_ai_verification=False
):

    question = str(question or "").strip()

    answer = _clean_answer(student_answer)

    reference = _clean_reference(reference_answer)

    if not answer:

        return error_result(
            "Please enter your answer before submitting."
        )

    if not question:

        return error_result(
            "Question is unavailable. Generate it again."
        )

    if not reference:

        return error_result(
            "Reference answer is unavailable."
        )

    try:

        # STEP 1: KEY POINTS

        points = clean_points(key_points)

        if not points:

            points = clean_points(
                extract_key_points(
                    reference,
                    limit=MAX_KEY_POINTS
                )
            )

        if not points:
            points = [reference]

        # STEP 2: ANSWER SEGMENTATION

        units = _answer_units(answer)

        keyword_list = _looks_like_keyword_list(answer)

        # STEP 3: SIMILARITY

        similarity, whole_similarity, sbert = (
            _calculate_similarity(
                points,
                units,
                answer,
                reference
            )
        )

        # STEP 4: KEY-POINT EVALUATION

        details = _evaluate_key_points(
            points,
            units,
            similarity,
            answer,
            sbert,
            keyword_list,
            question=question
        )

        matched = [
            d["point"]
            for d in details
            if d["status"] == "matched"
        ]

        partial = [
            d["point"]
            for d in details
            if d["status"] == "partial"
        ]

        missing = [
            d["point"]
            for d in details
            if d["status"] == "missing"
        ]

        conflicts = [
            d for d in details
            if d["status"] == "incorrect"
        ]

        # STEP 5: COVERAGE

        credits = [
            d["credit"]
            for d in details
        ]

        coverage = (
            sum(credits)
            / max(1, len(credits))
        )

        # Only lift near-complete coverage when all key points are matched.
        if not missing and not partial and not conflicts and coverage >= 0.70:
            effective = min(1.0, coverage / 0.85)
        elif coverage >= 0.25 and not conflicts:
            effective = min(0.75, coverage * 1.18)
        else:
            effective = coverage

        # STEP 6: SEMANTIC SCORE

        if sbert:
            low, high = 0.50, 0.78
        else:
            low, high = 0.08, 0.42

        semantic = _ramp(
            whole_similarity,
            low,
            high
        )

        # STEP 7: FINAL SCORE

        effective_semantic = (
            min(semantic, coverage + 0.30)
            if missing or coverage < 0.65
            else semantic
        )

        score = 10 * (
            KEY_POINT_WEIGHT * effective
            + SEMANTIC_WEIGHT * effective_semantic
        )

        if missing and len(points) >= 2:
            score = min(score, 7.8)

        # STEP 8: SPECIAL CONDITIONS

        too_short = (
            len(content_terms(answer)) < 3
        )

        unrelated = (
            coverage < 0.15
            and semantic < 0.20
        )

        if too_short:
            score = min(score, MAX_SCORE_TOO_SHORT)

        if unrelated:
            score = min(score, MAX_SCORE_UNRELATED)

        if keyword_list:
            score = min(score, MAX_SCORE_KEYWORD_LIST)

        # STEP 9: CONTRADICTIONS

        incorrect_lines = []

        for d in conflicts:

            incorrect_lines.append(
                f'{d["conflict"]}: '
                f'"{d["evidence"][:100]}" '
                f'(expected: "{d["point"][:100]}")'
            )

        concept_error = _find_concept_confusion(
            question,
            reference,
            answer
        )

        if concept_error:
            incorrect_lines.append(concept_error)

        if conflicts:

            if len(conflicts) >= len(points) / 2:
                score = min(score, 3.0)
            else:
                score = min(score, 5.0)

        if concept_error:
            score = min(score, 3.5)

        # STEP 10: OPTIONAL AI VERIFICATION

        verification = {
            "status": "unavailable",
            "verdict": "uncertain",
            "correct_points": [],
            "missing_points": [],
            "incorrect_claims": [],
            "explanation": "AI verification was not requested."
        }

        if use_ai_verification and not too_short and not unrelated:

            try:

                from modules.llm_helper import verify_answer_facts

                verification = verify_answer_facts(
                    question=question,
                    reference_answer=reference,
                    student_answer=answer
                )

                if not isinstance(verification, dict):
                    verification = {
                        "status": "unavailable",
                        "verdict": "uncertain"
                    }

            except Exception:

                logger.exception(
                    "AI factual verification failed."
                )

        ai_status = str(
            verification.get("status", "")
        ).lower()

        ai_verdict = str(
            verification.get("verdict", "uncertain")
        ).lower()

        ai_claims = verification.get(
            "incorrect_claims", []
        )

        ai_correct = verification.get(
            "correct_points", []
        )

        ai_missing = verification.get(
            "missing_points", []
        )

        if not isinstance(ai_claims, list):
            ai_claims = []

        if not isinstance(ai_correct, list):
            ai_correct = []

        if not isinstance(ai_missing, list):
            ai_missing = []

        # STEP 11: AI SCORE ADJUSTMENT

        if (
            ai_status == "success"
            and ai_verdict == "incorrect"
            and ai_claims
        ):

            score = min(score, 4.0)

        elif (
            ai_status == "success"
            and ai_verdict == "partially_correct"
            and ai_claims
        ):

            score = min(score, 6.0)

        # STEP 12: FINAL RESULT

        score = round(
            max(0.0, min(10.0, score)),
            1
        )

        label = get_result_label(score)

        feedback = _build_feedback(
            label,
            matched,
            partial,
            missing,
            incorrect_lines,
            len(points)
        )

        if ai_missing:

            feedback += (
                " AI verification suggests reviewing: "
                + "; ".join(
                    map(str, ai_missing[:2])
                )
                + "."
            )

        # STEP 13: KEYWORDS

        matched_keywords, missing_keywords = _keywords(
            reference,
            answer
        )

        # STEP 14: METHOD

        method = (
            "SBERT semantic matching"
            if sbert
            else "TF-IDF fallback matching"
        )

        method += (
            " + Key-point analysis"
            " + Contradiction detection"
        )

        if ai_status == "success":
            method += " + AI factual verification"

        # STEP 15: RETURN

        return {

            "score": score,

            "result": label,

            "feedback": feedback,

            "evaluation_method": method,

            "evaluation_status": "completed",

            "matched_keywords": matched_keywords,

            "missing_keywords": missing_keywords,

            "matched_key_points": matched,

            "partial_key_points": partial,

            "missing_key_points": missing,

            "incorrect_key_points": incorrect_lines,

            "contradictions": incorrect_lines,

            "factual_verification": verification,

            "factual_verdict": ai_verdict,

            "incorrect_claims": incorrect_lines,

            "correct_points": ai_correct,

            "ai_missing_points": ai_missing,

            "key_points": points,

            "point_details": details,

            "similarity": round(
                float(whole_similarity),
                3
            ),

            "semantic_similarity": round(
                float(semantic),
                3
            ),

            "key_point_coverage": round(
                float(coverage),
                3
            )

        }

    except Exception as error:

        logger.exception(
            "Answer evaluation failed."
        )

        return error_result(
            f"Evaluation failed: {error}"
        )