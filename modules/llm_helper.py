"""
VivaVoice - LLM Helper

Features:
1. Ollama connection and model management
2. Text generation
3. JSON response parsing
4. PDF-grounded viva question generation
5. Question validation
6. AI viva feedback and follow-up questions
7. Meaning-based factual answer verification

Uses the locally installed Ollama model.
No additional model downloads required.
"""

import json
import logging
import math
import os
import re
import socket
import urllib.error
import urllib.request


logger = logging.getLogger(__name__)


# ==========================================================
# 1. CONFIGURATION
# ==========================================================

OLLAMA_URL = os.getenv(
    "OLLAMA_URL",
    "http://localhost:11434"
).rstrip("/")

PREFERRED_MODEL = os.getenv(
    "OLLAMA_MODEL",
    ""
).strip()

OLLAMA_TIMEOUT = 180
QUICK_TIMEOUT = 5

KEEP_ALIVE = "30m"

DEFAULT_TEMPERATURE = 0.2
DEFAULT_MAX_TOKENS = 1800


# ==========================================================
# 2. OLLAMA REQUEST
# ==========================================================

def ollama_request(endpoint, payload=None, timeout=OLLAMA_TIMEOUT):

    data = None

    if payload is not None:
        data = json.dumps(
            payload,
            ensure_ascii=False
        ).encode("utf-8")

    request = urllib.request.Request(
        f"{OLLAMA_URL}{endpoint}",
        data=data,
        headers={
            "Content-Type": "application/json"
        },
        method="POST" if data is not None else "GET"
    )

    try:

        with urllib.request.urlopen(
            request,
            timeout=timeout
        ) as response:

            return json.loads(
                response.read().decode("utf-8")
            )

    except urllib.error.HTTPError as error:

        message = error.read().decode(
            "utf-8",
            errors="replace"
        )

        raise RuntimeError(
            f"Ollama HTTP error {error.code}: {message}"
        ) from error

    except urllib.error.URLError as error:

        raise ConnectionError(
            f"Cannot connect to Ollama: {error.reason}"
        ) from error

    except socket.timeout as error:

        raise TimeoutError(
            "Ollama request timed out."
        ) from error

    except json.JSONDecodeError as error:

        raise ValueError(
            "Ollama returned invalid JSON."
        ) from error


# ==========================================================
# 3. JSON RESPONSE PARSER
# ==========================================================

def parse_json_response(response):

    if not response:
        return {}

    text = str(response).strip()

    text = re.sub(
        r"^```(?:json)?\s*",
        "",
        text,
        flags=re.IGNORECASE
    )

    text = re.sub(
        r"\s*```$",
        "",
        text
    )

    try:

        result = json.loads(text)

        if isinstance(result, dict):
            return result

    except json.JSONDecodeError:
        pass

    decoder = json.JSONDecoder()

    for index, character in enumerate(text):

        if character != "{":
            continue

        try:

            result, _ = decoder.raw_decode(
                text[index:]
            )

            if isinstance(result, dict):
                return result

        except json.JSONDecodeError:
            continue

    return {}


# ==========================================================
# 4. OLLAMA CONNECTION AND MODEL MANAGEMENT
# ==========================================================

def check_ollama_connection():

    try:

        ollama_request(
            "/api/version",
            timeout=QUICK_TIMEOUT
        )

        return True

    except Exception as error:

        logger.debug(
            "Ollama connection unavailable: %s",
            error
        )

        return False


def check_ollama():
    """Compatibility helper."""
    return check_ollama_connection()


def list_models():

    try:

        result = ollama_request(
            "/api/tags",
            timeout=QUICK_TIMEOUT
        )

        models = result.get("models", [])

        names = [
            item.get("name", "")
            for item in models
            if isinstance(item, dict)
        ]

        return [
            name
            for name in names
            if name and "embed" not in name.lower()
        ]

    except Exception as error:

        logger.warning(
            "Could not list Ollama models: %s",
            error
        )

        return []


def get_ollama_models():
    return list_models()


def get_default_model():

    models = list_models()

    if not models:
        return None

    if PREFERRED_MODEL:

        for name in models:

            if (
                name == PREFERRED_MODEL
                or name.startswith(PREFERRED_MODEL + ":")
            ):
                return name

    # Prefer Qwen 2.5 3B when installed.
    for name in models:

        if name.startswith("qwen2.5:3b"):
            return name

    return models[0]


