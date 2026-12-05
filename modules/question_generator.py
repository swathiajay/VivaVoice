"""
VivaVoice - Question Generator

Generates viva questions from uploaded laboratory manual text.
Supports topic filtering, difficulty levels, reference answers,
key points, and PDF page references.
"""

import re
from collections import Counter

from modules.text_utils import (
    STOP_WORDS as _SHARED_STOP_WORDS,
    canon,
    content_terms
)

try:
    from modules.manual_structure import parse_manual, select_topic_blocks
except ImportError:
    parse_manual = None
    select_topic_blocks = None


# ==========================================================
# 1. CONFIGURATION
# ==========================================================

DIFFICULTY_LEVELS = ["Easy", "Medium", "Hard"]

DEFAULT_QUESTION_COUNT = 5
MAX_QUESTION_COUNT = 20

MIN_SENTENCE_WORDS = 5
MAX_SENTENCE_WORDS = 45
MAX_REFERENCE_WORDS = 60

STOP_WORDS = set(_SHARED_STOP_WORDS) | {"python"}


def get_difficulty_levels():
    return list(DIFFICULTY_LEVELS)


# ==========================================================
# 2. TOPIC SYNONYMS
# ==========================================================

TOPIC_SYNONYMS = {
    "variable": {"variable", "variables", "identifier", "identifiers"},
    "datatype": {"datatype", "datatypes", "type", "types"},
    "boolean": {"boolean", "bool", "true", "false"},
    "integer": {"integer", "int", "whole"},
    "float": {"float", "floating", "decimal"},
    "string": {"string", "strings", "text", "str"},
    "list": {"list", "lists"},
    "tuple": {"tuple", "tuples"},
    "dictionary": {"dictionary", "dictionaries", "dict"},
    "set": {"set", "sets"},
    "loop": {"loop", "loops", "iteration", "iterative", "while"},
    "function": {"function", "functions", "method", "methods", "def"},
    "array": {"array", "arrays"},
    "operator": {"operator", "operators"},
    "class": {"class", "classes"},
    "object": {"object", "objects"},
    "inheritance": {"inheritance", "derived", "parent", "child"},
    "database": {"database", "databases", "db"},
    "conditional": {
        "conditional", "condition", "conditions", "if", "else",
        "elif", "decision", "decisions"
    },
    "recursion": {"recursion", "recursive", "recursively"},
    "exception": {"exception", "exceptions", "error", "errors"},
    "file": {"file", "files", "handling"},
}


# ==========================================================
# 3. TEXT CLEANING
# ==========================================================

def clean_text(text):
    text = str(text or "")

    text = re.sub(
        r"---\s*Page\s+\d+\s*---|\[Page\s+\d+\]",
        " ",
        text,
        flags=re.I
    )

    text = re.sub(
        r"(?i)viva\s+practice\s+questions",
        " ",
        text
    )

    text = re.sub(r"\s+", " ", text)

    return text.strip()


def _tokens(text):
    return [
        word.lower()
        for word in re.findall(
            r"[A-Za-z][A-Za-z0-9_]*",
            str(text or "")
        )
    ]


def _normal_word(word):
    word = word.lower()

    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"

    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]

    return word


def _important_words(text):
    return [
        _normal_word(word)
        for word in _tokens(text)
        if word not in STOP_WORDS and len(word) > 2
    ]


# ==========================================================
# 4. PAGE-AWARE TEXT EXTRACTION
# ==========================================================

_PAGE_PATTERN = re.compile(
    r"---\s*Page\s+(\d+)\s*---|\[Page\s+(\d+)\]",
    re.I
)


def extract_page_sections(text):
    """Split extracted PDF text into page sections."""

    text = str(text or "")
    matches = list(_PAGE_PATTERN.finditer(text))

    if not matches:
        cleaned = text.strip()

        return [
            {"page": None, "text": cleaned}
        ] if cleaned else []

    sections = []

    for index, match in enumerate(matches):

        end = (
            matches[index + 1].start()
            if index + 1 < len(matches)
            else len(text)
        )

        body = text[match.end():end].strip()

        if body:
            sections.append({
                "page": int(match.group(1) or match.group(2)),
                "text": body
            })

    return sections


