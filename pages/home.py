import streamlit as st
import csv
import io
import html
from datetime import datetime

from modules.database import (
    get_overall_statistics,
    get_recent_attempts,
    get_weak_topics
)

# =====================================================
# 1. PAGE CONFIGURATION
# =====================================================

st.set_page_config(
    page_title="VivaVoice | Home",
    page_icon="🎓",
    layout="wide"
)

# =====================================================
# 2. STUDENT AUTHENTICATION
# =====================================================

student = st.session_state.get("student") or {}

student_id = student.get("student_id")
full_name = str(student.get("full_name") or "Student").strip()

if not st.session_state.get("authenticated") or not student_id:
    st.error("Please log in to access your dashboard.")
    st.stop()

first_name = full_name.split()[0]

# =====================================================
# 3. SETTINGS
# =====================================================

WEAK_THRESHOLD = 5.0
STRONG_THRESHOLD = 7.5

# =====================================================
# 4. HELPER FUNCTIONS
# =====================================================

def to_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def get_status(score):
    if score >= STRONG_THRESHOLD:
        return "🟢 Strong"
    elif score >= WEAK_THRESHOLD:
        return "🟡 Improving"
    return "🔴 Needs Practice"


def get_greeting():
    hour = datetime.now().hour

    if hour < 12:
        return "Good morning"

    elif hour < 17:
        return "Good afternoon"

    return "Good evening"


# =====================================================
# 5. LOAD STUDENT DATA
# =====================================================

try:
    stats = get_overall_statistics(student_id) or {}

    weak_topics = get_weak_topics(
        threshold=WEAK_THRESHOLD,
        student_id=student_id
    ) or []

    recent_attempts = get_recent_attempts(
        5,
        student_id
    ) or []

    data_loaded = True

except Exception as error:
    st.error(f"Unable to load dashboard data: {error}")

    stats = {}
    weak_topics = []
    recent_attempts = []

    data_loaded = False


total_attempts = int(
    to_float(stats.get("total_attempts", 0))
)

average_score = to_float(
    stats.get("average_score", 0)
)

highest_score = to_float(
    stats.get("highest_score", 0)
)

total_topics = int(
    to_float(stats.get("total_topics", 0))
)

is_new = total_attempts == 0

weak_topics = weak_topics[:3]

# =====================================================
# 6. CUSTOM STYLE
# =====================================================

st.markdown(
    """
    <style>

    .hero {
        background: #13294b;
        padding: 30px;
        border-radius: 15px;
        color: white;
        margin-bottom: 25px;
    }

    .hero h1 {
        color: white;
        font-size: 32px;
        margin-bottom: 10px;
    }

    .hero p {
        color: #d5e0f2;
        font-size: 16px;
    }

    .section-title {
        font-size: 22px;
        font-weight: 600;
        margin-top: 25px;
        margin-bottom: 15px;
    }

    </style>
    """,
    unsafe_allow_html=True
)

# =====================================================
# 7. WELCOME SECTION
# =====================================================

greeting = get_greeting()

st.markdown(
    f"""
    <div class="hero">
        <h1>{greeting}, {html.escape(first_name)}! 👋</h1>
        <p>
            Welcome to VivaVoice.
            Practise your viva questions, improve your answers
            and track your learning progress.
        </p>
    </div>
    """,
    unsafe_allow_html=True
)

# =====================================================
# 8. QUICK NAVIGATION
# =====================================================

st.subheader("Quick Access")

col1, col2, col3, col4 = st.columns(4)

with col1:
    st.page_link(
        "pages/lab_analyzer.py",
        label="📚 Lab Analyzer"
    )

with col2:
    st.page_link(
        "pages/viva_examiner.py",
        label="🎓 Viva Examiner"
    )

with col3:
    st.page_link(
        "pages/code_practice.py",
        label="💻 Code Practice"
    )

with col4:
    st.page_link(
        "pages/performance.py",
        label="📊 Performance"
    )

# =====================================================
# 9. PERFORMANCE DASHBOARD
# =====================================================