# ==========================================================
# 5. TEXT GENERATION
# ==========================================================

def generate_text(
    prompt,
    model=None,
    temperature=DEFAULT_TEMPERATURE,
    max_tokens=DEFAULT_MAX_TOKENS
):

    if not prompt or not str(prompt).strip():
        return ""

    model = model or get_default_model()

    if not model:
        return ""

    try:

        temperature = float(temperature)

        if not math.isfinite(temperature):
            temperature = DEFAULT_TEMPERATURE

        temperature = max(
            0.0,
            min(2.0, temperature)
        )

        max_tokens = max(
            1,
            min(int(max_tokens), 8192)
        )

        result = ollama_request(
            "/api/generate",
            {
                "model": model,
                "prompt": str(prompt),
                "stream": False,
                "format": "json",
                "keep_alive": KEEP_ALIVE,
                "options": {
                    "temperature": temperature,
                    "num_predict": max_tokens
                }
            }
        )

        return str(
            result.get("response", "")
        )

    except Exception as error:

        logger.warning(
            "Ollama generation failed: %s",
            error
        )

        return ""


# ==========================================================
# 6. PDF CONTENT GROUNDING
# ==========================================================

_WORD_RE = re.compile(
    r"[a-z][a-z0-9_]*"
)

_STOP_WORDS = {
    "the", "a", "an", "is", "are",
    "of", "to", "in", "and", "or",
    "for", "it", "that", "this",
    "with", "as", "by", "on", "be",
    "can", "which", "was", "were",
    "its", "at", "from", "used",
    "use", "using", "what", "how",
    "when", "why", "does", "do"
}


def _content_words(text):

    return {
        word
        for word in _WORD_RE.findall(
            str(text).lower()
        )
        if len(word) > 2 and word not in _STOP_WORDS
    }


def _split_context(context):

    passages = []

    for block in re.split(
        r"\n\s*\n",
        str(context)
    ):

        match = re.match(
            r"\s*\[Page\s+(\d+)\]\s*",
            block
        )

        page = (
            int(match.group(1))
            if match else None
        )

        body = (
            block[match.end():]
            if match else block
        )

        sentences = re.split(
            r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])",
            body.strip()
        )

        for sentence in sentences:

            sentence = sentence.strip()

            if len(sentence.split()) >= 4:

                passages.append(
                    (page, sentence)
                )

    if not passages and str(context).strip():

        passages.append(
            (None, str(context).strip())
        )

    return passages


def _lexical_grounding(reference, passages):

    reference_words = _content_words(reference)

    if not reference_words:
        return 0.0, None

    all_words = set()
    best_score = 0.0
    best_source = None

    for page, passage in passages:

        words = _content_words(passage)

        all_words.update(words)

        score = (
            len(reference_words & words)
            / max(1, len(reference_words))
        )

        if score > best_score:

            best_score = score
            best_source = (page, passage)

    coverage = (
        len(reference_words & all_words)
        / max(1, len(reference_words))
    )

    return coverage, best_source


def _semantic_grounding(reference, passages):
    """Optional SBERT grounding. Falls back safely if unavailable."""

    if not passages:
        return 0.0, None

    try:

        from modules.semantic_model import embed_texts
        import numpy as np

        texts = [
            passage
            for _, passage in passages
        ]

        vectors = embed_texts(
            [reference] + texts
        )

        if vectors is None:
            return 0.0, None

        matrix = np.asarray(
            vectors,
            dtype=float
        )

        if (
            matrix.ndim != 2
            or matrix.shape[0] != len(texts) + 1
        ):
            return 0.0, None

        reference_vector = matrix[0]
        other_vectors = matrix[1:]

        denominator = np.maximum(
            np.linalg.norm(reference_vector)
            * np.linalg.norm(other_vectors, axis=1),
            1e-12
        )

        similarities = (
            other_vectors @ reference_vector
        ) / denominator

        index = int(np.argmax(similarities))

        page, passage = passages[index]

        score = float(
            max(
                -1.0,
                min(1.0, similarities[index])
            )
        )

        return score, (page, passage)

    except Exception as error:

        logger.debug(
            "Semantic grounding unavailable: %s",
            error
        )

        return 0.0, None