def _looks_like_code(sentence):
    text = sentence.strip()

    if "\\n" in text:
        return True

    if re.match(
        r"^(import|from|def|class|print\s*\(|input\s*\()",
        text
    ):
        return True

    if re.match(r"^\w+\s*=\s*\S", text) and len(text.split()) <= 8:
        return True

    symbols = sum(
        1 for char in text
        if not (
            char.isalnum()
            or char.isspace()
            or char in ".,'-:;"
        )
    )

    return symbols / max(1, len(text)) > 0.20


_SKIP_LABEL = re.compile(
    r"^(result|output|algorithm|program|sample|viva|easy|medium|hard)\b\s*:",
    re.I
)


def split_sentences(text):
    text = clean_text(text)

    if not text:
        return []

    parts = re.split(
        r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])",
        text
    )

    sentences = []
    seen = set()

    for part in parts:

        sentence = part.strip(" \t\r\n•-")
        words = sentence.split()

        if not MIN_SENTENCE_WORDS <= len(words) <= MAX_SENTENCE_WORDS:
            continue

        if _looks_like_code(sentence):
            continue

        if _SKIP_LABEL.match(sentence):
            continue

        key = sentence.lower()

        if key not in seen:
            seen.add(key)
            sentences.append(sentence)

    return sentences


def _passages(text):
    sections = extract_page_sections(text)

    if len(sections) == 1 and sections[0]["page"] is None:

        blocks = [
            block.strip()
            for block in re.split(
                r"\n\s*\n",
                sections[0]["text"]
            )
            if block.strip()
        ]

        return [
            {"page": None, "text": block}
            for block in blocks
        ]

    return sections


def extract_sentences_with_pages(text):
    output = []

    for passage_id, passage in enumerate(_passages(text)):

        for position, sentence in enumerate(
            split_sentences(passage["text"])
        ):

            output.append({
                "sentence": sentence,
                "page": passage["page"],
                "passage_id": passage_id,
                "position": position,
                "passage_text": clean_text(passage["text"])
            })

    return output


# ==========================================================
# 5. KEYWORDS AND TOPICS
# ==========================================================

def extract_keywords(text, limit=10):
    counts = Counter(_important_words(text))

    return [
        word
        for word, _ in counts.most_common(limit)
    ]


def _topic_terms(topic, subject=""):
    words = set(_important_words(topic))
    subject_words = set(_important_words(subject))

    remaining = words - subject_words - {
        "programming", "lab", "laboratory"
    }

    return remaining or words


def expand_topic_terms(topic, subject=""):
    terms = _topic_terms(topic, subject)
    expanded = set(terms)

    for term in terms:
        if term in TOPIC_SYNONYMS:
            expanded.update(TOPIC_SYNONYMS[term])

    return {
        _normal_word(word)
        for word in expanded
    }


def _is_general_topic(topic):
    return (
        not topic
        or str(topic).lower().strip() in {"general", "all", "any"}
    )


def topic_relevance(sentence, topic, subject=""):
    if _is_general_topic(topic):
        return True

    terms = expand_topic_terms(topic, subject)

    words = {
        _normal_word(word)
        for word in _tokens(sentence)
    }

    return bool(terms & words)


def filter_topic_sentences(sentences, topic, subject=""):
    return [
        sentence
        for sentence in sentences
        if topic_relevance(sentence, topic, subject)
    ]


def rank_sentences(sentences, topic, subject=""):
    terms = expand_topic_terms(topic, subject)
    ranked = []

    for item in sentences:

        sentence = (
            item.get("sentence", "")
            if isinstance(item, dict)
            else str(item)
        )

        words = {
            _normal_word(word)
            for word in _tokens(sentence)
        }

        overlap = len(terms & words)

        if terms and overlap == 0:
            continue

        relevance = (
            min(overlap / len(terms), 1.0)
            if terms else 0.1
        )

        information = min(
            len(_important_words(sentence)) / 15,
            1.0
        )

        ranked.append((
            0.75 * relevance + 0.25 * information,
            item
        ))

    ranked.sort(
        key=lambda pair: pair[0],
        reverse=True
    )

    return [
        item
        for _, item in ranked
    ]


