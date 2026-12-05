import hashlib
import re
import uuid

import pandas as pd
import streamlit as st

from modules.adaptive import next_difficulty
from modules.answer_evaluator import evaluate_answer
from modules.database import save_attempt, get_student_by_id
from modules.llm_helper import get_default_model, llm_coach


# =====================================================
# SESSION STATE
# =====================================================

DEFAULTS = {
    "generated_questions": [],
    "question_difficulty": "Medium",
    "viva_student_answer": "",
    "last_viva_result": None,
    "viva_attempt_scores": [],
    "viva_session_scores": [],
    "viva_use_ai_coach": True,
    "ollama_model": None,
    "viva_coach_result": None,
    "viva_voice_transcript": "",
    "viva_current_index": 0,
    "viva_selector_index": 0,
    "viva_answered_indices": set(),
    "viva_saved_submissions": set(),
    "viva_questions_sig": "",
    "viva_session_id": "",
    "viva_last_audio_hash": "",
    "viva_audio_nonce": 0,
}

for key, value in DEFAULTS.items():
    st.session_state.setdefault(key, value)


# =====================================================
# HELPER FUNCTIONS
# =====================================================

def reset_round(clear_answer=False):

    st.session_state.last_viva_result = None
    st.session_state.viva_coach_result = None

    if clear_answer:
        st.session_state.viva_student_answer = ""
        st.session_state.viva_voice_transcript = ""
        st.session_state.viva_last_audio_hash = ""
        st.session_state.viva_audio_nonce += 1


def parse_question(item):

    if not isinstance(item, dict):
        return "", "", [], "General", "Medium", None

    question = str(
        item.get("question", "")
    ).strip()

    reference = str(
        item.get("reference")
        or item.get("reference_answer")
        or item.get("answer")
        or ""
    ).strip()

    topic = str(
        item.get("topic") or "General"
    ).strip()

    difficulty = str(
        item.get("difficulty") or st.session_state.get("question_difficulty") or "Medium"
    ).strip().title()
    if difficulty not in {"Easy", "Medium", "Hard"}:
        difficulty = "Medium"

    source_page = item.get("source_page")

    raw_points = item.get("key_points", [])

    key_points = (
        [str(p).strip() for p in raw_points if str(p).strip()]
        if isinstance(raw_points, list)
        else []
    )

    return question, reference, key_points, topic, difficulty, source_page


def extract_score(result):

    try:
        return max(
            0.0,
            min(10.0, float(result.get("score", 0.0)))
        )

    except (TypeError, ValueError):
        return 0.0


def extract_list(result, primary, fallback):

    val = result.get(primary)

    if val is None:
        val = result.get(fallback, [])

    if isinstance(val, str):
        return [val.strip()] if val.strip() else []

    if isinstance(val, (list, tuple, set)):
        return [
            str(x).strip()
            for x in val
            if str(x).strip()
        ]

    return []


def record_difficulty(score):

    st.session_state.viva_session_scores = (
        list(st.session_state.viva_session_scores) + [float(score)]
    )
    updated = st.session_state.viva_session_scores[-3:]
    st.session_state.viva_attempt_scores = updated

    try:

        st.session_state.question_difficulty = next_difficulty(
            updated,
            current=st.session_state.question_difficulty,
        )

    except Exception:
        pass


def choose_next_question_index(entries, current_idx, answered_indices, target_difficulty):
    total = len(entries)
    if total <= 1:
        return 0

    unanswered = [
        (current_idx + offset) % total
        for offset in range(1, total)
        if ((current_idx + offset) % total) not in answered_indices
    ]

    if not unanswered:
        return (current_idx + 1) % total

    matching = [
        idx for idx in unanswered
        if entries[idx][5] == target_difficulty
    ]
    return matching[0] if matching else unanswered[0]


def safe_page_link(page_path, label):
    try:
        st.page_link(page_path, label=label)
    except Exception:
        pass


def format_reference_points(reference_text):
    if not reference_text:
        return []

    cleaned = re.sub(r"\bPage\s*:?\s*\d+\b", "", str(reference_text), flags=re.IGNORECASE).strip()
    points = []
    for raw_line in cleaned.splitlines():
        line = re.sub(r"^[\s•●▪◦\-*]+|^\d+[\.)]\s*", "", raw_line).strip()
        if not line:
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", line):
            s = sentence.strip()
            if s:
                points.append(s)
    return points or [cleaned]