# ==========================================================
# 7. KEY POINT EXTRACTION
# ==========================================================

def _fallback_key_points(reference):

    try:

        from modules.question_generator import extract_key_points

        points = extract_key_points(reference)

        if isinstance(points, list) and points:

            return [
                str(point).strip()
                for point in points
                if str(point).strip()
            ][:5]

    except Exception as error:

        logger.debug(
            "Key-point extraction unavailable: %s",
            error
        )

    sentences = re.split(
        r"(?<=[.!?])\s+|[;:]\s*",
        str(reference)
    )

    return [
        sentence.strip(" .;:")
        for sentence in sentences
        if len(sentence.split()) >= 2
    ][:5]


# ==========================================================
# 8. QUESTION VALIDATION
# ==========================================================

def validate_question(
    item,
    topic,
    difficulty,
    context_sentences,
    model
):

    if not isinstance(item, dict):
        return None

    question = str(
        item.get("question", "")
    ).strip()

    reference = str(
        item.get("reference")
        or item.get("answer")
        or ""
    ).strip()

    if (
        not question
        or not reference
        or len(reference) < 12
    ):
        return None

    if not question.endswith("?"):
        question += "?"

    if len(question.split()) < 4:
        return None

    lexical_score, lexical_source = _lexical_grounding(
        reference,
        context_sentences
    )

    semantic_score, semantic_source = _semantic_grounding(
        reference,
        context_sentences
    )

    if (
        lexical_score < 0.42
        and semantic_score < 0.60
    ):
        return None

    source = lexical_source

    if (
        semantic_source
        and (
            source is None
            or semantic_score >= 0.60
        )
    ):
        source = semantic_source

    key_points = item.get(
        "key_points",
        []
    )

    if not isinstance(key_points, list):
        key_points = []

    key_points = [
        str(point).strip()
        for point in key_points
        if str(point).strip()
    ][:5]

    if len(key_points) < 2:

        key_points = _fallback_key_points(
            reference
        )

    if not key_points:
        return None

    page, passage = (
        source
        if source
        else (None, "")
    )

    return {
        "question": question,
        "reference": reference,
        "key_points": key_points,
        "topic": str(topic),
        "difficulty": str(difficulty),
        "source": f"Ollama ({model})",
        "source_page": page,
        "source_passage": passage,
        "reference_lexical_grounding": round(
            lexical_score,
            3
        ),
        "reference_semantic_grounding": round(
            max(0.0, semantic_score),
            3
        ),
        "review_status": "unreviewed"
    }


# ==========================================================
# 9. AI VIVA QUESTION GENERATOR
# ==========================================================

_DIFFICULTY_GUIDE = {
    "Easy": (
        "definitions, basic concepts and "
        "the purpose of one item"
    ),
    "Medium": (
        "how or why something works, "
        "simple differences and use cases"
    ),
    "Hard": (
        "reasoning, predicting behaviour, "
        "comparing approaches and edge cases"
    )
}


def llm_generate_questions(
    context,
    subject,
    topic,
    difficulty,
    number_of_questions,
    model=None
):

    if (
        not context
        or not str(context).strip()
        or not topic
    ):
        return []

    model = model or get_default_model()

    if not model:
        return []

    try:

        count = max(
            1,
            min(int(number_of_questions), 10)
        )

    except (TypeError, ValueError):

        return []

    if difficulty not in _DIFFICULTY_GUIDE:
        difficulty = "Medium"

    context = str(context).strip()[:4500]

    prompt = f"""
You are a university laboratory viva examiner.

Generate {count} different viva questions
using ONLY the supplied PDF content.

Subject: {subject or "Laboratory"}
Topic: {topic}
Difficulty: {difficulty}

Difficulty guidance:
{_DIFFICULTY_GUIDE[difficulty]}

PDF CONTENT:
-----
{context}
-----

RULES:
1. Use only facts supported by the PDF.
2. Give a concise reference answer.
3. Give 3-5 important grading key points.
4. Ask distinct questions about the selected topic.
5. Avoid duplicate questions.
6. Do not invent technical facts.
7. Return valid JSON only.

FORMAT:
{{
    "questions": [
        {{
            "question": "Question?",
            "reference": "Reference answer.",
            "key_points": [
                "First important point",
                "Second important point",
                "Third important point"
            ]
        }}
    ]
}}
"""

    raw = generate_text(
        prompt,
        model=model,
        temperature=0.2,
        max_tokens=2500
    )

    data = parse_json_response(raw)

    items = data.get(
        "questions",
        []
    )

    if not isinstance(items, list):
        return []

    passages = _split_context(context)

    output = []
    seen = set()

    for item in items:

        cleaned = validate_question(
            item,
            topic,
            difficulty,
            passages,
            model
        )

        if not cleaned:
            continue

        normalized = re.sub(
            r"\W+",
            "",
            cleaned["question"].lower()
        )

        if normalized in seen:
            continue

        seen.add(normalized)
        output.append(cleaned)

        if len(output) >= count:
            break

    return output