# ==========================================================
# 6. KEY-POINT EXTRACTION
# ==========================================================

def _sentences_of(reference):
    return [
        part.strip()
        for part in re.split(
            r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])",
            clean_text(reference)
        )
        if part.strip()
    ]


def _strip_label(sentence):
    return re.sub(
        r"^(aim|theory|objective)\s*:\s*",
        "",
        sentence.strip(),
        flags=re.I
    ).rstrip(" .")


def extract_key_points(reference, limit=5):
    """Extract key points from the reference answer."""

    sentences = [
        _strip_label(sentence)
        for sentence in _sentences_of(reference)
    ]

    points = [
        sentence
        for sentence in sentences
        if len(sentence.split()) >= 4
    ]

    if len(points) < 3:

        expanded = []

        for sentence in sentences:

            clauses = re.split(
                r";\s+|,\s+(?:and|while|whereas|but|which)\s+|,\s+",
                sentence
            )

            clauses = [
                re.sub(
                    r"^(and|or|which|means)\s+",
                    "",
                    clause.strip()
                )
                for clause in clauses
            ]

            clauses = [
                clause
                for clause in clauses
                if 3 <= len(clause.split()) <= 20
            ]

            if len(clauses) >= 2:
                expanded.extend(clauses)

            elif len(sentence.split()) >= 4:
                expanded.append(sentence)

        if len(expanded) > len(points):
            points = expanded

    unique = []
    seen = set()

    for point in points:

        key = re.sub(r"\W+", "", point.lower())

        if key and key not in seen:
            seen.add(key)
            unique.append(point)

    if not unique:
        cleaned = _strip_label(clean_text(reference))

        if cleaned:
            unique = [cleaned]

    return unique[:limit]


# ==========================================================
# 7. SENTENCE PARSING
# ==========================================================

_INTRO = re.compile(
    r"^(in|for|with|within|during|using|by)\s+[A-Za-z0-9_ ]{1,30},\s*",
    re.I
)

_S = r"(?P<s>[^,;:]{2,60}?)(?<!\bthe)(?<!\ba)(?<!\ban)"

_MEANS = re.compile(
    rf"^{_S}\s+is\s+(?P<a>[^,;:]{{2,40}}),\s*which means\s+(?P<r>.+)$",
    re.I
)

_PURPOSE = re.compile(
    rf"^{_S}\s+(?P<v>is used to|are used to|is used for|are used for|"
    r"helps?|allows?|enables?|lets?)\s+(?P<r>.+)$",
    re.I
)

_PASSIVE = re.compile(
    rf"^{_S}\s+(?P<be>is|are)\s+(?P<p>defined|created|declared|initialized|"
    r"initialised|written|accessed|assigned|called|executed|represented|"
    r"determined|generated)\s+(?P<r>.+)$",
    re.I
)

_ACTION_VERBS = (
    "returns?|generates?|adds?|executes?|displays?|accepts?|sends?|"
    "checks?|determines?|defines?|supports?|provides?|identifies|"
    "calculates?|converts?|removes?|sorts?|finds?|reads?"
)

_ACTION = re.compile(
    rf"^{_S}\s+(?P<v>{_ACTION_VERBS})\s+(?P<r>.+)$",
    re.I
)

_DEFINE = re.compile(
    rf"^{_S}\s+(?P<v>is|are|refers to|means|can be defined as)\s+(?P<r>.+)$",
    re.I
)

_STORE = re.compile(
    rf"^{_S}\s+(?P<v>stores?|contains?|holds?)\s+(?P<r>.+)$",
    re.I
)

_PLURAL_VERBS = {
    "are", "are used to", "are used for", "store", "contain", "hold",
    "help", "allow", "enable", "let"
}

_BAD_SUBJECT_WORDS = {
    "store", "stores", "contain", "contains", "hold", "holds", "use",
    "used", "uses", "allow", "allows", "help", "helps", "that", "which",
    "when", "if", "because", "can", "will", "may", "should", "is", "are",
    "returns", "return", "executes", "so", "then"
}

