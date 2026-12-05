"""
VivaVoice - Shared text helpers

One place for stop words, a light stemmer and synonym groups so that
retrieval (pdf_processor) and scoring (answer_evaluator) treat words the
same way:  "stores" = "stored" = "storage" = "holds".
"""

import re


# ==========================================
# 1. STOP WORDS
# ==========================================

STOP_WORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "to", "of", "in", "on", "at", "for", "and", "or", "but", "with", "by",
    "from", "as", "it", "this", "that", "these", "those", "they", "them",
    "their", "we", "you", "your", "i", "he", "she", "its", "has", "have",
    "had", "do", "does", "did", "can", "could", "will", "would", "should",
    "may", "might", "must", "used", "using", "use", "uses", "which", "who",
    "what", "when", "where", "how", "why", "into", "also", "such", "than",
    "then", "there", "so", "if", "not", "any", "each", "every", "about",
    "between", "while", "after", "before", "through", "over", "per",
    "one", "some", "more", "most", "very", "just", "only", "own", "other",
    "example", "following", "explain", "describe", "discuss", "define",
    "like", "called", "means", "mean", "known"
}


# ==========================================
# 2. SYNONYM GROUPS
# ==========================================

SYNONYM_GROUPS = [
    {"store", "hold", "keep", "save", "contain", "storage", "retain",
     "kept", "held", "stored", "saved"},
    {"memory", "ram"},
    {"location", "place", "spot", "address", "space", "container"},
    {"value", "data", "content"},
    {"name", "named", "label", "identifier"},
    {"integer", "int", "whole"},
    {"float", "decimal", "fraction", "floating"},
    {"string", "str", "text", "characters"},
    {"boolean", "bool"},
    {"loop", "iteration", "iterate", "repeat", "repetition", "repeatedly"},
    {"function", "method", "subroutine"},
    {"condition", "conditional", "decision", "decide"},
    {"create", "make", "declare", "initialize", "initialise", "assign",
     "define"},
    {"display", "print", "show"},
    {"collection", "group", "sequence"},
    {"mutable", "changeable", "modifiable", "modify", "change"},
    {"immutable", "unchangeable"},
    {"reusable", "reuse"},
    {"dynamically", "dynamic", "runtime"},
    {"element", "item", "entry"},
    {"largest", "maximum", "max", "biggest", "greatest"},
    {"smallest", "minimum", "min"},
    {"dictionary", "dict"},
    {"tuple", "tuples"},
    {"parameter", "argument", "input"},
    {"return", "give", "send"},
    {"error", "exception", "bug"},
]


# ==========================================
# 3. TOKENS AND STEMS
# ==========================================

def tokenize(text):

    return re.findall(
        r"[a-z][a-z0-9_]*",
        str(text or "").lower()
    )


def stem(word):

    word = str(word).lower()

    for suffix in ("ations", "ation", "ing", "ed", "es", "s"):

        if word.endswith(suffix) and len(word) - len(suffix) >= 3:

            word = word[:-len(suffix)]
            break

    if word.endswith("e") and len(word) > 3:
        word = word[:-1]

    return word


_CANON = {}

for _group in SYNONYM_GROUPS:

    _stems = sorted(stem(word) for word in _group)

    for _word in _group:
        _CANON[stem(_word)] = "syn_" + _stems[0]


def canon(word):
    """Stem a word and map synonyms to one shared id."""

    stemmed = stem(word)

    return _CANON.get(stemmed, stemmed)


def content_terms(text):
    """Set of canonical content words (no stop words)."""

    return {
        canon(word)
        for word in tokenize(text)
        if word not in STOP_WORDS and len(word) > 2
    }


def analyze(text):
    """Analyzer for TfidfVectorizer: canonical words + bigrams."""

    words = [
        canon(word)
        for word in tokenize(text)
        if word not in STOP_WORDS and len(word) > 2
    ]

    return words + [
        f"{first}_{second}"
        for first, second in zip(words, words[1:])
    ]