# ==========================================================
# 10. NORMALIZE MISSING POINTS
# ==========================================================

def normalize_missing_points(points):

    if points is None:
        return "No missing points provided."

    if isinstance(points, (list, tuple, set)):

        values = [
            str(point).strip()
            for point in points
            if str(point).strip()
        ]

        if not values:
            return "No missing points provided."

        return "\n".join(
            f"- {point}"
            for point in values
        )

    return str(points)


# ==========================================================
# 11. AI ANSWER FACT VERIFICATION
# ==========================================================

def verify_answer_facts(
    question,
    reference_answer,
    student_answer,
    model=None
):
    """
    Compare the meaning and factual correctness of an answer.

    Accepts correct paraphrases.
    Identifies missing and incorrect claims.

    Returns:
        status
        verdict
        correct_points
        missing_points
        incorrect_claims
        explanation
    """

    result = {
        "status": "unavailable",
        "verdict": "uncertain",
        "correct_points": [],
        "missing_points": [],
        "incorrect_claims": [],
        "explanation": (
            "AI factual verification is unavailable."
        )
    }

    question = str(question or "").strip()
    reference_answer = str(reference_answer or "").strip()
    student_answer = str(student_answer or "").strip()

    if not question or not reference_answer:

        result["explanation"] = (
            "Question or reference answer is missing."
        )

        return result

    if not student_answer:

        result["verdict"] = "incorrect"

        result["explanation"] = (
            "The student did not provide an answer."
        )

        return result

    model = model or get_default_model()

    if not model:

        result["explanation"] = (
            "No Ollama model is available."
        )

        return result

    prompt = f"""
You are a strict but fair university laboratory viva examiner.

Evaluate the factual meaning of the student's answer.

QUESTION:
{question[:1000]}

REFERENCE ANSWER:
{reference_answer[:2500]}

STUDENT ANSWER:
{student_answer[:2500]}

IMPORTANT RULES:

1. Evaluate meaning, not exact wording.
2. Accept scientifically correct paraphrases.
3. Accept different sentence structures if the meaning is correct.
4. Do not require the student to copy the reference answer.
5. Identify correct concepts explained by the student.
6. Identify important reference points that are missing.
7. Identify statements that are factually wrong or contradictory.
8. Do not reward unrelated content or keyword stuffing.
9. Do not invent facts outside the reference answer.
10. If partly correct, use partially_correct.
11. If clearly wrong, use incorrect.
12. If the main ideas are covered, use correct.
13. If information is insufficient, use uncertain.

VERDICT OPTIONS:
- correct
- partially_correct
- incorrect
- uncertain

Return JSON only:

{{
    "verdict": "correct",
    "correct_points": [
        "Correct idea explained by the student"
    ],
    "missing_points": [
        "Important point not explained"
    ],
    "incorrect_claims": [
        "Factually incorrect statement"
    ],
    "explanation": "Short explanation of the evaluation."
}}
"""

    try:

        raw = generate_text(
            prompt,
            model=model,
            temperature=0.1,
            max_tokens=900
        )

        data = parse_json_response(raw)

        if not isinstance(data, dict):
            return result

        verdict = str(
            data.get("verdict", "uncertain")
        ).strip().lower()

        allowed_verdicts = {
            "correct",
            "partially_correct",
            "incorrect",
            "uncertain"
        }

        if verdict not in allowed_verdicts:
            return result

        def clean_list(value):

            if not isinstance(value, list):
                return []

            return [
                str(item).strip()
                for item in value
                if str(item).strip()
            ][:10]

        correct_points = clean_list(
            data.get("correct_points", [])
        )

        missing_points = clean_list(
            data.get("missing_points", [])
        )

        incorrect_claims = clean_list(
            data.get("incorrect_claims", [])
        )

        # Conservative safeguards.
        if verdict == "correct" and incorrect_claims:
            verdict = "partially_correct"

        if verdict == "correct" and missing_points:
            verdict = "partially_correct"

        if (
            verdict == "incorrect"
            and correct_points
            and not incorrect_claims
        ):
            verdict = "partially_correct"

        return {
            "status": "success",
            "verdict": verdict,
            "correct_points": correct_points,
            "missing_points": missing_points,
            "incorrect_claims": incorrect_claims,
            "explanation": str(
                data.get("explanation", "")
            ).strip() or (
                "Answer evaluated using meaning-based comparison."
            )
        }

    except Exception as error:

        logger.exception(
            "AI answer verification failed: %s",
            error
        )

        result["explanation"] = (
            "Factual verification failed."
        )

        return result


