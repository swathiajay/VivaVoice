"""
VivaVoice - PDF Processor

What is new in this version
1. Repeated headers / footers (and repeated boilerplate lines) are removed.
2. Wrapped PDF lines are joined back into complete sentences.
3. Page numbers are kept:  every chunk starts with "[Page N]".
4. Code, "Viva Practice Questions" lists and cover-page metadata are
   ignored when retrieving content.
5. Retrieval returns readable passages (about 3 sentences), never
   overlapping, ranked by SBERT (if available) + keyword overlap,
   with a TF-IDF fallback.

The public function names are unchanged, so lab_analyzer.py and the
existing tests keep working.
"""

import re
import logging
import math

import streamlit as st

from pypdf import PdfReader

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from modules.semantic_model import (
    MODEL_NAME as SBERT_MODEL_NAME,
    get_sentence_model,
    embed_texts
)

from modules.text_utils import (
    STOP_WORDS,
    content_terms,
    analyze
)


# ============================================================
# 1. CONFIGURATION
# ============================================================

logger = logging.getLogger(__name__)

MIN_SENTENCE_WORDS = 3

DEFAULT_CHUNK_SIZE = 1000
DEFAULT_OVERLAP = 200

DEFAULT_TOP_K = 3
DEFAULT_WINDOW = 3

MIN_COMBINED_SCORE = 0.20

GENERIC_QUERY_WORDS = {
    "python", "programming", "program", "lab", "laboratory",
    "experiment", "manual", "topic", "concept", "basic", "basics"
}

SKIPPED_SECTIONS = {"program", "viva", "instructions", "result"}

PAGE_MARKER_RE = re.compile(
    r"^\s*---\s*Page\s+(\d+)\s*---\s*$",
    re.IGNORECASE | re.MULTILINE
)

PAGE_TAG_RE = re.compile(
    r"^\s*\[Page\s+(\d+)\]\s*",
    re.IGNORECASE
)

BULLET_RE = re.compile(
    r"^\s*(?:[•●▪◦‣∙·*]|[-–—])\s+"
)

NUMBERED_RE = re.compile(
    r"^\s*\d{1,2}[.)]\s+"
)

SECTION_RE = re.compile(
    r"^(?P<label>aim|objectives?|theory|algorithm|procedure|"
    r"sample python program|sample program|program|source code|code|"
    r"result|output|conclusion|viva practice questions|"
    r"viva questions|instructions)"
    r"\s*(?::\s*(?P<rest>.*))?$",
    re.IGNORECASE
)

SECTION_MAP = {
    "aim": "aim",
    "objective": "aim",
    "objectives": "aim",
    "theory": "theory",
    "algorithm": "algorithm",
    "procedure": "algorithm",
    "sample python program": "program",
    "sample program": "program",
    "program": "program",
    "source code": "program",
    "code": "program",
    "result": "result",
    "output": "result",
    "conclusion": "result",
    "viva practice questions": "viva",
    "viva questions": "viva",
    "instructions": "instructions"
}

EXPERIMENT_RE = re.compile(
    r"^(?:experiment|exercise|practical|lab|unit|chapter|module)"
    r"\s*(?:no\.?)?\s*\d+\b.*$",
    re.IGNORECASE
)

META_LINE_RE = re.compile(
    r"^(subject|level|experiments?|topics?|course|semester|"
    r"prepared by|department)\s*:",
    re.IGNORECASE
)


# ============================================================
# 2. SMALL HELPERS
# ============================================================

def _is_heading_only(line):

    line = line.strip()

    match = SECTION_RE.match(line)

    if match and not (match.group("rest") or "").strip():
        return True

    return bool(EXPERIMENT_RE.match(line))


def _looks_like_code(line):

    text = line.strip()

    if not text:
        return False

    if "\\n" in text:
        return True

    patterns = (
        r"^(def|class)\s+\w+",
        r"^(import|from)\s+\w+",
        r"^(if|elif|while|for)\b[^.]*:\s*$",
        r"^else\s*:\s*$",
        r"^print\s*\(",
        r"^input\s*\(",
    )

    if any(re.match(pattern, text) for pattern in patterns):
        return True

    if (
        re.match(r"^\w+(\[.*\])?\s*[+\-*/]?=\s*\S", text)
        and len(text.split()) <= 8
    ):
        return True

    symbols = sum(
        1 for char in text
        if not (char.isalnum() or char.isspace() or char in ".,'-:;")
    )

    return symbols / max(1, len(text)) > 0.20


