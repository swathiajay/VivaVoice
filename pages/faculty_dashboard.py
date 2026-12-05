import streamlit as st
import pandas as pd
import plotly.express as px

from modules.database import get_all_attempts


# ==========================================
# 1. PAGE HEADER
# ==========================================

st.title("👩‍🏫 Faculty Dashboard")

st.write(
    """
    Monitor viva practice performance, review
    examination records and analyse topic-wise results.
    """
)

st.divider()


# ==========================================
# 2. RETRIEVE DATABASE RECORDS
# ==========================================

try:
    attempts = get_all_attempts()

except Exception as error:
    st.error(f"Unable to retrieve records: {error}")
    st.stop()


if not attempts:
    st.info(
        """
        No viva attempts have been recorded yet.

        Once students complete their viva practice,
        their performance records will appear here.
        """
    )
    st.stop()


# ==========================================
# 3. PREPARE DATA
# ==========================================

df = pd.DataFrame(attempts)

required_columns = ["topic", "question", "score", "date"]

missing_columns = [
    column for column in required_columns
    if column not in df.columns
]

if missing_columns:
    st.error(
        f"Database records are missing these columns: "
        f"{', '.join(missing_columns)}"
    )
    st.stop()


df["score"] = pd.to_numeric(
    df["score"],
    errors="coerce"
)

df["date"] = pd.to_datetime(
    df["date"],
    errors="coerce"
)

df["topic"] = (
    df["topic"]
    .astype("string")
    .str.strip()
)

df = df.dropna(
    subset=["score", "topic"]
)

df = df[
    (df["score"] >= 0) &
    (df["score"] <= 10) &
    (df["topic"] != "")
].copy()

if df.empty:
    st.warning("No valid viva records are available.")
    st.stop()


# ==========================================
# 4. OVERALL PERFORMANCE
# ==========================================

st.header("📊 Overall Performance")

total_attempts = len(df)

average_score = df["score"].mean()

highest_score = df["score"].max()

lowest_score = df["score"].min()

col1, col2, col3, col4 = st.columns(4)

with col1:
    st.metric(
        "Total Attempts",
        total_attempts
    )

with col2:
    st.metric(
        "Average Score",
        f"{average_score:.1f}/10"
    )

with col3:
    st.metric(
        "Highest Score",
        f"{highest_score:.1f}/10"
    )

with col4:
    st.metric(
        "Lowest Score",
        f"{lowest_score:.1f}/10"
    )


st.divider()


# ==========================================
# 5. SCORE DISTRIBUTION
# ==========================================

st.header("📈 Score Distribution")

fig_distribution = px.histogram(
    df,
    x="score",
    nbins=10,
    title="Distribution of Viva Examination Scores",
    labels={
        "score": "Score (out of 10)",
        "count": "Number of Attempts"
    }
)

fig_distribution.update_layout(
    template="plotly_white",
    xaxis=dict(range=[0, 10]),
    yaxis_title="Number of Attempts"
)

st.plotly_chart(
    fig_distribution,
    use_container_width=True
)


st.divider()


# ==========================================
# 6. TOPIC-WISE PERFORMANCE
# ==========================================

st.header("📚 Topic-wise Performance")

topic_summary = (
    df.groupby("topic")
    .agg(
        Average_Score=("score", "mean"),
        Total_Attempts=("score", "count"),
        Highest_Score=("score", "max"),
        Lowest_Score=("score", "min")
    )
    .reset_index()
)

topic_summary["Average_Score"] = (
    topic_summary["Average_Score"].round(2)
)

topic_summary["Performance_Status"] = (
    topic_summary["Average_Score"].apply(
        lambda score:
            "Strong" if score >= 7.5
            else "Needs Practice" if score >= 5
            else "Weak"
    )
)

# Display lowest-performing topics first

topic_summary = topic_summary.sort_values(
    "Average_Score"
)


fig_topics = px.bar(
    topic_summary,
    x="topic",
    y="Average_Score",
    color="Performance_Status",
    text="Average_Score",
    title="Average Performance by Topic",
    labels={
        "topic": "Topic",
        "Average_Score": "Average Score"
    }
)

fig_topics.update_layout(
    template="plotly_white",
    yaxis=dict(range=[0, 10])
)

st.plotly_chart(
    fig_topics,
    use_container_width=True
)