_ANAPHORA = {
    "it", "this", "that", "these", "those", "they", "which", "there",
    "he", "she", "we", "you", "i", "following", "its", "their"
}

_PROPER_NAMES = {
    "Python", "Java", "SQL", "MySQL", "NumPy", "Pandas", "Excel", "Linux",
    "Windows", "Streamlit", "Colab", "Jupyter", "Git", "GitHub",
    "Anaconda", "Matplotlib", "TensorFlow", "PyTorch", "C", "C++"
}

_BAD_DEFINE_START = {
    "also", "not", "always", "never", "commonly", "usually", "often",
    "only", "very", "still", "then", "generally", "typically"
}

_GENERIC_SUBJECTS = {
    "python", "the program", "this program", "the experiment",
    "the manual", "a program", "the code"
}


def _valid_subject(subject, allow_generic=False):
    words = subject.lower().split()

    if not words or len(words) > 7:
        return False

    if (
        not allow_generic
        and subject.lower().strip() in _GENERIC_SUBJECTS
    ):
        return False

    if words[0] in _ANAPHORA or words[0][0].isdigit():
        return False

    return not any(
        word in _BAD_SUBJECT_WORDS
        for word in words
    )


def _tidy_subject(subject):
    subject = subject.strip(" \"'")
    first = subject.split(" ")[0]

    if first.lower() in {"a", "an", "the"}:
        return subject[0].lower() + subject[1:]

    if first.istitle() and first not in _PROPER_NAMES:
        return subject[0].lower() + subject[1:]

    return subject


def _base_verb(verb):
    verb = verb.lower()

    if verb.endswith("ies"):
        return verb[:-3] + "y"

    if verb.endswith("s") and not verb.endswith("ss"):
        return verb[:-1]

    return verb


def _parse_sentence(sentence):
    text = _INTRO.sub(
        "",
        sentence.strip().rstrip(".!?")
    )

    if re.match(r"(?i)^aim\s*:", text):
        return {
            "kind": "aim",
            "subject": "",
            "plural": False
        }

    match = _MEANS.match(text)

    if match and _valid_subject(
        match.group("s"),
        allow_generic=True
    ):
        return {
            "kind": "means",
            "subject": _tidy_subject(match.group("s")),
            "plural": False,
            "attribute": match.group("a").strip()
        }

    patterns = (
        ("purpose", _PURPOSE),
        ("passive", _PASSIVE),
        ("action", _ACTION),
        ("define", _DEFINE),
        ("store", _STORE)
    )

    for kind, pattern in patterns:

        match = pattern.match(text)

        if not match:
            continue

        subject = match.group("s").strip()

        if not _valid_subject(subject):
            continue

        if len(match.group("r").split()) < 2:
            continue

        first_word = match.group("r").split()[0].lower()

        if kind == "define":
            if (
                first_word.endswith("ly")
                or first_word in _BAD_DEFINE_START
            ):
                continue

        verb = (
            match.groupdict().get("v")
            or match.groupdict().get("be")
            or "is"
        ).lower()

        parsed = {
            "kind": kind,
            "subject": _tidy_subject(subject),
            "plural": verb in _PLURAL_VERBS
        }

        if kind == "passive":
            parsed["plural"] = (
                match.group("be").lower() == "are"
            )
            parsed["participle"] = match.group("p").lower()

        if kind == "action":
            parsed["base"] = _base_verb(verb)
            parsed["plural"] = not verb.endswith("s")

        return parsed

    return None


def detect_question_type(sentence):
    parsed = _parse_sentence(clean_text(sentence))
    return parsed["kind"] if parsed else "general"


# ==========================================================
# 8. QUESTION TEMPLATES
# ==========================================================

_HARD_COMMON = [
    "Explain {s} with an example from your laboratory experiment.",
    "What mistakes can occur when working with {s}, and how can you avoid them?",
    "Compare {s} with a related concept. When would you prefer each?",
    "If {s} behaved differently, how would it affect your program?"
]