def _split_sentences_in_line(line):

    parts = re.split(
        r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])",
        line
    )

    return [part.strip() for part in parts if part.strip()]


def _with_period(text):

    text = text.strip()

    if text and text[-1] not in ".!?":
        text += "."

    return text


# ============================================================
# 3. PDF TEXT EXTRACTION
# ============================================================

def _normalise_line_key(line):

    line = BULLET_RE.sub("", line.lower())

    line = re.sub(r"\d+", "#", line)

    return re.sub(r"\s+", " ", line).strip()


def _remove_repeated_lines(pages):
    """
    Remove headers, footers and boilerplate that repeat on many pages.
    Section headings (Theory, Algorithm ...) are always kept.
    """

    total_pages = len(pages)

    if total_pages < 3:
        return pages

    threshold = max(3, math.ceil(0.5 * total_pages))

    page_sets = {}

    for number, text in pages.items():

        for line in text.splitlines():

            key = _normalise_line_key(line)

            if key:
                page_sets.setdefault(key, set()).add(number)

    repeated = {
        key
        for key, numbers in page_sets.items()
        if len(numbers) >= threshold
    }

    cleaned = {}

    for number, text in pages.items():

        kept = []

        for line in text.splitlines():

            key = _normalise_line_key(line)

            if (
                key in repeated
                and not _is_heading_only(line.strip())
            ):
                continue

            kept.append(line)

        cleaned[number] = "\n".join(kept)

    return cleaned


def extract_text_from_pdf(pdf_file):

    if pdf_file is None:
        return None

    try:

        pdf_file.seek(0)

        reader = PdfReader(pdf_file)

        if reader.is_encrypted:

            try:

                if not reader.decrypt(""):

                    st.error(
                        "This PDF is password protected. "
                        "Please upload an unlocked PDF."
                    )

                    return None

            except Exception:

                st.error("Unable to unlock this PDF.")

                return None

        pages = {}

        for page_number, page in enumerate(reader.pages, start=1):

            try:

                page_text = page.extract_text(
                    extraction_mode="layout"
                )

            except TypeError:

                page_text = page.extract_text()

            except Exception as error:

                logger.warning(
                    "Unable to extract page %s: %s",
                    page_number,
                    error
                )

                continue

            if page_text and page_text.strip():
                pages[page_number] = page_text

        if not pages:

            st.warning(
                "No readable text was found in this PDF. "
                "The PDF may contain scanned images. "
                "OCR processing may be required."
            )

            return None

        pages = _remove_repeated_lines(pages)

        extracted = "\n".join(
            f"\n--- Page {number} ---\n{text}"
            for number, text in pages.items()
            if text.strip()
        )

        return clean_pdf_text(
            extracted,
            keep_page_markers=True
        )

    except Exception as error:

        logger.exception("PDF extraction failed.")

        st.error(f"PDF processing failed: {error}")

        return None

    finally:

        try:
            pdf_file.seek(0)
        except Exception:
            pass


# ============================================================
# 4. PDF INFORMATION
# ============================================================

def get_pdf_information(pdf_file):

    if pdf_file is None:
        return None

    try:

        pdf_file.seek(0)

        reader = PdfReader(pdf_file)

        metadata = reader.metadata

        return {
            "total_pages": len(reader.pages),

            "file_name": getattr(
                pdf_file,
                "name",
                "Uploaded PDF"
            ),

            "file_size": getattr(pdf_file, "size", 0),

            "title": (
                metadata.title
                if metadata and metadata.title
                else "Unknown"
            ),

            "author": (
                metadata.author
                if metadata and metadata.author
                else "Unknown"
            ),

            "is_encrypted": reader.is_encrypted
        }

    except Exception as error:

        logger.exception("PDF information extraction failed.")

        st.error(
            f"Unable to retrieve PDF information: {error}"
        )

        return None

    finally:

        try:
            pdf_file.seek(0)
        except Exception:
            pass


# ============================================================
# 5. CLEAN PDF TEXT
# ============================================================

def clean_pdf_text(text, keep_page_markers=False):

    if not text:
        return ""

    text = str(text)

    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # Some PDFs export bullets as invisible control characters.

    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uf0b7\uf0a7]", " ", text)

    if not keep_page_markers:

        text = re.sub(
            r"---\s*Page\s+\d+\s*---",
            "\n",
            text,
            flags=re.IGNORECASE
        )

    # Repair a common heading extraction error.

    text = re.sub(
        r"(?i)(?<!\w)heory\s*:",
        "Theory:",
        text
    )

    # Join words split by a hyphen at the end of a line.

    text = re.sub(
        r"([a-zA-Z])-\s*\n\s*([a-zA-Z])",
        r"\1\2",
        text
    )

    text = re.sub(r"[ \t]+", " ", text)

    lines = [line.strip() for line in text.splitlines()]

    text = "\n".join(lines)

    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