st.subheader("Topic Performance Summary")

st.dataframe(
    topic_summary,
    use_container_width=True,
    hide_index=True
)


st.divider()


# ==========================================
# 7. FILTER VIVA RECORDS
# ==========================================

st.header("🔎 Filter Viva Records")

available_topics = sorted(
    df["topic"].unique().tolist()
)

selected_topic = st.selectbox(
    "Select a topic",
    ["All Topics"] + available_topics
)

if selected_topic == "All Topics":
    filtered_df = df.copy()

else:
    filtered_df = df[
        df["topic"] == selected_topic
    ].copy()


st.write(
    f"**Records Found:** {len(filtered_df)}"
)


# ==========================================
# 8. VIVA ATTEMPT RECORDS
# ==========================================

st.subheader("📝 Viva Examination Records")

display_columns = [
    column for column in
    ["id", "topic", "question", "score", "date"]
    if column in filtered_df.columns
]

st.dataframe(
    filtered_df[display_columns],
    use_container_width=True,
    hide_index=True
)


st.divider()


# ==========================================
# 9. PERFORMANCE HISTORY
# ==========================================

st.header("📅 Performance History")

history_df = (
    filtered_df
    .dropna(subset=["date"])
    .sort_values("date")
)

if not history_df.empty:

    if selected_topic == "All Topics":

        fig_history = px.line(
            history_df,
            x="date",
            y="score",
            color="topic",
            markers=True,
            title="Viva Attempt Score History by Topic",
            labels={
                "date": "Attempt Date",
                "score": "Score (out of 10)",
                "topic": "Topic"
            }
        )

    else:

        fig_history = px.line(
            history_df,
            x="date",
            y="score",
            markers=True,
            title=f"Performance History: {selected_topic}",
            labels={
                "date": "Attempt Date",
                "score": "Score (out of 10)"
            }
        )

    fig_history.update_layout(
        template="plotly_white",
        yaxis=dict(range=[0, 10])
    )

    st.plotly_chart(
        fig_history,
        use_container_width=True
    )

else:

    st.info(
        "No valid dates available for the selected records."
    )


st.divider()


# ==========================================
# 10. FACULTY INSIGHTS
# ==========================================

st.header("💡 Faculty Insights")

weak_topics = topic_summary[
    topic_summary["Performance_Status"] == "Weak"
]

practice_topics = topic_summary[
    topic_summary["Performance_Status"] == "Needs Practice"
]

strong_topics = topic_summary[
    topic_summary["Performance_Status"] == "Strong"
]


col1, col2, col3 = st.columns(3)

with col1:
    st.metric(
        "Strong Topics",
        len(strong_topics)
    )

with col2:
    st.metric(
        "Topics Needing Practice",
        len(practice_topics)
    )

with col3:
    st.metric(
        "Weak Topics",
        len(weak_topics)
    )


# Weak topics

if not weak_topics.empty:

    st.error(
        "🔴 The following topics require immediate attention:"
    )

    for _, row in weak_topics.iterrows():

        st.write(
            f"**{row['topic']}** — "
            f"{row['Average_Score']:.1f}/10"
        )


# Topics needing practice

if not practice_topics.empty:

    st.warning(
        "🟡 The following topics need additional practice:"
    )

    for _, row in practice_topics.iterrows():

        st.write(
            f"**{row['topic']}** — "
            f"{row['Average_Score']:.1f}/10"
        )


# Strong topics

if not strong_topics.empty:

    st.success(
        f"🟢 {len(strong_topics)} topic(s) "
        "have strong average performance."
    )


if weak_topics.empty and practice_topics.empty:

    st.success(
        "All recorded topics have an average score of 7.5 or above."
    )


st.divider()


# ==========================================
# 11. DOWNLOAD FACULTY REPORT
# ==========================================

st.header("📥 Download Faculty Report")

csv_data = filtered_df.to_csv(
    index=False
).encode("utf-8-sig")

st.download_button(
    label="⬇️ Download Viva Records (CSV)",
    data=csv_data,
    file_name="vivavoice_faculty_report.csv",
    mime="text/csv",
    use_container_width=True
)


# ==========================================
# 12. FOOTER
# ==========================================

st.divider()

st.caption(
    "VivaVoice | Faculty Monitoring • Performance Analysis"
)