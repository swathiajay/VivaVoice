import hashlib
import re

import pymupdf
import streamlit as st

from modules.llm_helper import list_models, llm_generate_questions
from modules.pdf_processor import (
    extract_text_from_pdf,
    retrieve_relevant_chunks,
    split_text_into_chunks,
)
from modules.question_generator import (
    generate_viva_questions,
    get_question_reference,
    get_question_text,
    suggest_topics,
)

st.set_page_config(
    page_title="VivaVoice | Lab Analyzer",
    page_icon="📚",
    layout="wide",
)

DEFAULTS = {
    "extracted_text": "",
    "lab_chunks": [],
    "lab_subject": "",
    "generated_questions": [],
    "retrieved_content": [],
    "last_search_query": "",
    "uploaded_pdf_name": "",
    "uploaded_pdf_id": "",
    "topic_suggestions": [],
    "question_source": "",
    "question_difficulty": "Medium",
    "lab_search_query": "",
    "viva_results": {},
    "viva_completed": False,
}

for key, value in DEFAULTS.items():
    st.session_state.setdefault(key, value)


def reset_lab_state(preserve_pdf_meta: bool = False):
    keep_meta = (
        {
            "extracted_text": st.session_state.get("extracted_text", ""),
            "lab_chunks": st.session_state.get("lab_chunks", []),
            "lab_subject": st.session_state.get("lab_subject", ""),
            "uploaded_pdf_name": st.session_state.get("uploaded_pdf_name", ""),
            "uploaded_pdf_id": st.session_state.get("uploaded_pdf_id", ""),
            "topic_suggestions": st.session_state.get("topic_suggestions", []),
        }
        if preserve_pdf_meta
        else {}
    )

    for key, default_val in DEFAULTS.items():
        st.session_state[key] = default_val

    for key, val in keep_meta.items():
        st.session_state[key] = val


def normalize_chunks(items) -> list[str]:
    if not items:
        return []
    if isinstance(items, (str, dict)):
        items = [items]

    cleaned = []
    for item in items:
        if isinstance(item, str):
            text = item.strip()
        elif isinstance(item, dict):
            text = next(
                (
                    str(item[k]).strip()
                    for k in ("text", "content", "chunk", "page_content")
                    if isinstance(item.get(k), str) and item[k].strip()
                ),
                "",
            )
        else:
            text = str(item).strip()
        if text:
            cleaned.append(text)
    return cleaned


@st.cache_data(ttl=30, show_spinner=False)
def get_available_models() -> list[str]:
    try:
        return list_models() or []
    except Exception:
        return []


def format_reference_points(answer) -> list[str]:
    if not answer:
        return ["Reference answer is not available."]

    text = re.sub(r"\bPage\s*:?\s*\d+\b", "", str(answer), flags=re.IGNORECASE).strip()
    points: list[str] = []

    for raw_line in text.splitlines():
        line = re.sub(r"^[\s•●▪◦\-*]+|^\d+[\.)]\s*", "", raw_line).strip()
        if not line:
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", line):
            s = sentence.strip()
            if s:
                points.append(s)

    return points or ["Reference answer is not available."]


def _latin_safe(text: str) -> str:
    replacements = {
        "–": "-",
        "—": "-",
        "’": "'",
        "‘": "'",
        "“": '"',
        "”": '"',
        "•": "-",
        "→": "->",
        "≥": ">=",
        "≤": "<=",
        "×": "x",
    }
    out = str(text)
    for src, dst in replacements.items():
        out = out.replace(src, dst)
    return out.encode("latin-1", errors="replace").decode("latin-1")