# =====================================================
# VOICE TRANSCRIPTION
# =====================================================

def transcribe_audio(audio_file):

    try:
        import speech_recognition as sr

    except ImportError:

        st.error(
            "Install SpeechRecognition: "
            "pip install SpeechRecognition"
        )

        return None

    recognizer = sr.Recognizer()

    try:

        with sr.AudioFile(audio_file) as source:
            audio_data = recognizer.record(source)

        return recognizer.recognize_google(audio_data)

    except sr.UnknownValueError:

        st.error(
            "Could not clearly understand the audio. "
            "Please try again."
        )

    except Exception as exc:

        st.error(f"Speech-to-text error: {exc}")

    return None


# =====================================================
# STUDENT AUTHENTICATION
# =====================================================

if not st.session_state.get("authenticated", False):

    st.warning(
        "Please log in before starting your viva practice."
    )

    st.stop()


student = st.session_state.get("student", {})


# IMPORTANT:
# Use the registered student_id (TEXT),
# not the internal database id (INTEGER).

if isinstance(student, dict):

    student_id = student.get("student_id")

    student_name = (
        student.get("full_name")
        or student.get("name")
        or "Student"
    )

else:

    student_id = None
    student_name = "Student"


if not student_id:

    st.error(
        "Your login session does not contain the registered "
        "Student ID. Please log out and log in again."
    )

    st.stop()


# =====================================================
# VERIFY STUDENT IN DATABASE
# =====================================================

student_record = get_student_by_id(student_id)


if student_record is None:

    st.error(
        f"Student ID '{student_id}' was not found in the "
        "active VivaVoice database. Please verify the login "
        "database and log in again."
    )

    st.stop()


if not student_record.get("is_active", 1):

    st.error(
        f"Student ID '{student_id}' is inactive. "
        "Please contact your administrator."
    )

    st.stop()


# Use actual database values

student_id = student_record["student_id"]
student_name = student_record["full_name"]


# =====================================================
# QUESTION VALIDATION & DEDUPLICATION
# =====================================================

questions = st.session_state.get(
    "generated_questions", []
)

if not questions:

    st.warning(
        "No questions found. "
        "Generate questions from the Lab Analyzer first."
    )
    safe_page_link(
        "pages/lab_analyzer.py",
        label="📚 Go to Lab Analyzer",
    )

    st.stop()


raw_entries = [

    (idx, *parse_question(item))

    for idx, item in enumerate(questions)

]

valid_entries = []
seen_question_keys = set()

for entry in raw_entries:
    _, q_text, ref_text, *_ = entry
    if not (q_text and ref_text):
        continue
    norm_key = re.sub(r"\W+", "", q_text.lower())
    if norm_key and norm_key not in seen_question_keys:
        seen_question_keys.add(norm_key)
        valid_entries.append(entry)


if not valid_entries:

    st.error(
        "No complete questions with reference answers "
        "are available. Please regenerate."
    )
    safe_page_link(
        "pages/lab_analyzer.py",
        label="📚 Return to Lab Analyzer",
    )

    st.stop()


# Reset session round cleanly when a new question set is loaded
questions_sig = hashlib.sha256(
    "\n".join(entry[1] for entry in valid_entries).encode("utf-8")
).hexdigest()

if st.session_state.viva_questions_sig != questions_sig:
    st.session_state.viva_questions_sig = questions_sig
    st.session_state.viva_current_index = 0
    st.session_state.viva_selector_index = 0
    st.session_state.viva_answered_indices = set()
    st.session_state.viva_session_scores = []
    st.session_state.viva_attempt_scores = []
    st.session_state.viva_saved_submissions = set()
    st.session_state.viva_session_id = uuid.uuid4().hex[:12]
    st.session_state.question_difficulty = valid_entries[0][5]
    reset_round(clear_answer=True)

# Apply pending Next Question navigation BEFORE instantiating widgets
if "viva_pending_index" in st.session_state:
    pending_idx = int(st.session_state.pop("viva_pending_index"))
    if 0 <= pending_idx < len(valid_entries):
        st.session_state.viva_current_index = pending_idx
        st.session_state.viva_selector_index = pending_idx

if st.session_state.pop("viva_pending_clear", False):
    reset_round(clear_answer=True)

