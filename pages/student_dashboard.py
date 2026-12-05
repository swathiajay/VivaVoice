import pandas as pd
import plotly.express as px
import streamlit as st

from modules.database import get_all_attempts
from modules.weak_topic_detector import analyze_topic_performance

st.set_page_config(
    page_title="Student Dashboard | VivaVoice",
    page_icon="🎓",
    layout="wide",
)

# --- 1. Authentication ---

student = st.session_state.get("student") or {}
student_id = str(student.get("student_id") or student.get("id") or "").strip()
student_name = str(student.get("full_name") or student.get("name") or "Student").strip()

if not st.session_state.get("authenticated") or not student_id:
    st.error("Please log in to access your Student Dashboard.")
    st.stop()


# --- 2. Helpers ---

def to_score(value, default: float = 0.0) -> float:
    try:
        num = float(value)
        if pd.isna(num):
            return default
        return max(0.0, min(10.0, num))
    except (TypeError, ValueError):
        return default


def badge_for_score(score: float) -> str:
    val = to_score(score)
    if val >= 8.0:
        return "🟢 Strong"
    if val >= 5.0:
        return "🟡 Improving"
    return "🔴 Needs Work"


def load_student_attempts(sid: str) -> pd.DataFrame:
    cols = ["topic", "question", "score", "date"]
    try:
        rows = get_all_attempts(student_id=sid) or []
    except TypeError:
        st.error(
            "`get_all_attempts()` must accept `student_id` to isolate student records."
        )
        st.stop()
    except Exception as exc:
        st.error(f"Could not load practice attempts: {exc}")
        st.stop()

    if not rows:
        return pd.DataFrame(columns=cols)

    frame = pd.DataFrame(rows)
    for col in cols:
        if col not in frame.columns:
            frame[col] = None

    frame["topic"] = (
        frame["topic"].fillna("General").astype(str).str.strip().replace("", "General")
    )
    frame["question"] = frame["question"].fillna("Not available").astype(str)
    frame["score"] = pd.to_numeric(frame["score"], errors="coerce")
    frame = frame.dropna(subset=["score"])
    frame = frame[frame["score"].between(0, 10)].copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    return frame


# --- 3. Load & Analyze Data ---

df = load_student_attempts(student_id)

topic_analysis: dict = {}
valid_records: list[dict] = []

if not df.empty:
    prep = df[["topic", "question", "score", "date"]].copy()
    prep["date"] = prep["date"].astype(str)
    valid_records = prep.to_dict(orient="records")
    try:
        topic_analysis = analyze_topic_performance(valid_records) or {}
    except Exception as exc:
        st.warning(f"Topic analysis unavailable: {exc}")
        topic_analysis = {}


# --- 4. Header & Profile ---

st.title("🎓 Student Dashboard")
st.write("Track your viva preparation, spot weak topics, and monitor your progress.")
st.divider()

st.subheader("👤 Student Profile")
p_col1, p_col2 = st.columns(2)
with p_col1:
    st.markdown(f"**Name:** {student_name}")
    st.markdown("**Programme:** B.Sc. Computer Science with AI")
with p_col2:
    st.markdown(f"**Student ID:** `{student_id}`")
    st.markdown("**Department:** Computer Science")

st.divider()

# --- 5. Learning Overview ---

st.subheader("📊 Learning Overview")

total_attempts = len(df)
avg_score = to_score(df["score"].mean()) if total_attempts else 0.0
best_score = to_score(df["score"].max()) if total_attempts else 0.0
topics_count = int(df["topic"].nunique()) if total_attempts else 0
readiness_pct = round(avg_score * 10, 1)

m1, m2, m3, m4 = st.columns(4)
m1.metric("Attempts", total_attempts)
m2.metric("Average Score", f"{avg_score:.1f}/10")
m3.metric("Viva Readiness", f"{readiness_pct:.1f}%")
m4.metric("Topics Practised", topics_count)

st.progress(min(max(readiness_pct / 100.0, 0.0), 1.0), text=f"Readiness: {readiness_pct:.1f}%")
st.caption(f"Highest Score: {best_score:.1f}/10")

if total_attempts == 0:
    st.info("No practice attempts recorded yet. Start a session below to build your history.")

st.divider()

# --- 6. Quick Practice Launch ---

st.subheader("📚 Start Lab Practice")
selected_subject = st.selectbox(
    "Laboratory Subject",
    [
        "Python Programming",
        "Machine Learning",
        "Data Science",
        "Database Management Systems",
    ],
)

if st.button("🚀 Open Lab Analyzer", type="primary", use_container_width=True):
    st.session_state["lab_subject"] = selected_subject
    st.switch_page("pages/lab_analyzer.py")

st.divider()

# --- 7. Progress Over Time ---

st.subheader("📈 Score Trend")
dated_df = df.dropna(subset=["date"]).copy() if not df.empty else pd.DataFrame()