st.markdown(
    '<div class="section-title">Your Performance</div>',
    unsafe_allow_html=True
)

if data_loaded:

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Questions Practised",
        total_attempts
    )

    col2.metric(
        "Average Score",
        f"{average_score:.1f}/10"
    )

    col3.metric(
        "Highest Score",
        f"{highest_score:.1f}/10"
    )

    col4.metric(
        "Topics Covered",
        total_topics
    )

    st.progress(
        max(0.0, min(average_score / 10, 1.0)),
        text=f"Overall Performance: {get_status(average_score)}"
    )

    if is_new:
        st.info(
            "Start your first viva practice to see your performance here."
        )

else:
    st.warning("Performance data is currently unavailable.")

# =====================================================
# 10. WEAK TOPICS
# =====================================================

st.markdown(
    '<div class="section-title">Topics to Improve</div>',
    unsafe_allow_html=True
)

if data_loaded and weak_topics:

    for item in weak_topics:

        topic = item.get("topic", "Unknown Topic")

        score = to_float(
            item.get("average_score", 0)
        )

        attempts = int(
            to_float(item.get("total_attempts", 0))
        )

        with st.container(border=True):

            col1, col2 = st.columns([3, 1])

            with col1:
                st.markdown(f"**{topic}**")

                st.progress(
                    max(0.0, min(score / 10, 1.0))
                )

            with col2:
                st.metric(
                    "Average Score",
                    f"{score:.1f}/10"
                )

            st.caption(
                f"{attempts} practice attempt(s)"
            )

    st.page_link(
        "pages/viva_examiner.py",
        label="Practise Viva Questions →"
    )

elif data_loaded and not is_new:

    st.success(
        "Great! No topics currently fall below the practice threshold."
    )

elif data_loaded:

    st.info(
        "Your weak topics will appear here after you complete practice."
    )

# =====================================================
# 11. RECENT PRACTICE
# =====================================================

st.markdown(
    '<div class="section-title">Recent Practice</div>',
    unsafe_allow_html=True
)

if data_loaded and recent_attempts:

    rows = []

    for item in recent_attempts:

        score = to_float(item.get("score", 0))

        rows.append({
            "Topic": item.get("topic", "Unknown"),
            "Score": f"{score:.1f}/10",
            "Status": get_status(score),
            "Date": str(item.get("date", "-"))[:10]
        })

    st.dataframe(
        rows,
        hide_index=True,
        width="stretch"
    )

elif data_loaded:

    st.info(
        "No practice history available. Start your first viva session!"
    )

# =====================================================
# 12. DOWNLOAD PROGRESS REPORT
# =====================================================

st.markdown(
    '<div class="section-title">Download Progress Report</div>',
    unsafe_allow_html=True
)

if data_loaded and recent_attempts:

    buffer = io.StringIO()

    writer = csv.writer(buffer)

    writer.writerow(["VivaVoice Student Report"])
    writer.writerow(["Student Name", full_name])
    writer.writerow(["Student ID", student_id])
    writer.writerow(["Total Attempts", total_attempts])
    writer.writerow(["Average Score", f"{average_score:.1f}/10"])
    writer.writerow(["Highest Score", f"{highest_score:.1f}/10"])

    writer.writerow([])

    writer.writerow([
        "Topic",
        "Score",
        "Date"
    ])

    for item in recent_attempts:

        writer.writerow([
            item.get("topic", "Unknown"),
            to_float(item.get("score", 0)),
            str(item.get("date", "-"))[:10]
        ])

    st.download_button(
        label="⬇️ Download My Report",
        data=buffer.getvalue().encode("utf-8-sig"),
        file_name=f"VivaVoice_Report_{student_id}.csv",
        mime="text/csv"
    )

else:

    st.caption(
        "Your report will be available after your first practice attempt."
    )

# =====================================================
# 13. FOOTER
# =====================================================

st.divider()

st.caption(
    "VivaVoice | AI-Powered Viva Practice Assistant"
)

st.caption(
    "Practise • Evaluate • Improve"
)