# ============================================================
# 6. LOGICAL LINES (UNWRAP PDF LINE BREAKS)
# ============================================================

def _logical_lines(page_text):
    """
    Join wrapped lines so every returned line is one bullet, one heading
    or one complete sentence group.
    """

    output = []

    buffer = ""

    def flush():

        nonlocal buffer

        if buffer.strip():
            output.append(buffer.strip())

        buffer = ""

    for raw in str(page_text or "").splitlines():

        line = raw.strip()

        if not line:
            flush()
            continue

        is_bullet = bool(BULLET_RE.match(line))

        line = BULLET_RE.sub("", line)

        line = NUMBERED_RE.sub("", line)

        if is_bullet or _is_heading_only(line) or SECTION_RE.match(line):

            flush()

            buffer = line

            if _is_heading_only(line):
                flush()

            continue

        if buffer and not re.search(r"[.!?:;]$", buffer):

            buffer += " " + line

        else:

            flush()

            buffer = line

    flush()

    return output


# ============================================================
# 7. SPLIT TEXT INTO CHUNKS
# ============================================================

def _split_pages(text):
    """Return [(page_number or None, body_text), ...]."""

    matches = list(PAGE_MARKER_RE.finditer(text))

    if not matches:
        return [(None, text)]

    pages = []

    leading = text[:matches[0].start()].strip()

    if leading:
        pages.append((None, leading))

    for index, match in enumerate(matches):

        end = (
            matches[index + 1].start()
            if index + 1 < len(matches)
            else len(text)
        )

        body = text[match.end():end].strip()

        if body:
            pages.append((int(match.group(1)), body))

    return pages


def _break_long_line(line, limit, overlap):

    pieces = []

    start = 0

    step = max(1, limit - overlap)

    while start < len(line):

        piece = line[start:start + limit].strip()

        if piece:
            pieces.append(piece)

        start += step

    return pieces


def _pack_lines(lines, prefix, chunk_size, overlap):

    limit = max(50, chunk_size - len(prefix))

    chunks = []

    current = []

    length = 0

    def emit():

        if current:
            chunks.append(prefix + "\n".join(current))

    for line in lines:

        pieces = (
            _break_long_line(line, limit, overlap)
            if len(line) > limit
            else [line]
        )

        for piece in pieces:

            addition = len(piece) + (1 if current else 0)

            if current and length + addition > limit:

                emit()

                carry = []
                carry_length = 0

                for previous in reversed(current):

                    if carry_length + len(previous) + 1 > overlap:
                        break

                    carry.insert(0, previous)
                    carry_length += len(previous) + 1

                current[:] = carry
                length = carry_length

                if length + len(piece) + 1 > limit:
                    current.clear()
                    length = 0

                addition = len(piece) + (1 if current else 0)

            current.append(piece)
            length += addition

    emit()

    return chunks


def split_text_into_chunks(
    text,
    chunk_size=DEFAULT_CHUNK_SIZE,
    overlap=DEFAULT_OVERLAP
):

    if not text:
        return []

    if not isinstance(chunk_size, int) or chunk_size <= 0:
        raise ValueError("Chunk size must be a positive integer.")

    if not isinstance(overlap, int):
        raise ValueError("Overlap must be an integer.")

    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("Overlap must be smaller than chunk size.")

    text = clean_pdf_text(text, keep_page_markers=True)

    if not text:
        return []

    chunks = []

    for page_number, body in _split_pages(text):

        lines = _logical_lines(body)

        if not lines:
            continue

        prefix = f"[Page {page_number}]\n" if page_number else ""

        chunks.extend(
            _pack_lines(lines, prefix, chunk_size, overlap)
        )

    unique = []

    seen = set()

    for chunk in chunks:

        if chunk not in seen:
            seen.add(chunk)
            unique.append(chunk)

    return unique


# ============================================================
# 8. UNITS (ONE SENTENCE + PAGE + SECTION)
# ============================================================

