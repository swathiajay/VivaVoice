"""
VivaVoice - Manual Structure Parser and Topic Selector

Why this module exists
----------------------
The old pipeline treated the PDF as a flat bag of sentences. Algorithm steps,
sample programs and sentences from OTHER experiments could therefore leak into
the questions for a topic such as "Lists".

This module reads the manual the way a human does:

    Experiment -> Aim / Theory / Algorithm / Program / Result / Viva

and selects ONLY the Aim and Theory text of the experiment(s) that match the
chosen topic (title first, then aim, then theory).
"""

import re


# ============================================================
# 1. SMALL TEXT HELPERS
# ============================================================

def stem(word):
    """Very small, consistent stemmer (ordered/unordered, loop/looping...)."""

    w = str(word).lower()

    if w.endswith("ically") and len(w) > 8:
        w = w[:-6] + "ic"
    elif len(w) > 5 and w.endswith("ies"):
        w = w[:-3] + "y"
    elif len(w) > 5 and w.endswith("ing"):
        w = w[:-3]
    elif len(w) > 4 and w.endswith("ed"):
        w = w[:-2]
    elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        w = w[:-1]

    if len(w) > 4 and w.endswith("e"):
        w = w[:-1]

    return w


_TOPIC_STOP = {
    "and", "of", "the", "in", "python", "programming", "lab",
    "laboratory", "basic", "basics", "concept", "concepts", "using",
    "with", "for", "to", "a", "an", "on", "about"
}

_SPLIT = {
    "datatype": ("data", "type"),
    "datatypes": ("data", "type"),
}

_ALIASES = {
    stem(key): {stem(item) for item in values}
    for key, values in {
        "conditional": {"if", "else", "elif", "decision", "condition"},
        "condition": {"if", "else", "elif", "conditional"},
        "loop": {"iteration", "iterate", "while", "for"},
        "function": {"def", "parameter"},
        "variable": {"identifier"},
        "dictionary": {"dict"},
        "string": {"str", "text"},
        "integer": {"int"},
        "boolean": {"bool"},
    }.items()
}

GENERAL_TOPICS = {"", "general", "all", "any"}


def topic_terms(topic):
    raw = re.findall(r"[a-z0-9]+", str(topic or "").lower())

    terms = []

    for word in raw:

        if word in _SPLIT:
            terms.extend(_SPLIT[word])
            continue

        if word in _TOPIC_STOP:
            continue

        terms.append(stem(word))

    return list(dict.fromkeys(terms))


def is_general_topic(topic):
    return (
        str(topic or "").strip().lower() in GENERAL_TOPICS
        or not topic_terms(topic)
    )


def _stems(text):
    return {
        stem(word)
        for word in re.findall(r"[a-z0-9]+", str(text or "").lower())
    }


def _hit(term, tokens):
    return term in tokens or bool(_ALIASES.get(term, set()) & tokens)


def _fraction(terms, tokens):

    if not terms:
        return 0.0

    return sum(1 for term in terms if _hit(term, tokens)) / len(terms)


# ============================================================
# 2. LINE PATTERNS
# ============================================================

_PAGE = re.compile(
    r"^\s*(?:---\s*Page\s+(\d+)\s*---|\[Page\s+(\d+)\])\s*(.*)$",
    re.I
)

_RUNNING_HEAD = re.compile(r"^.{0,80}\bPage\s+\d+\s*$", re.I)

_BULLET = re.compile(r"^\s*(?:[•●▪◦‣∙·*]|[-–—])\s+")

_EXP = re.compile(
    r"^(?:experiment|exercise|practical|lab|unit|chapter|module)"
    r"\s*(?:no\.?)?\s*(\d+)\s*[:.\-–—]?\s*(.*)$",
    re.I
)

_SEC = re.compile(
    r"^(aim|objectives?|theory|algorithm|procedure|sample python program|"
    r"sample program|program|source code|code|result|output|conclusion|"
    r"viva practice questions|viva questions|instructions)"
    r"\s*(?::\s*(.*))?$",
    re.I
)

_SECTION_MAP = {
    "aim": "aim", "objective": "aim", "objectives": "aim",
    "theory": "theory",
    "algorithm": "algorithm", "procedure": "algorithm",
    "sample python program": "program", "sample program": "program",
    "program": "program", "source code": "program", "code": "program",
    "result": "result", "output": "result", "conclusion": "result",
    "viva practice questions": "viva", "viva questions": "viva",
    "instructions": "instructions"
}

_META = re.compile(
    r"^(subject|level|experiments?|topics?|course|semester|"
    r"prepared by|department)\s*:\s*(.*)$",
    re.I
)


# ============================================================
# 3. PARSER
# ============================================================