if (
    not isinstance(st.session_state.viva_selector_index, int)
    or not (0 <= st.session_state.viva_selector_index < len(valid_entries))
):
    st.session_state.viva_selector_index = 0
    st.session_state.viva_current_index = 0


# =====================================================
# HEADER
# =====================================================

st.title("🎓 Viva Examiner")

answered_count = len(st.session_state.viva_answered_indices)
total_questions = len(valid_entries)

st.caption(
    f"Student: **{student_name}** "
    f"· Recommended Difficulty: **{st.session_state.question_difficulty}** "
    f"· Progress: **{answered_count}/{total_questions} answered**"
)


# =====================================================
# RECENT PERFORMANCE
# =====================================================

session_scores = st.session_state.viva_session_scores

if session_scores:

    col1, col2 = st.columns(2)

    col1.metric(
        "Session Attempts",
        len(session_scores)
    )

    col2.metric(
        "Session Average",
        f"{pd.Series(session_scores).mean():.1f}/10"
    )


st.divider()


# =====================================================
# 1. QUESTION SELECTION
# =====================================================

st.subheader(f"Viva Question ({st.session_state.viva_current_index + 1} of {total_questions})")

def _format_question_option(pos):
    _, q_text, _, _, q_topic, _, _ = valid_entries[pos]
    done_prefix = "✅ " if pos in st.session_state.viva_answered_indices else ""
    return f"{done_prefix}Q{pos + 1} [{q_topic}]: {q_text}"

selected_index = st.selectbox(
    "Select a viva question",
    options=list(range(total_questions)),
    format_func=_format_question_option,
    key="viva_selector_index",
)

# Clear stale answers/evaluation when user switches question manually
if selected_index != st.session_state.viva_current_index:
    st.session_state.viva_current_index = selected_index
    reset_round(clear_answer=True)

_, question, reference_answer, key_points, topic, question_difficulty, source_page = (
    valid_entries[selected_index]
)

meta_parts = [
    f"**Topic:** `{topic}`",
    f"**Question Difficulty:** `{question_difficulty}`",
]
if source_page:
    meta_parts.append(f"**Source:** `Page {source_page}`")

st.markdown(" · ".join(meta_parts))

st.info(question)


# =====================================================
# 2. ANSWER INPUT
# =====================================================

st.divider()

st.subheader("Your Answer")

method = st.radio(
    "Answer Mode",
    ["Type Answer", "Voice Answer"],
    horizontal=True,
    key="viva_answer_mode",
)

answer_text = ""


if method == "Type Answer":

    answer_text = st.text_area(
        "Enter your answer",
        key="viva_student_answer",
        height=170,
        placeholder="Explain the concept clearly..."
    )


else:

    audio_input = st.audio_input(
        "Record your answer",
        key=f"viva_audio_input_{st.session_state.viva_audio_nonce}",
    )

    if audio_input is not None:

        audio_bytes = audio_input.getvalue()
        audio_hash = hashlib.sha256(audio_bytes).hexdigest()

        if audio_hash != st.session_state.viva_last_audio_hash:

            with st.spinner("Transcribing your voice answer..."):
                transcript = transcribe_audio(audio_input)

            st.session_state.viva_last_audio_hash = audio_hash

            if transcript:
                st.session_state.viva_voice_transcript = transcript

    answer_text = st.text_area(
        "Review or edit transcript",
        key="viva_voice_transcript",
        height=150,
        placeholder="Your voice transcript will appear here..."
    )


# =====================================================
# 3. EVALUATE ANSWER
# =====================================================

st.divider()