_TEMPLATES = {

    "Easy": {
        "define": [
            "What {be} {s}?",
            "Define {s}."
        ],
        "purpose": [
            "What {be} {s} used for?",
            "State the purpose of {s}."
        ],
        "store": [
            "What {do} {s} store or contain?"
        ],
        "passive": [
            "How {be} {s} {p}?"
        ],
        "action": [
            "What {do} {s} {base}?"
        ],
        "means": [
            "What does it mean to say that {s} {be} {a}?"
        ],
        "aim": [
            "What is the aim of the experiment on {topic}?"
        ]
    },

    "Medium": {
        "define": [
            "Explain {s} in your own words.",
            "Why {be} {s} important in {subject}?"
        ],
        "purpose": [
            "How {do} {s} help in {subject}?",
            "Explain the purpose of {s} with a small example."
        ],
        "store": [
            "How {do} {s} store and manage data in {subject}?"
        ],
        "passive": [
            "Explain how {s} {be} {p} in {subject}."
        ],
        "action": [
            "Explain the role of {s} in {subject}, using an example."
        ],
        "means": [
            "Explain what it means that {s} {be} {a}, with an example."
        ],
        "aim": [
            "Explain the aim of this experiment and how you would achieve it."
        ]
    },

    "Hard": {
        "define": _HARD_COMMON,
        "purpose": _HARD_COMMON,
        "store": _HARD_COMMON,
        "passive": _HARD_COMMON,
        "action": _HARD_COMMON,
        "means": [
            "What problems can arise because {s} {be} {a}, and how would you handle them?"
        ],
        "aim": [
            "How would you modify the program in this experiment to handle an invalid or boundary input?",
            "What is one alternative approach to this experiment, and how would it differ?"
        ]
    }
}

_FALLBACK = {

    "Easy": [
        "What does your laboratory manual explain about {t}?",
        "Define {t} in one or two lines.",
        "State one important point about {t}."
    ],

    "Medium": [
        "Explain the working and purpose of {t}.",
        "Why {be} {t} important in {subject}?",
        "Describe how {t} {be} used in your experiment."
    ],

    "Hard": [
        "Discuss the importance and practical application of {t}.",
        "What errors can occur when working with {t}, and how would you fix them?",
        "How would you improve or extend the experiment on {t}?"
    ]
}


def _build_question_text(parsed, topic, difficulty, subject, variant):
    subject_label = subject.strip() or "your laboratory work"
    topic_name = str(topic or "this concept").strip().rstrip("?.")

    if parsed:
        templates = _TEMPLATES[difficulty][parsed["kind"]]
        template = templates[variant % len(templates)]

        plural = parsed.get("plural", False)

        return template.format(
            s=parsed.get("subject", ""),
            be="are" if plural else "is",
            do="do" if plural else "does",
            p=parsed.get("participle", ""),
            base=parsed.get("base", ""),
            a=parsed.get("attribute", ""),
            topic=topic_name,
            subject=subject_label
        )

    templates = _FALLBACK[difficulty]

    plural = (
        topic_name.lower().endswith("s")
        and not topic_name.lower().endswith("ss")
    )

    return templates[variant % len(templates)].format(
        t=topic_name,
        subject=subject_label,
        be="are" if plural else "is"
    )


# ==========================================================
# 9. CREATE ONE QUESTION
# ==========================================================

def create_question(
    sentence,
    topic,
    difficulty="Medium",
    subject="",
    reference=None,
    page=None,
    variant=0,
    allow_generic=True,
    passage=None
):
    sentence = clean_text(sentence)

    if not sentence or len(_tokens(sentence)) < MIN_SENTENCE_WORDS:
        return None

    if difficulty not in DIFFICULTY_LEVELS:
        difficulty = "Medium"

    parsed = _parse_sentence(sentence)

    if parsed is None and not allow_generic:
        return None

    question = _build_question_text(
        parsed,
        topic,
        difficulty,
        subject,
        variant
    )

    reference = clean_text(reference or sentence)

    return {
        "question": question,
        "reference": reference,
        "topic": str(topic or "General").strip(),
        "difficulty": difficulty,
        "key_points": extract_key_points(reference),
        "keywords": extract_keywords(reference, limit=5),
        "question_type": parsed["kind"] if parsed else "general",
        "source": "PDF",
        "source_page": page,
        "source_passage": clean_text(passage or reference),
        "subject": subject
    }