def build_combined_pdf(questions: list, subject: str, topic: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    margin = 55
    page_w, page_h = page.rect.width, page.rect.height
    usable_w = page_w - (2 * margin)
    y = margin

    def write_block(text: str, size: float = 10, bold: bool = False, gap: float = 7):
        nonlocal page, y
        fontname = "hebo" if bold else "helv"
        safe = _latin_safe(text)

        words = safe.split()
        lines: list[str] = []
        current = ""

        for word in words:
            trial = f"{current} {word}".strip()
            if pymupdf.get_text_length(
                trial,
                fontname=fontname,
                fontsize=size,
            ) <= usable_w:
                current = trial
            else:
                if current:
                    lines.append(current)
                current = word
        if current:
            lines.append(current)

        line_h = size * 1.55
        for line in lines:
            if y + line_h > page_h - 50:
                page = doc.new_page()
                y = margin
            page.insert_text((margin, y), line, fontsize=size, fontname=fontname)
            y += line_h
        y += gap

    write_block("VIVAVOICE", size=22, bold=True, gap=4)
    write_block("LABORATORY VIVA QUESTION & ANSWER SHEET", size=13, bold=True, gap=14)
    write_block(f"Subject: {subject}", size=11, bold=True, gap=4)
    write_block(f"Topic: {topic}", size=11, bold=True, gap=14)

    write_block("SECTION A - VIVA QUESTIONS", size=13, bold=True, gap=10)
    for idx, item in enumerate(questions, start=1):
        write_block(f"Q{idx}: {get_question_text(item)}", size=11, bold=True, gap=10)

    write_block("SECTION B - REFERENCE ANSWERS", size=13, bold=True, gap=12)
    for idx, item in enumerate(questions, start=1):
        q_text = get_question_text(item)
        ref_text = get_question_reference(item)
        write_block(f"Q{idx}: {q_text}", size=11, bold=True, gap=6)
        write_block("Key Points:", size=10, bold=True, gap=4)
        for pt in format_reference_points(ref_text):
            write_block(f"- {pt}", size=10, bold=False, gap=4)
        y += 6

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def collect_unique_questions(
    context: str,
    subject: str,
    topic: str,
    difficulty: str,
    count: int,
    models: list[str],
) -> tuple[list, str]:
    cleaned: list = []
    seen: set[str] = set()
    source = "Built-in Question Generator"

    def fetch_batch(batch_size: int) -> tuple[list, str]:
        if models:
            try:
                ai_items = (
                    llm_generate_questions(
                        context=context,
                        subject=subject,
                        topic=topic,
                        difficulty=difficulty,
                        number_of_questions=batch_size,
                        model=models[0],
                    )
                    or []
                )
                if ai_items:
                    return ai_items, "Ollama"
            except Exception:
                pass

        fallback_items = (
            generate_viva_questions(
                context=context,
                subject=subject,
                topic=topic,
                difficulty=difficulty,
                number_of_questions=batch_size,
            )
            or []
        )
        return fallback_items, "Built-in Question Generator"

    batch, source = fetch_batch(count)
    for item in batch:
        q_text = get_question_text(item).strip()
        if q_text and q_text.lower() not in seen:
            seen.add(q_text.lower())
            cleaned.append(item)

    retries = 0
    while len(cleaned) < count and retries < 2:
        retries += 1
        needed = (count - len(cleaned)) + 2
        extra, used_src = fetch_batch(needed)
        if cleaned == []:
            source = used_src
        for item in extra:
            q_text = get_question_text(item).strip()
            if q_text and q_text.lower() not in seen:
                seen.add(q_text.lower())
                cleaned.append(item)
            if len(cleaned) >= count:
                break

    return cleaned[:count], source


# --- Header & Subject ---

st.title("📚 Laboratory PDF Analyzer")
st.divider()

st.header("1. Select Subject")
subject_choice = st.selectbox(
    "Choose your subject",
    [
        "Python Programming",
        "Java Programming",
        "SQL / Database",
        "JavaScript",
        "Machine Learning",
        "Data Science",
        "Other",
    ],
)
subject = (
    st.text_input("Enter custom subject name") if subject_choice == "Other" else subject_choice
)

st.divider()

# --- Upload & Extract PDF ---

st.header("2. Upload Laboratory Manual")
uploaded_file = st.file_uploader("Choose PDF", type=["pdf"], label_visibility="collapsed")

if uploaded_file is not None:
    file_bytes = uploaded_file.getvalue()
    pdf_hash = hashlib.sha256(file_bytes).hexdigest()

    if st.session_state.uploaded_pdf_id and st.session_state.uploaded_pdf_id != pdf_hash:
        reset_lab_state()

    st.success(f"📄 {uploaded_file.name}")

    if st.button("Extract PDF Text", type="primary", use_container_width=True):
        if not subject.strip():
            st.warning("Please select or enter a subject first.")
        else:
            try:
                with st.spinner("Extracting manual content..."):
                    uploaded_file.seek(0)
                    extracted = extract_text_from_pdf(uploaded_file)

                    if not extracted or not extracted.strip():
                        st.error("No readable text found. Upload a text-based PDF.")
                    else:
                        chunks = split_text_into_chunks(extracted, chunk_size=1000, overlap=200)
                        if not chunks:
                            st.error("Could not split PDF content into chunks.")
                        else:
                            reset_lab_state()
                            st.session_state.extracted_text = extracted
                            st.session_state.lab_chunks = chunks
                            st.session_state.lab_subject = subject.strip()
                            st.session_state.uploaded_pdf_name = uploaded_file.name
                            st.session_state.uploaded_pdf_id = pdf_hash
                            st.session_state.topic_suggestions = (
                                suggest_topics(extracted, max_topics=8) or []
                            )
                            st.success("PDF extracted successfully.")
                            st.rerun()
            except Exception as exc:
                st.error(f"PDF extraction failed: {exc}")

# --- Topic Retrieval ---

if st.session_state.lab_chunks:
    st.divider()
    st.header("3. Search Laboratory Topic")

    suggestions = st.session_state.topic_suggestions
    if suggestions:
        st.caption("Suggested Topics")
        cols = st.columns(4)
        for idx, topic_name in enumerate(suggestions):
            if cols[idx % 4].button(
                str(topic_name),
                key=f"suggested_topic_{idx}",
                use_container_width=True,
            ):
                st.session_state.lab_search_query = str(topic_name)
                st.rerun()

    query = st.text_input(
        "Enter topic",
        key="lab_search_query",
        placeholder="Example: Variables, Loops, Functions",
    )

    if st.button("🔎 Find Relevant Content", use_container_width=True):
        cleaned_query = query.strip()
        if not cleaned_query:
            st.warning("Please enter a topic.")
        else:
            try:
                with st.spinner("Searching manual chunks..."):
                    raw_matches = retrieve_relevant_chunks(
                        st.session_state.lab_chunks,
                        cleaned_query,
                        top_k=5,
                    )
                    matches = normalize_chunks(raw_matches)

                st.session_state.retrieved_content = matches
                st.session_state.last_search_query = cleaned_query
                st.session_state.generated_questions = []
                st.session_state.question_source = ""
                st.session_state.viva_results = {}

                if matches:
                    st.success(f"Found {len(matches)} relevant passage(s).")
                else:
                    st.warning("No matching passages found. Try another topic.")
                st.rerun()
            except Exception as exc:
                st.error(f"Topic search failed: {exc}")

    if st.session_state.retrieved_content:
        with st.expander("📖 View Retrieved Passages"):
            for passage in st.session_state.retrieved_content:
                st.write(passage)

    # --- Question Generation ---

    st.divider()
    st.header("4. Generate Viva Questions")

    difficulty_options = ["Easy", "Medium", "Hard"]
    difficulty = st.selectbox(
        "Select Difficulty",
        difficulty_options,
        index=difficulty_options.index(st.session_state.question_difficulty),
    )
    st.session_state.question_difficulty = difficulty

    question_count = int(
        st.number_input("Number of Questions", min_value=1, max_value=20, value=5, step=1)
    )

    active_query = st.session_state.lab_search_query.strip()
    searched_query = st.session_state.last_search_query.strip()
    ready_to_generate = bool(
        st.session_state.retrieved_content and active_query and active_query == searched_query
    )

    if st.button(
        "🎓 Generate Viva Questions",
        type="primary",
        use_container_width=True,
        disabled=not ready_to_generate,
    ):
        context_text = "\n\n".join(st.session_state.retrieved_content)
        models = get_available_models()

        try:
            with st.spinner("Generating viva questions..."):
                questions, source = collect_unique_questions(
                    context=context_text,
                    subject=st.session_state.lab_subject,
                    topic=searched_query,
                    difficulty=difficulty,
                    count=question_count,
                    models=models,
                )

            st.session_state.generated_questions = questions
            st.session_state.question_source = source if questions else ""
            st.session_state.viva_results = {}

            if len(questions) == question_count:
                st.success(f"Generated {len(questions)} questions ({source}).")
            elif questions:
                st.warning(
                    f"Generated {len(questions)} of {question_count} requested questions ({source})."
                )
            else:
                st.error("Unable to generate questions for this topic.")
            st.rerun()
        except Exception as exc:
            st.error(f"Question generation failed: {exc}")

# --- Generated Questions, PDF Export & Examiner Handoff ---

generated = st.session_state.generated_questions
if generated:
    st.divider()
    st.header("5. Generated Viva Questions")
    if st.session_state.question_source:
        st.caption(f"Source: **{st.session_state.question_source}**")

    for idx, item in enumerate(generated, start=1):
        st.markdown(f"**Question {idx}. {get_question_text(item)}**")
        with st.expander("View Reference Answer"):
            ref = get_question_reference(item)
            if ref:
                for point in format_reference_points(ref):
                    st.markdown(f"- {point}")
            else:
                st.info("Reference answer is not available.")

    st.divider()
    st.header("6. Download Combined Question & Answer PDF")
    try:
        pdf_bytes = build_combined_pdf(
            questions=generated,
            subject=st.session_state.lab_subject or "General",
            topic=st.session_state.last_search_query or "General",
        )
        st.download_button(
            label="📘 Download Questions & Answers (PDF)",
            data=pdf_bytes,
            file_name="VivaVoice_Questions_and_Answers.pdf",
            mime="application/pdf",
            use_container_width=True,
            type="primary",
        )
    except Exception as exc:
        st.error(f"Could not generate PDF: {exc}")

    st.divider()
    if st.button("🎤 Start Viva Examiner", type="primary", use_container_width=True):
        st.session_state.viva_results = {}
        st.session_state.viva_completed = False
        st.switch_page("pages/viva_examiner.py")

st.divider()
st.caption("VivaVoice | Learn • Practise • Evaluate • Improve")