if not dated_df.empty:
    dated_df["Session Date"] = dated_df["date"].dt.date
    trend_df = (
        dated_df.groupby("Session Date", as_index=False)["score"]
        .mean()
        .sort_values("Session Date")
    )
    trend_df["Score (%)"] = (trend_df["score"] * 10).round(1)

    trend_fig = px.line(
        trend_df,
        x="Session Date",
        y="Score (%)",
        markers=True,
        title="Daily Average Performance",
    )
    trend_fig.update_layout(
        yaxis_range=[0, 100],
        xaxis_title="Date",
        yaxis_title="Score (%)",
        template="plotly_white",
    )
    st.plotly_chart(trend_fig, use_container_width=True)
else:
    st.info("Your score trend chart will appear once dated attempts are available.")

st.divider()

# --- 8. Topic Breakdown ---

st.subheader("🗂️ Topic-wise Performance")
topic_details = topic_analysis.get("topic_details") or [] if valid_records else []

if topic_details:
    t_df = pd.DataFrame(topic_details)
    needed = {"topic", "average_score", "attempts", "status"}
    if needed.issubset(t_df.columns):
        t_df["average_score"] = pd.to_numeric(t_df["average_score"], errors="coerce")
        t_df = t_df.dropna(subset=["average_score"]).copy()
        t_df["Performance (%)"] = (t_df["average_score"] * 10).round(1)

        st.dataframe(
            t_df[["topic", "average_score", "Performance (%)", "attempts", "status"]],
            use_container_width=True,
            hide_index=True,
        )

        bar_fig = px.bar(
            t_df,
            x="topic",
            y="Performance (%)",
            color="status",
            text="Performance (%)",
            title="Performance by Topic",
        )
        bar_fig.update_layout(
            yaxis_range=[0, 100],
            xaxis_title="Topic",
            yaxis_title="Performance (%)",
            template="plotly_white",
        )
        st.plotly_chart(bar_fig, use_container_width=True)
    else:
        st.warning("Topic breakdown format was not recognized.")
else:
    st.info("Topic-level metrics will appear after you complete viva questions.")

st.divider()

# --- 9. Focus Areas, Strengths & Guidance ---

left_col, right_col = st.columns(2)

with left_col:
    st.subheader("⚠️ Needs Improvement")
    focus_topics = (
        (topic_analysis.get("weak_topics") or [])
        + (topic_analysis.get("practice_topics") or [])
    ) if valid_records else []

    if focus_topics:
        for item in focus_topics:
            t_name = str(item.get("topic") or "General")
            t_score = to_score(item.get("average_score"))
            t_status = str(item.get("status") or "Needs Practice")
            st.markdown(f"**{t_name}**")
            st.progress(min(max(t_score / 10.0, 0.0), 1.0))
            st.caption(f"Avg: {t_score:.1f}/10 · {t_status}")
    else:
        st.success("No weak topics flagged right now.")

with right_col:
    st.subheader("🏆 Strong Topics")
    strong_topics = (topic_analysis.get("strong_topics") or []) if valid_records else []

    if strong_topics:
        for item in strong_topics:
            t_name = str(item.get("topic") or "General")
            t_score = to_score(item.get("average_score"))
            st.success(f"{t_name} — {t_score:.1f}/10")
    else:
        st.info("Strong topics will show here as your scores improve.")

st.subheader("💡 Revision Tip")
if valid_records and topic_analysis.get("recommendation"):
    st.info(topic_analysis["recommendation"])
else:
    st.info("Complete a few questions to receive targeted revision advice.")

st.divider()

# --- 10. Recent Attempts & CSV Export ---

st.subheader("📝 Recent Attempts")
if not df.empty:
    recent = (
        df.sort_values(by="date", ascending=False, na_position="last")
        .head(10)
        .copy()
    )
    recent["Status"] = recent["score"].apply(badge_for_score)
    recent["date"] = recent["date"].dt.strftime("%d-%m-%Y %H:%M").fillna("—")

    st.dataframe(
        recent[["topic", "question", "score", "Status", "date"]],
        use_container_width=True,
        hide_index=True,
    )

    export_df = df.copy()
    export_df.insert(0, "Student Name", student_name)
    export_df.insert(1, "Student ID", student_id)
    export_df["date"] = export_df["date"].dt.strftime("%d-%m-%Y %H:%M").fillna("")

    st.download_button(
        label="⬇️ Download My Report (CSV)",
        data=export_df.to_csv(index=False).encode("utf-8-sig"),
        file_name=f"vivavoice_report_{student_id}.csv",
        mime="text/csv",
        use_container_width=True,
    )
else:
    st.info("Recent attempts and CSV export will unlock after your first viva submission.")

st.divider()
st.caption("VivaVoice | Learn • Practise • Improve")