if st.button(
    "Evaluate Answer",
    type="primary",
    use_container_width=True
):

    if not answer_text.strip():

        st.warning(
            "Please enter or record an answer first."
        )

    else:

        # Clear previous result

        st.session_state.last_viva_result = None
        st.session_state.viva_coach_result = None

        with st.spinner("Evaluating your answer..."):

            try:

                # -------------------------------------
                # ANSWER EVALUATION
                # -------------------------------------

                raw_eval = evaluate_answer(
                    question,
                    answer_text,
                    reference_answer,
                    key_points=key_points,
                )

                if not isinstance(raw_eval, dict):

                    raise ValueError(
                        "Evaluator did not return a valid dictionary."
                    )

                if raw_eval.get("evaluation_status") == "error":

                    raise ValueError(
                        raw_eval.get("feedback")
                        or "Answer evaluation could not be completed."
                    )

                # -------------------------------------
                # EXTRACT SCORE & BREAKDOWN
                # -------------------------------------

                score = extract_score(raw_eval)

                covered = extract_list(
                    raw_eval,
                    "matched_key_points",
                    "covered_points"
                )

                partial = extract_list(
                    raw_eval,
                    "partial_key_points",
                    "partial_points"
                )

                missing = extract_list(
                    raw_eval,
                    "missing_key_points",
                    "missing_points"
                )

                contradictions = (
                    extract_list(raw_eval, "contradictions", "incorrect_key_points")
                    or extract_list(raw_eval, "incorrect_claims", "incorrect_key_points")
                )

                submission_key = (
                    re.sub(r"\W+", "", question.lower()),
                    re.sub(r"\s+", " ", answer_text.strip().lower()),
                )
                already_saved = submission_key in st.session_state.viva_saved_submissions

                # -------------------------------------
                # SAVE TO DATABASE (ONCE PER SUBMISSION)
                # -------------------------------------

                attempt_id = None
                if not already_saved:
                    attempt_id = save_attempt(
                        topic=topic,
                        question=question,
                        score=score,
                        student_id=student_id,
                        answer_text=answer_text,
                        reference_answer=reference_answer,
                        difficulty=question_difficulty,
                        covered_points=covered,
                        missed_points=missing,
                        session_id=st.session_state.viva_session_id or None,
                    )
                    st.session_state.viva_saved_submissions.add(submission_key)
                    st.session_state.viva_answered_indices.add(selected_index)
                    record_difficulty(score)

                # -------------------------------------
                # STORE RESULT
                # -------------------------------------

                st.session_state.last_viva_result = {

                    "question": question,

                    "student_answer": answer_text,

                    "reference_answer": reference_answer,

                    "source_page": source_page,

                    "score": score,

                    "evaluation": raw_eval,

                    "covered_points": covered,

                    "partial_points": partial,

                    "missing_points": missing,

                    "contradictions": contradictions,

                    "difficulty": question_difficulty,

                    "topic": topic,

                    "attempt_id": attempt_id,

                }

                if already_saved:
                    st.info(
                        "This answer was already evaluated and saved. "
                        "Edit your answer or move to the next question."
                    )
                else:
                    st.success(
                        "Answer evaluated and saved successfully!"
                    )

            except Exception as exc:

                st.session_state.last_viva_result = None

                st.error(
                    f"Evaluation failed: {exc}"
                )


# =====================================================
# 4. EVALUATION RESULT
# =====================================================

result = st.session_state.last_viva_result

