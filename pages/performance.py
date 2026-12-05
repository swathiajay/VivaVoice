import math

import pandas as pd
import plotly.express as px
import streamlit as st

from modules.database import get_all_attempts

st.set_page_config(
    page_title="Performance Analytics | VivaVoice",
    page_icon="📊",
    layout="wide",
)

# --- 1. Authentication ---

student = st.session_state.get("student") or {}
student_id = str(student.get("student_id") or student.get("id") or "").strip()
student_name = str(student.get("full_name") or student.get("name") or "Student").strip()

if not st.session_state.get("authenticated") or not student_id:
    st.error("Please log in to access Performance Analytics.")
    st.stop()


# --- 2. Helpers ---

def to_score(value, default: float = 0.0) -> float:
    try:
        num = float(value)
        if math.isfinite(num):
            return max(0.0, min(10.0, num))
        return default
    except (TypeError, ValueError):
        return default


def classify_score(score: float) -> tuple[str, str]:
    """Return (plain_label, badge_label) on a 0-10 scale."""
    val = to_score(score)
    if val >= 8.0:
        return "Strong", "🟢 Strong"
    if val >= 5.0:
        return "Improving", "🟡 Improving"
    return "Needs Practice", "🔴 Needs Practice"


def load_analytics_df(sid: str) -> pd.DataFrame:
    required = ["topic", "question", "score", "date"]
    try:
        rows = get_all_attempts(student_id=sid) or []
    except TypeError:
        st.error("`get_all_attempts()` must accept `student_id` to filter student records.")
        st.stop()
    except Exception as exc:
        st.error(f"Could not retrieve performance data: {exc}")
        st.stop()

    if not rows:
        return pd.DataFrame(columns=required)

    frame = pd.DataFrame(rows)
    missing = [col for col in required if col not in frame.columns]
    if missing:
        st.error("Missing required columns: " + ", ".join(missing))
        st.stop()

    frame["topic"] = (
        frame["topic"].fillna("General").astype(str).str.strip().replace("", "General")
    )
    frame["question"] = frame["question"].fillna("Not available").astype(str)
    frame["score"] = pd.to_numeric(frame["score"], errors="coerce")
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")

    frame = frame.dropna(subset=["score"])
    frame = frame[frame["score"].between(0, 10)].copy()
    return frame


# --- 3. Load Data ---

df = load_analytics_df(student_id)

st.title("📊 Performance Analytics")
st.write("Review your score distribution, topic-level mastery, and attempt history.")
st.caption(f"Student: **{student_name}** · ID: `{student_id}`")
st.divider()

if df.empty:
    st.info(
        "No valid practice attempts found yet. Complete questions in the Viva Examiner "
        "to unlock your analytics."
    )
    st.page_link("pages/viva_examiner.py", label="Start Viva Practice", icon="🎓")
    st.stop()


# --- 4. Overall Metrics & Readiness ---

total_attempts = len(df)
avg_score = to_score(df["score"].mean())
high_score = to_score(df["score"].max())
low_score = to_score(df["score"].min())
topic_count = int(df["topic"].nunique())
readiness_pct = round(avg_score * 10, 1)

st.subheader("📈 Overall Performance")
c1, c2, c3, c4 = st.columns(4)
c1.metric("Average Score", f"{avg_score:.1f}/10")
c2.metric("Total Attempts", total_attempts)
c3.metric("Highest Score", f"{high_score:.1f}/10")
c4.metric("Topics Practised", topic_count)

st.progress(
    min(max(readiness_pct / 100.0, 0.0), 1.0),
    text=f"Practice score indicator: {readiness_pct:.1f}% (Lowest: {low_score:.1f}/10)",
)
st.caption("Practice indicator reflects your average attempt score and is for self-study guidance.")
st.divider()


# --- 5. Score Distribution ---

st.subheader("📊 Score Distribution")
hist_fig = px.histogram(
    df,
    x="score",
    nbins=10,
    title="Distribution of Viva Scores",
    labels={"score": "Score (out of 10)", "count": "Attempts"},
)
hist_fig.update_layout(
    template="plotly_white",
    xaxis=dict(range=[0, 10]),
    yaxis_title="Attempts",
)
st.plotly_chart(hist_fig, use_container_width=True)
st.divider()


# --- 6. Topic-wise Performance ---

st.subheader("📚 Topic-wise Performance")

topic_df = (
    df.groupby("topic", as_index=False)
    .agg(
        average_score=("score", "mean"),
        attempts=("score", "count"),
        highest_score=("score", "max"),
    )
)
topic_df["average_score"] = topic_df["average_score"].round(1)
topic_df["highest_score"] = topic_df["highest_score"].round(1)
topic_df["Performance (%)"] = (topic_df["average_score"] * 10).round(1)
topic_df["Status"] = topic_df["average_score"].apply(lambda s: classify_score(s)[0])
topic_df = topic_df.sort_values("average_score", ascending=False)