def is_valid_question(item):
    if not isinstance(item, dict):
        return False

    question = str(item.get("question", "")).strip()
    reference = str(item.get("reference", "")).strip()

    if not question or not reference:
        return False

    if not question.endswith(("?", ".")):
        return False

    if len(question.split()) < 4:
        return False

    return bool(item.get("key_points"))


# ==========================================================
# 10. REFERENCE ANSWERS
# ==========================================================

_CONTINUATION = re.compile(
    r"^(it|this|they|these|its|such|the following|for example|e\.g\.|"
    r"(common )?examples?)\b",
    re.I
)


def _head_term(subject):
    words = [
        word
        for word in _tokens(subject)
        if word not in STOP_WORDS and len(word) > 2
    ]

    return canon(words[-1]) if words else ""


def _reference_for(items, index, parsed):
    item = items[index]

    selected = [item["sentence"]]
    words = len(item["sentence"].split())

    head = _head_term(parsed["subject"]) if parsed else ""

    generic_heads = {
        canon(word)
        for word in ("function", "method", "value", "program", "python")
    }

    for follower in items[index + 1:index + 3]:

        if follower["passage_id"] != item["passage_id"]:
            break

        text = follower["sentence"]
        related = bool(_CONTINUATION.match(text))

        if (
            not related
            and head
            and head not in generic_heads
            and head in content_terms(text)
        ):
            related = True

        if (
            not related
            or words + len(text.split()) > MAX_REFERENCE_WORDS
        ):
            break

        selected.append(text)
        words += len(text.split())

    return " ".join(selected)


def _topic_reference(items, index, topic, subject):
    item = items[index]
    terms = expand_topic_terms(topic, subject)

    selected = []
    words = 0

    for other in items:

        if other["passage_id"] != item["passage_id"]:
            continue

        tokens = {
            _normal_word(word)
            for word in _tokens(other["sentence"])
        }

        if terms & tokens and words < MAX_REFERENCE_WORDS:
            selected.append(other["sentence"])
            words += len(other["sentence"].split())

    return " ".join(selected[:3]) or item["sentence"]


# ==========================================================
# 11. STRUCTURED MANUAL SUPPORT
# ==========================================================

def _items_from_blocks(blocks):
    passage_text = {}

    for block in blocks:
        exp_index = block.get("exp_index", 0)
        passage_text.setdefault(exp_index, []).append(
            block.get("text", "")
        )

    items = []
    positions = {}

    for block in blocks:
        text = clean_text(block.get("text", ""))

        if not text:
            continue

        pid = block.get("exp_index", 0)
        experiment = block.get("experiment", "")

        for sentence in split_sentences(text):
            position = positions.get(pid, 0)
            positions[pid] = position + 1

            items.append({
                "sentence": sentence,
                "page": block.get("page"),
                "passage_id": pid,
                "position": position,
                "passage_text": clean_text(
                    " ".join(passage_text.get(pid, []))
                ),
                "experiment": experiment
            })

    return items


def _round_robin(items):
    groups = {}

    for item in items:
        groups.setdefault(item["passage_id"], []).append(item)

    queues = list(groups.values())
    ordered = []

    while any(queues):
        for queue in queues:
            if queue:
                ordered.append(queue.pop(0))

    return ordered


def _collect_items(source, topic, subject):
    try:
        if parse_manual is None or select_topic_blocks is None:
            raise ImportError(
                "manual_structure module is unavailable"
            )

        manual = parse_manual(source)

        if isinstance(manual, dict) and manual.get("experiments"):

            mode, blocks, titles = select_topic_blocks(
                manual,
                topic
            )

            items = _items_from_blocks(blocks or [])

            if items:
                ordered = (
                    _round_robin(items)
                    if mode == "general"
                    else list(items)
                )

                return items, ordered, mode, titles or []

    except (
        ImportError,
        KeyError,
        TypeError,
        ValueError,
        AttributeError
    ):
        pass

    items = extract_sentences_with_pages(source)

    if not items:
        return [], [], "legacy", []

    if _is_general_topic(topic):
        ordered = list(items)
    else:
        ordered = rank_sentences(items, topic, subject)

    return items, ordered, "legacy", []