# ==========================================================
# 12. AI VIVA COACH
# ==========================================================

def llm_coach(
    question,
    student_answer,
    reference_answer,
    score,
    missing_points,
    model=None
):

    empty = {
        "feedback": "",
        "follow_up": "",
        "follow_up_answer": ""
    }

    if not question or not reference_answer:

        return {
            **empty,
            "feedback": (
                "Question or reference answer is missing."
            )
        }

    if not str(student_answer).strip():

        return {
            **empty,
            "feedback": (
                "Please provide an answer before "
                "requesting AI feedback."
            )
        }

    model = model or get_default_model()

    if not model:

        return {
            **empty,
            "feedback": (
                "Ollama is unavailable. "
                "Please check your local model."
            )
        }

    try:

        score = max(
            0.0,
            min(10.0, float(score))
        )

    except (TypeError, ValueError):

        score = 0.0

    prompt = f"""
You are a supportive university laboratory viva examiner.

QUESTION:
{question}

STUDENT ANSWER:
{str(student_answer)[:2000]}

REFERENCE ANSWER:
{str(reference_answer)[:2000]}

AUTOMATIC SCORE:
{score}/10

MISSING OR PARTLY COVERED POINTS:
{normalize_missing_points(missing_points)}

TASK:
1. Give 2-3 clear feedback sentences.
2. Mention one strength in the student's answer.
3. Mention the most important improvement.
4. Do not call an incorrect answer correct.
5. Ask ONE relevant follow-up question.
6. Give a concise answer to the follow-up.
7. Base the follow-up answer only on the reference answer.
8. Do not repeat the original question.

Return JSON only:

{{
    "feedback": "...",
    "follow_up": "...",
    "follow_up_answer": "..."
}}
"""

    raw = generate_text(
        prompt,
        model=model,
        temperature=0.3,
        max_tokens=700
    )

    data = parse_json_response(raw)

    feedback = str(
        data.get("feedback", "")
    ).strip()

    follow_up = str(
        data.get("follow_up", "")
    ).strip()

    follow_up_answer = str(
        data.get("follow_up_answer", "")
    ).strip()

    if not feedback:

        feedback = (
            "AI comments are temporarily unavailable. "
            "Review the missing points and try again."
        )

    if not follow_up or not follow_up_answer:

        follow_up = ""
        follow_up_answer = ""

    return {
        "feedback": feedback,
        "follow_up": follow_up,
        "follow_up_answer": follow_up_answer
    }


# ==========================================================
# 13. OLLAMA STATUS
# ==========================================================

def get_ollama_status():

    if not check_ollama_connection():

        return {
            "connected": False,
            "models": [],
            "message": "Ollama is not running."
        }

    models = list_models()

    if not models:

        return {
            "connected": True,
            "models": [],
            "message": (
                "Ollama is running, but no chat "
                "models are installed."
            )
        }

    return {
        "connected": True,
        "models": models,
        "message": "Ollama is ready."
    }