bar_fig = px.bar(
    topic_df,
    x="topic",
    y="average_score",
    color="Status",
    text="average_score",
    title="Average Score by Topic",
    labels={
        "topic": "Topic",
        "average_score": "Average Score (/10)",
        "Status": "Status",
    },
)
bar_fig.update_layout(template="plotly_white", yaxis=dict(range=[0, 10]))
st.plotly_chart(bar_fig, use_container_width=True)

st.dataframe(
    topic_df[["topic", "average_score", "Performance (%)", "attempts", "highest_score", "Status"]],
    use_container_width=True,
    hide_index=True,
)
st.divider()


# --- 7. Score History ---

st.subheader("📅 Score History")
history_df = df.dropna(subset=["date"]).sort_values("date")

if not history_df.empty:
    line_fig = px.line(
        history_df,
        x="date",
        y="score",
        color="topic",
        markers=True,
        title="Scores Over Time",
        labels={"date": "Date", "score": "Score (/10)", "topic": "Topic"},
    )
    line_fig.update_layout(template="plotly_white", yaxis=dict(range=[0, 10]))
    st.plotly_chart(line_fig, use_container_width=True)
else:
    st.info("No dated attempts available to plot score history.")
st.divider()


# --- 8. Strengths, Focus Areas & Recommendation ---

st.subheader("🎯 Topic Breakdown & Next Steps")

strong_df = topic_df[topic_df["average_score"] >= 8.0]
improving_df = topic_df[
    (topic_df["average_score"] >= 5.0) & (topic_df["average_score"] < 8.0)
]
weak_df = topic_df[topic_df["average_score"] < 5.0]

col_s, col_i, col_w = st.columns(3)

with col_s:
    st.markdown("**🟢 Strong (≥ 8.0)**")
    if not strong_df.empty:
        for _, row in strong_df.iterrows():
            st.success(f"{row['topic']} — {row['average_score']:.1f}/10")
    else:
        st.caption("None yet.")

with col_i:
    st.markdown("**🟡 Improving (5.0–7.9)**")
    if not improving_df.empty:
        for _, row in improving_df.iterrows():
            st.info(f"{row['topic']} — {row['average_score']:.1f}/10")
    else:
        st.caption("None in this range.")

with col_w:
    st.markdown("**🔴 Needs Practice (< 5.0)**")
    if not weak_df.empty:
        for _, row in weak_df.iterrows():
            st.warning(f"{row['topic']} — {row['average_score']:.1f}/10")
    else:
        st.caption("No weak topics right now.")

if not weak_df.empty:
    target = weak_df.sort_values("average_score", ascending=True).iloc[0]
    st.warning(
        f"**Revision Priority:** Start with **{target['topic']}** "
        f"(current average: {target['average_score']:.1f}/10)."
    )
elif not improving_df.empty:
    target = improving_df.sort_values("average_score", ascending=True).iloc[0]
    st.info(
        f"**Revision Priority:** Reinforce **{target['topic']}** "
        f"(current average: {target['average_score']:.1f}/10) to reach Strong."
    )
else:
    st.success("All practised topics are in the Strong range. Keep reviewing to retain mastery.")

st.divider()


# --- 9. Recent Attempts & CSV Export ---

st.subheader("📝 Recent Attempts")

recent = (
    df.sort_values("date", ascending=False, na_position="last")
    .head(10)
    .copy()
)
recent["Badge"] = recent["score"].apply(lambda s: classify_score(s)[1])
recent["Score"] = recent["score"].map(lambda s: f"{s:.1f}/10")
recent["date"] = recent["date"].dt.strftime("%d-%m-%Y %H:%M").fillna("—")

st.dataframe(
    recent[["topic", "question", "Score", "Badge", "date"]],
    use_container_width=True,
    hide_index=True,
)

export_df = df.copy()
export_df.insert(0, "Student Name", student_name)
export_df.insert(1, "Student ID", student_id)
export_df["Status"] = export_df["score"].apply(lambda s: classify_score(s)[0])
export_df["date"] = export_df["date"].dt.strftime("%d-%m-%Y %H:%M").fillna("")

safe_id = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in student_id)

st.download_button(
    label="⬇️ Download Performance Report (CSV)",
    data=export_df.to_csv(index=False).encode("utf-8-sig"),
    file_name=f"vivavoice_performance_{safe_id}.csv",
    mime="text/csv",
    use_container_width=True,
)