# ==========================================================
# 12. MAIN QUESTION GENERATOR
# ==========================================================

def generate_viva_questions(
    context,
    subject="Python Programming",
    topic="General",
    difficulty="Medium",
    number_of_questions=5,
    full_text=None
):
    """
    Generate viva questions from a laboratory manual.

    full_text is preferred when the complete PDF text is available.
    """

    source = (
        full_text
        if full_text and str(full_text).strip()
        else context
    )

    if not source or not str(source).strip():
        return []

    if difficulty not in DIFFICULTY_LEVELS:
        difficulty = "Medium"

    try:
        number_of_questions = int(number_of_questions)
    except (ValueError, TypeError):
        number_of_questions = DEFAULT_QUESTION_COUNT

    number_of_questions = max(
        1,
        min(number_of_questions, MAX_QUESTION_COUNT)
    )

    items, ordered, mode, experiments = _collect_items(
        str(source),
        topic,
        subject
    )

    if not items or not ordered:
        return []

    index_of = {
        id(item): index
        for index, item in enumerate(items)
    }

    questions = []
    seen_questions = set()
    seen_sources = set()

    def add(item, allow_generic, variant=None, reuse=False):

        source_key = re.sub(
            r"\W+",
            "",
            item["sentence"].lower()
        )

        if not reuse and source_key in seen_sources:
            return False

        parsed = _parse_sentence(item["sentence"])

        if parsed is None and not allow_generic:
            return False

        item_index = index_of[id(item)]

        if parsed and parsed["kind"] == "aim":
            reference = item["sentence"]

        elif parsed:
            reference = _reference_for(
                items,
                item_index,
                parsed
            )

        else:
            reference = _topic_reference(
                items,
                item_index,
                topic,
                subject
            )

        question = create_question(
            sentence=item["sentence"],
            topic=topic,
            difficulty=difficulty,
            subject=subject,
            reference=reference,
            page=item.get("page"),
            variant=(
                len(questions)
                if variant is None
                else variant
            ),
            allow_generic=allow_generic,
            passage=item.get("passage_text", "")
        )

        if not is_valid_question(question):
            return False

        question_key = re.sub(
            r"\W+",
            "",
            question["question"].lower()
        )

        if question_key in seen_questions:
            return False

        question["experiment"] = item.get("experiment", "")
        question["selection_mode"] = mode

        questions.append(question)

        seen_questions.add(question_key)
        seen_sources.add(source_key)

        return True

    # Pass 1: Specific questions
    for item in ordered:
        if len(questions) >= number_of_questions:
            break

        add(item, allow_generic=False)

    # Pass 2: General topic questions
    for item in ordered:
        if len(questions) >= number_of_questions:
            break

        add(item, allow_generic=True)

    # Pass 3: Alternative templates if needed
    for variant in range(1, 5):

        if len(questions) >= number_of_questions:
            break

        for item in ordered:

            if len(questions) >= number_of_questions:
                break

            add(
                item,
                allow_generic=True,
                variant=variant,
                reuse=True
            )

    return questions


# ==========================================================
# 13. QUESTION ACCESS HELPERS
# ==========================================================

def get_question_text(item):
    if isinstance(item, dict):
        return str(item.get("question", "")).strip()

    return str(item or "").strip()


def get_question_reference(item):
    if isinstance(item, dict):
        return str(item.get("reference", "")).strip()

    return ""


def get_question_topic(item):
    if isinstance(item, dict):
        return str(item.get("topic", "")).strip()

    return ""


def get_question_difficulty(item):
    if isinstance(item, dict):
        return str(item.get("difficulty", "Medium")).strip()

    return "Medium"


def get_question_key_points(item):
    if isinstance(item, dict):
        return list(item.get("key_points", []) or [])

    return []


def get_question_source_page(item):
    if isinstance(item, dict):
        return item.get("source_page")

    return None


def get_question_source_passage(item):
    if isinstance(item, dict):
        return str(item.get("source_passage", "")).strip()

    return ""