def _parse_units(chunks):

    units = []

    seen = set()

    title = ""
    section = "body"
    page = None

    for chunk in chunks or []:

        text = str(chunk or "")

        tag = PAGE_TAG_RE.match(text)

        if tag:
            page = int(tag.group(1))
            text = text[tag.end():]

        for raw in text.splitlines():

            line = BULLET_RE.sub("", raw.strip())

            if not line:
                continue

            if EXPERIMENT_RE.match(line):
                title = line
                section = "body"
                continue

            match = SECTION_RE.match(line)

            if match:

                label = match.group("label").lower()

                section = SECTION_MAP.get(label, "body")

                rest = (match.group("rest") or "").strip()

                if not rest:
                    continue

                line = f"Aim: {rest}" if section == "aim" else rest

            if META_LINE_RE.match(line):
                continue

            is_code = section == "program" or _looks_like_code(line)

            for sentence in _split_sentences_in_line(line):

                key = (
                    page,
                    re.sub(r"\W+", "", sentence.lower())
                )

                if key in seen:
                    continue

                seen.add(key)

                units.append({
                    "text": sentence,
                    "page": page,
                    "title": title,
                    "section": section,
                    "code": is_code or _looks_like_code(sentence)
                })

    return units


def _usable(unit):

    if unit["code"] or unit["section"] in SKIPPED_SECTIONS:
        return False

    return len(unit["text"].split()) >= 4


# ============================================================
# 9. SPLIT INTO SENTENCES (kept for compatibility)
# ============================================================

def split_into_sentences(text):

    if not text:
        return []

    text = clean_pdf_text(text)

    results = []

    seen = set()

    for line in _logical_lines(text):

        for sentence in _split_sentences_in_line(line):

            sentence = re.sub(r"\s+", " ", sentence.strip())

            if len(sentence.split()) < MIN_SENTENCE_WORDS:
                continue

            key = sentence.lower()

            if key not in seen:
                seen.add(key)
                results.append(sentence)

    return results


# ============================================================
# 10. CONTEXT WINDOWS
# ============================================================

def _build_windows(units, window_size):

    groups = []

    current = []

    previous_key = None

    for index, unit in enumerate(units):

        if not _usable(unit):

            if current:
                groups.append(current)

            current = []
            previous_key = None

            continue

        key = (unit["page"], unit["section"], unit["title"])

        if current and key != previous_key:
            groups.append(current)
            current = []

        current.append(index)

        previous_key = key

    if current:
        groups.append(current)

    windows = []

    for group in groups:

        starts = (
            range(len(group) - window_size + 1)
            if len(group) >= window_size
            else [0]
        )

        for start in starts:

            members = group[start:start + window_size]

            first = units[members[0]]

            body = " ".join(
                _with_period(units[i]["text"])
                for i in members
            )

            text = (
                f"[Page {first['page']}] {body}"
                if first["page"]
                else body
            )

            windows.append({
                "indices": set(members),
                "text": text,
                "body": body,
                "page": first["page"],
                "title": first["title"],
                "section": first["section"],
                "rank_text": f"{first['title']}. {body}"
            })

    return windows


def create_context_windows(chunks, window_size=3):

    if not chunks:
        return []

    if not isinstance(window_size, int) or window_size < 1:
        return []

    units = _parse_units(chunks)

    windows = _build_windows(units, window_size)

    return list(dict.fromkeys(w["text"] for w in windows))


# ============================================================
# 11. SEMANTIC MODEL (compatibility wrappers)
# ============================================================

def load_semantic_model():

    return get_sentence_model()


def calculate_semantic_similarity(query, candidates):

    if not query or not candidates:
        return None

    embeddings = embed_texts([query] + list(candidates))

    if embeddings is None:
        return None

    return embeddings[1:] @ embeddings[0]


def calculate_tfidf_similarity(query, candidates):

    if not query or not candidates:
        return []

    try:

        vectorizer = TfidfVectorizer(
            analyzer=analyze,
            sublinear_tf=True
        )

        matrix = vectorizer.fit_transform(
            list(candidates) + [query]
        )

        return cosine_similarity(
            matrix[-1],
            matrix[:-1]
        ).flatten()

    except (ValueError, TypeError) as error:

        logger.warning("TF-IDF calculation failed: %s", error)

        return []


def is_useful_content(text):

    if not text:
        return False

    if len(str(text).split()) < 6:
        return False

    return not re.fullmatch(
        r"(?i)(chapter|experiment|unit|section)\s*\d*",
        str(text).strip()
    )


# ============================================================
# 12. RETRIEVAL
# ============================================================

def _query_overlap(query, text):

    terms = {
        word
        for word in re.findall(r"[a-z][a-z0-9_]*", query.lower())
        if word not in GENERIC_QUERY_WORDS
    }

    terms = content_terms(" ".join(terms)) or content_terms(query)

    if not terms:
        return 0.0

    return len(terms & content_terms(text)) / len(terms)