def parse_manual(text):
    """
    Returns {"experiments": [...], "topics": [...]}.
    Each experiment:
        {"number", "title", "page", "sections": {"aim": [blocks],
                                                 "theory": [blocks]}}
    Each block: {"text", "page"}
    Only Aim and Theory are kept - they are the only sections that contain
    explanations suitable for viva questions.
    """

    experiments = []
    topics = []

    exp = None
    section = "front"
    page = None
    current = None

    def flush():

        nonlocal current

        if (
            current
            and current["text"].strip()
            and exp is not None
            and section in ("aim", "theory")
        ):
            exp["sections"].setdefault(section, []).append(current)

        current = None

    for raw in str(text or "").replace("\r", "\n").split("\n"):

        line = re.sub(r"[ \t]+", " ", raw).strip()

        marker = _PAGE.match(line)

        if marker:
            flush()
            page = int(marker.group(1) or marker.group(2))
            line = (marker.group(3) or "").strip()

        if not line:
            flush()
            continue

        if _RUNNING_HEAD.match(line):
            continue

        match = _EXP.match(line)

        if match:

            flush()

            exp = {
                "number": int(match.group(1)),
                "title": match.group(2).strip(" :.-–—"),
                "page": page,
                "sections": {}
            }

            experiments.append(exp)
            section = "title"
            continue

        match = _META.match(line)

        if match:

            flush()

            if match.group(1).lower().startswith("topic"):

                topics = [
                    part.strip(" .")
                    for part in re.split(r",|;|\band\b", match.group(2))
                    if part.strip(" .")
                ]

            continue

        match = _SEC.match(line)

        if match:

            flush()

            section = _SECTION_MAP[match.group(1).lower()]

            rest = (match.group(2) or "").strip()

            if rest and section in ("aim", "theory") and exp is not None:
                current = {"text": rest, "page": page}

            continue

        if exp is None or section not in ("aim", "theory"):
            continue

        is_bullet = bool(_BULLET.match(line))

        line = _BULLET.sub("", line)

        if is_bullet or current is None:

            flush()
            current = {"text": line, "page": page}

        elif (
            not re.search(r"[.!?:;]$", current["text"])
            or line[:1].islower()
        ):
            # A wrapped PDF line: join it back to the sentence.
            current["text"] += " " + line

        else:

            flush()
            current = {"text": line, "page": page}

    flush()

    return {"experiments": experiments, "topics": topics}


# ============================================================
# 4. TOPIC SELECTION
# ============================================================

def _experiment_blocks(manual, index):

    exp = manual["experiments"][index]

    label = exp["title"] or f"Experiment {exp['number']}"

    blocks = []

    for section in ("aim", "theory"):

        for block in exp["sections"].get(section, []):

            text = block["text"]

            if section == "aim" and not re.match(r"(?i)^aim\s*:", text):
                text = f"Aim: {text}"

            blocks.append({
                "text": text,
                "page": block["page"] or exp["page"],
                "experiment": label,
                "exp_index": index,
                "section": section
            })

    return blocks


def _experiment_score(exp, terms):

    title = _stems(exp["title"])

    aim = _stems(" ".join(b["text"] for b in exp["sections"].get("aim", [])))

    theory = _stems(
        " ".join(b["text"] for b in exp["sections"].get("theory", []))
    )

    return (
        0.60 * _fraction(terms, title)
        + 0.25 * _fraction(terms, aim)
        + 0.15 * _fraction(terms, theory)
    )


def select_topic_blocks(manual, topic):
    """
    Returns (mode, blocks, experiment_titles)

    mode:
      "experiment" - topic matched one or more experiments (best case)
      "sentence"   - no experiment matched; blocks that mention the topic
      "general"    - no topic / nothing matched; the whole manual
    """

    experiments = manual.get("experiments", [])

    if not experiments:
        return "general", [], []

    everything = [
        _experiment_blocks(manual, index)
        for index in range(len(experiments))
    ]

    def whole_manual():

        flat = [block for blocks in everything for block in blocks]

        return "general", flat, [
            exp["title"] for exp in experiments
        ]

    if is_general_topic(topic):
        return whole_manual()

    terms = topic_terms(topic)

    scores = [
        _experiment_score(exp, terms)
        for exp in experiments
    ]

    best = max(scores)

    if best >= 0.45:

        cutoff = max(0.45, 0.7 * best)

        chosen = [
            index for index, score in enumerate(scores)
            if score >= cutoff
        ]

        blocks = [
            block for index in chosen for block in everything[index]
        ]

        return (
            "experiment",
            blocks,
            [experiments[index]["title"] for index in chosen]
        )

    # No experiment is clearly about the topic: look for blocks
    # that mention it.

    ranked = []

    for blocks in everything:

        for block in blocks:

            tokens = _stems(block["text"])

            hits = sum(1 for term in terms if _hit(term, tokens))

            if hits:
                ranked.append((hits, block))

    if ranked:

        ranked.sort(key=lambda pair: -pair[0])

        blocks = [block for _, block in ranked]

        titles = list(dict.fromkeys(b["experiment"] for b in blocks))

        return "sentence", blocks, titles

    return whole_manual()