if result:

    st.divider()

    st.subheader("📊 Evaluation Result")

    score = result["score"]
    eval_label = str(result["evaluation"].get("result") or "").strip()
    eval_method = str(result["evaluation"].get("evaluation_method") or "").strip()

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Score",
        f"{score:.1f}/10"
    )

    col2.metric(
        "Rating",
        eval_label or ("Strong" if score >= 8.0 else "Partial" if score >= 5.0 else "Needs Work")
    )

    col3.metric(
        "Question Difficulty",
        result["difficulty"]
    )

    # -------------------------------------
    # PERFORMANCE MESSAGE
    # -------------------------------------

    if score >= 8.0:

        st.success(
            "Strong response! You explained the core concepts accurately."
        )

    elif score >= 5.0:

        st.info(
            "Partially correct. Review the missing or partially covered points below."
        )

    else:

        st.warning(
            "Needs more practice. Review the reference answer and key points."
        )

    # -------------------------------------
    # FEEDBACK
    # -------------------------------------

    st.markdown("### Feedback")

    feedback = result["evaluation"].get(
        "feedback",
        "Review your covered and missing points."
    )

    st.write(feedback)
    if eval_method:
        st.caption(f"Evaluation method: {eval_method}")

    # -------------------------------------
    # COVERED, PARTIAL AND MISSING POINTS
    # -------------------------------------

    partial_points = result.get("partial_points") or []
    contradictions = (
        result.get("contradictions")
        or result["evaluation"].get("contradictions")
        or result["evaluation"].get("incorrect_key_points")
        or result["evaluation"].get("incorrect_claims")
        or []
    )

    col_ok, col_missing = st.columns(2)

    with col_ok:

        st.markdown("### ✅ Covered Points")

        if result["covered_points"]:

            for point in result["covered_points"]:
                st.markdown(f"- {point}")

        else:

            st.caption("No key points fully covered.")

    with col_missing:

        st.markdown("### ❌ Missing Points")

        if result["missing_points"]:

            for point in result["missing_points"]:
                st.markdown(f"- {point}")

        elif result["covered_points"] and not partial_points and not contradictions:

            st.caption("All key points covered.")

        elif partial_points:

            st.caption("No completely missing points, but some points are only partially covered.")

        else:

            st.caption("No key points covered accurately.")

    if partial_points:

        st.markdown("### 🟨 Partially Covered Points")

        for point in partial_points:
            st.markdown(f"- {point}")

    # -------------------------------------
    # POTENTIAL INACCURACIES
    # -------------------------------------

    if contradictions:

        st.markdown("### ⚠️ Potential Inaccuracies")

        for item in contradictions:
            st.markdown(f"- {item}")

    # -------------------------------------
    # REFERENCE ANSWER
    # -------------------------------------

    with st.expander("📖 View Reference Answer"):

        for point in format_reference_points(result["reference_answer"]):
            st.markdown(f"- {point}")

        if result.get("source_page"):
            st.caption(f"Source: Page {result['source_page']}")

    # =================================================
    # 5. AI VIVA COACH
    # =================================================

    st.divider()

    st.subheader("🤖 AI Viva Coach")

    enable_coach = st.checkbox(
        "Enable follow-up coaching",
        value=st.session_state.viva_use_ai_coach
    )

    st.session_state.viva_use_ai_coach = enable_coach

    if enable_coach:

        if st.button("Generate Follow-up & Feedback"):

            with st.spinner("Generating follow-up..."):

                try:

                    model = (
                        st.session_state.get("ollama_model")
                        or get_default_model()
                    )

                    coach_result = llm_coach(

                        question=result["question"],

                        student_answer=result["student_answer"],

                        reference_answer=result["reference_answer"],

                        score=result["score"],

                        missing_points=result["missing_points"],

                        model=model

                    )

                    st.session_state.viva_coach_result = coach_result

                except Exception as exc:

                    st.error(
                        f"AI Coach unavailable: {exc}"
                    )

        coach = st.session_state.viva_coach_result

        if isinstance(coach, dict):

            coach_feedback = str(coach.get("feedback") or "").strip()

            if coach_feedback.startswith("Ollama is unavailable"):

                st.warning(coach_feedback)

            elif coach_feedback:

                st.markdown("### Coach Feedback")

                st.write(coach_feedback)

            if coach.get("follow_up"):

                st.markdown("### Follow-up Question")

                st.info(coach["follow_up"])

                if coach.get("follow_up_answer"):

                    with st.expander("View Suggested Answer"):

                        st.write(
                            coach["follow_up_answer"]
                        )

    # =================================================
    # 6. NEXT QUESTION
    # =================================================

    st.divider()

    st.caption(
        f"Recommended Next Difficulty: "
        f"**{st.session_state.question_difficulty}**"
    )

    if len(st.session_state.viva_answered_indices) >= total_questions:
        st.success(
            f"🎉 You have completed all {total_questions} question(s) in this session!"
        )
        nav_col1, nav_col2 = st.columns(2)
        with nav_col1:
            safe_page_link("pages/performance.py", label="📊 View Performance Analytics")
        with nav_col2:
            safe_page_link("pages/lab_analyzer.py", label="📚 Generate More Questions")

    if total_questions > 1:
        next_label = (
            "Next Unanswered Question ➜"
            if len(st.session_state.viva_answered_indices) < total_questions
            else "Next Question ➜"
        )
        if st.button(
            next_label,
            use_container_width=True
        ):
            next_idx = choose_next_question_index(
                valid_entries,
                selected_index,
                st.session_state.viva_answered_indices,
                st.session_state.question_difficulty,
            )
            st.session_state.viva_pending_index = next_idx
            st.session_state.viva_pending_clear = True
            st.rerun()
    else:
        if st.button(
            "Practise Again",
            use_container_width=True
        ):
            st.session_state.viva_pending_clear = True
            st.rerun()