def retrieve_relevant_passages(
    chunks,
    query,
    top_k=3,
    window_size=DEFAULT_WINDOW
):
    """
    Return a list of dictionaries:
    {"text", "page", "title", "section", "score"}
    Passages never overlap and are ordered best first.
    """

    if not chunks:
        return []

    if not query or not str(query).strip():
        return []

    try:
        top_k = int(top_k)
    except (TypeError, ValueError):
        return []

    if top_k <= 0:
        return []

    query = str(query).strip()

    units = _parse_units(chunks)

    windows = _build_windows(units, window_size)

    windows = [
        window for window in windows
        if is_useful_content(window["body"])
    ]

    if not windows:
        return []

    overlaps = [
        _query_overlap(query, window["rank_text"])
        for window in windows
    ]

    semantic = calculate_semantic_similarity(
        query,
        [window["rank_text"] for window in windows]
    )

    if semantic is not None:

        scores = [
            0.6 * float(sem) + 0.4 * overlap
            for sem, overlap in zip(semantic, overlaps)
        ]

    else:

        tfidf = calculate_tfidf_similarity(
            query,
            [window["rank_text"] for window in windows]
        )

        peak = max(tfidf) if len(tfidf) and max(tfidf) > 0 else 1.0

        scores = [
            0.5 * (float(value) / peak) + 0.5 * overlap
            for value, overlap in zip(tfidf, overlaps)
        ] if len(tfidf) else overlaps

    # Prefer long, conceptual passages over short procedural steps.

    for index, window in enumerate(windows):

        length_factor = min(1.0, len(window["body"].split()) / 25)

        section_factor = {
            "theory": 1.0,
            "body": 1.0,
            "aim": 0.9,
            "algorithm": 0.7
        }.get(window["section"], 0.8)

        scores[index] *= (0.6 + 0.4 * length_factor) * section_factor

    order = sorted(
        range(len(windows)),
        key=lambda index: scores[index],
        reverse=True
    )

    chosen = []

    used = set()

    for index in order:

        if scores[index] < MIN_COMBINED_SCORE:
            break

        window = windows[index]

        if window["indices"] & used:
            continue

        used |= window["indices"]

        chosen.append({
            "text": window["text"],
            "page": window["page"],
            "title": window["title"],
            "section": window["section"],
            "score": round(float(scores[index]), 3)
        })

        if len(chosen) >= top_k:
            break

    return chosen


def retrieve_relevant_chunks(
    chunks,
    query,
    top_k=3
):
    """Same as retrieve_relevant_passages, returning only the text."""

    return [
        passage["text"]
        for passage in retrieve_relevant_passages(
            chunks,
            query,
            top_k=top_k
        )
    ]


# ============================================================
# 13. SUMMARY HELPERS
# ============================================================

def get_retrieval_information(chunks):

    if not chunks:

        return {
            "total_chunks": 0,
            "average_chunk_length": 0
        }

    total_length = sum(len(chunk) for chunk in chunks)

    return {
        "total_chunks": len(chunks),
        "average_chunk_length": total_length // len(chunks)
    }


def retrieve_context(chunks, query, top_k=3):

    relevant = retrieve_relevant_chunks(chunks, query, top_k)

    if not relevant:
        return ""

    return "\n\n".join(relevant)


def get_pdf_summary(text, chunks):

    text = text or ""

    chunks = chunks or []

    total_length = sum(len(chunk) for chunk in chunks)

    return {
        "total_characters": len(text),

        "total_words": len(text.split()),

        "total_chunks": len(chunks),

        "average_chunk_length": (
            total_length // len(chunks) if chunks else 0
        )
    }


# ============================================================
# 14. QUICK TEST
# ============================================================

def test_pdf_processing():

    sample_text = """
    --- Page 1 ---
    Experiment 1: Variables
    Theory
    - A variable is a named storage location used
    to store data values in a program.
    - A while loop repeatedly executes a block
    of code as long as its condition is true.
    - A function is a reusable block of code
    designed to perform a particular task.
    """

    chunks = split_text_into_chunks(
        sample_text,
        chunk_size=250,
        overlap=50
    )

    print("Total chunks:", len(chunks))

    for index, result in enumerate(
        retrieve_relevant_chunks(chunks, "while loop", top_k=2),
        start=1
    ):

        print(f"{index}. {result}")

    print(get_pdf_summary(sample_text, chunks))


if __name__ == "__main__":

    test_pdf_processing()