# ==========================================================
# 14. FORMAT QUESTIONS
# ==========================================================

def format_viva_questions(questions):
    if not questions:
        return "No questions available."

    output = []

    for index, item in enumerate(questions, start=1):

        key_points = get_question_key_points(item)
        page = get_question_source_page(item)

        output.append(
            f"Question {index}: {get_question_text(item)}\n"
            f"Topic: {get_question_topic(item)}\n"
            f"Difficulty: {get_question_difficulty(item)}\n"
            f"Reference Answer: {get_question_reference(item)}\n"
            f"Key Points: {'; '.join(key_points)}\n"
            f"Source Page: {page if page else 'Not available'}\n"
        )

    return "\n".join(output)


# ==========================================================
# 15. TOPIC SUGGESTIONS
# ==========================================================

def _title_case(text):
    words = text.strip(" .:-").split()

    return " ".join(
        word if word.isupper()
        else word[:1].upper() + word[1:]
        for word in words
    )


def _add_topic(topics, candidate):
    candidate = _title_case(
        re.sub(r"\s+", " ", candidate)
    )

    if len(candidate) < 3:
        return

    if candidate.lower() not in {
        topic.lower()
        for topic in topics
    }:
        topics.append(candidate)


def suggest_topics(text, max_topics=8, top_n=None):
    """
    Suggest topics using:
    1. Topics listed in the manual.
    2. Experiment titles.
    3. Frequently occurring keywords.
    """

    if top_n:
        max_topics = top_n

    if isinstance(text, (list, tuple)):
        text = "\n\n".join(
            str(part)
            for part in text
        )

    text = str(text or "")

    if not text.strip():
        return []

    topics = []

    match = re.search(
        r"(?im)^\s*topics?\s*:\s*(.+)$",
        text
    )

    if match:
        for part in re.split(
            r",|;|\band\b",
            match.group(1)
        ):
            _add_topic(topics, part)

    if not topics:
        for match in re.finditer(
            r"(?im)^\s*(?:experiment|exercise|practical|unit|chapter)"
            r"\s*\d+\s*[:.\-–]\s*(.+)$",
            text
        ):
            for part in re.split(
                r",|\band\b",
                match.group(1)
            ):
                _add_topic(topics, part)

    if len(topics) < 3:

        counts = Counter()

        ignored = {
            "example", "output", "program", "result", "figure",
            "given", "value", "return", "statement", "definition",
            "start", "stop", "display", "number", "read", "create"
        }

        for sentence in split_sentences(text):
            for word in _important_words(sentence):
                if word not in ignored:
                    counts[word] += 1

        for word, count in counts.most_common(30):
            _add_topic(topics, word)

            if len(topics) >= max_topics:
                break

    return topics[:max_topics]


# ==========================================================
# 16. GENERATION SUMMARY
# ==========================================================

def get_generation_summary(questions):
    if not questions:
        return {
            "total_questions": 0,
            "topics": [],
            "difficulty": None,
            "pages_used": []
        }

    return {
        "total_questions": len(questions),

        "topics": sorted({
            item.get("topic", "")
            for item in questions
            if isinstance(item, dict) and item.get("topic")
        }),

        "difficulty": questions[0].get("difficulty"),

        "pages_used": sorted({
            item.get("source_page")
            for item in questions
            if isinstance(item, dict)
            and item.get("source_page") is not None
        })
    }


# ==========================================================
# 17. QUICK TEST
# ==========================================================

def test_question_generator():

    sample_context = (
        "[Page 2] A variable is a named memory location used to store a "
        "value. In Python, a variable is created when a value is assigned "
        "to it. Python supports several built-in data types. Common "
        "examples include int for whole numbers, float for decimal "
        "numbers, str for text, and bool for True or False values. The "
        "type() function returns the data type of a value."
    )

    for level in DIFFICULTY_LEVELS:

        questions = generate_viva_questions(
            context=sample_context,
            subject="Python Programming",
            topic="Variables",
            difficulty=level,
            number_of_questions=4
        )

        print(f"\n{level}")
        print(format_viva_questions(questions))

    return True


if __name__ == "__main__":
    test_question_generator()