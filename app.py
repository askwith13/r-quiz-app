"""R Quiz: a small Streamlit app that quizzes students from questions.csv.

Run:  streamlit run app.py
CSV columns: question, option_a..d, reaction_a..d (optional feedback), correct_answer (A-D, last)
Scores are saved to a Supabase database (see README.md); without it, to a local scores.csv.
"""
import hashlib
import random
from pathlib import Path

import pandas as pd
import streamlit as st

import scores

CSV_PATH = Path(__file__).with_name("questions.csv")
PASS_COMPLIMENT_ABOVE = 80  # percent; compliments are shown when the score is above this

COMPLIMENTS = [
    "Outstanding! You are officially fluent in R, and the pipe is jealous.",
    "Brilliant work! Your data frames would be proud to call you their owner.",
    "Superb! Even `NA` couldn't trip you up.",
    "Magnificent! You could teach this class. Please don't, though; I like my job.",
    "Top marks! Your code runs on the first try, and everyone knows that never happens.",
]
ENCOURAGEMENTS = [
    "Good effort! Review the answers below and try again. Everyone meets `NA` the hard way.",
    "Not bad! Every R expert once typed `x == NA` and wondered why nothing worked.",
    "Keep going! Read the answers below, then give it another go.",
]


@st.cache_data
def load_questions(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str).fillna("")
    required = ["question", "option_a", "option_b", "option_c", "option_d", "correct_answer"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"questions.csv is missing columns: {missing}")
    for L in "abcd":  # reaction columns are optional
        if f"reaction_{L}" not in df.columns:
            df[f"reaction_{L}"] = ""
    df["correct_answer"] = df["correct_answer"].str.strip().str.upper()
    bad = df[~df["correct_answer"].isin(list("ABCD"))]
    if len(bad):
        raise ValueError(f"Rows with an invalid correct_answer (must be A-D): {list(bad.index + 2)}")
    return df


def start_quiz(df: pd.DataFrame, shuffle: bool):
    order = list(range(len(df)))
    if shuffle:
        random.shuffle(order)
    st.session_state.order = order
    st.session_state.submitted = False
    st.session_state.quiz_id = st.session_state.get("quiz_id", 0) + 1
    st.session_state.started = True


@st.cache_data(ttl=60, show_spinner=False)
def _leaderboard(url: str, key: str, period: str):
    return scores.fetch_leaderboard((url, key), period=period, limit=10)


def show_leaderboard(cfg):
    """Top scorers of the week and the month (best attempt per player)."""
    st.subheader("🏆 Top scorers")
    if cfg is None:
        st.caption("The leaderboard appears once the app is connected to the Supabase database.")
        return
    tabs = st.tabs(["This week", "This month"])
    for tab, period in zip(tabs, ("week", "month")):
        with tab:
            data = _leaderboard(cfg[0], cfg[1], period)
            if data is None:
                st.caption("The leaderboard is unavailable right now.")
            elif not data:
                st.caption("No scores yet this " + period + ". Be the first!")
            else:
                medals = {1: "🥇", 2: "🥈", 3: "🥉"}
                table = pd.DataFrame([{
                    "Rank": medals.get(r["rank"], r["rank"]),
                    "Player": r["player_name"],
                    "Score": f"{r['score']}/{r['total']}",
                    "%": r["percent"],
                    "Date": r["achieved_on"],
                } for r in data])
                st.dataframe(table, hide_index=True, width="stretch")
    st.caption("Best attempt per player. Only quizzes taken with a name are listed.")


def main():
    cfg = scores.supabase_config(st.secrets)
    st.set_page_config(page_title="R Quiz", page_icon="📊", layout="centered")
    st.title("📊 R Quiz")
    st.caption("Funny wrong answers, serious learning. One answer per question.")

    try:
        df = load_questions(CSV_PATH)
    except Exception as exc:
        st.error(f"Could not load questions: {exc}")
        st.stop()

    if not st.session_state.get("started"):
        st.write(f"**{len(df)} questions.** Pick one answer for each, then press **Submit**.")
        name = st.text_input("Your name or nickname (shown on the leaderboard)", key="student_name", max_chars=40)
        st.caption("Your name, score and answers are saved. Leave the name empty to stay off the leaderboard; "
                   "use a nickname if you prefer not to show your real name.")
        shuffle = st.checkbox("Shuffle the question order", value=True)
        if st.button("Start quiz", type="primary"):
            st.session_state.player = (name or "").strip()  # widget state is dropped once it leaves the page
            start_quiz(df, shuffle)
            st.rerun()
        st.divider()
        show_leaderboard(cfg)
        return

    order = st.session_state.order
    quiz_id = st.session_state.quiz_id
    letters = ["A", "B", "C", "D"]

    if not st.session_state.submitted:
        with st.form("quiz_form"):
            for n, idx in enumerate(order, start=1):
                row = df.iloc[idx]
                options = {L: row[f"option_{L.lower()}"] for L in letters}
                st.markdown(f"**Q{n}. {row['question']}**")
                st.radio(
                    f"Answer for question {n}",
                    options=letters,
                    format_func=lambda L, o=options: f"{L}. {o[L]}",
                    index=None,
                    key=f"q_{quiz_id}_{idx}",
                    label_visibility="collapsed",
                )
                st.divider()
            submitted = st.form_submit_button("Submit answers", type="primary")
        if submitted:
            st.session_state.submitted = True
            st.rerun()
        return

    # ---- results ----
    score, review = 0, []
    for n, idx in enumerate(order, start=1):
        row = df.iloc[idx]
        chosen = st.session_state.get(f"q_{quiz_id}_{idx}")
        correct = row["correct_answer"]
        ok = chosen == correct
        score += ok
        review.append((n, row, chosen, correct, ok))

    total = len(order)
    pct = round(100 * score / total, 1)
    who = st.session_state.get("player", "").strip()

    # Save once per quiz attempt (Streamlit reruns the script on every click).
    if st.session_state.get("saved_quiz_id") != quiz_id:
        version = hashlib.md5(CSV_PATH.read_bytes()).hexdigest()[:8]
        answers = [st.session_state.get(f"q_{quiz_id}_{idx}") for idx in order]
        row_out = scores.make_row(who, score, total, answers, version)
        messages = []
        if cfg is not None:
            ok_db, msg = scores.save_supabase(row_out, cfg)
            if ok_db:
                _leaderboard.clear()  # so the new score shows up straight away
            else:
                messages.append(("warning", msg))
        else:  # no database configured (e.g. testing on your own computer)
            try:
                scores.save_local(row_out)
            except Exception as exc:
                messages.append(("warning", f"Could not save scores locally: {exc}"))
        st.session_state.save_messages = messages
        st.session_state.saved_quiz_id = quiz_id
        st.session_state.feedback_line = random.choice(
            COMPLIMENTS if pct > PASS_COMPLIMENT_ABOVE else ENCOURAGEMENTS)
        st.session_state.celebrate = pct > PASS_COMPLIMENT_ABOVE
        st.session_state.balloons_shown = False

    st.header(f"{who + ', your' if who else 'Your'} score: {score} / {total} ({pct}%)")
    st.progress(score / total)

    if st.session_state.celebrate:
        st.success(st.session_state.feedback_line)
        if not st.session_state.balloons_shown:
            st.balloons()
            st.session_state.balloons_shown = True
    else:
        st.info(st.session_state.feedback_line)
    for kind, msg in st.session_state.get("save_messages", []):
        getattr(st, kind)(msg)

    st.subheader("Review")
    for n, row, chosen, correct, ok in review:
        icon = "✅" if ok else "❌"
        with st.expander(f"{icon} Q{n}. {row['question']}", expanded=not ok):
            if chosen:
                st.markdown(f"**Your answer:** {chosen}. {row[f'option_{chosen.lower()}']}")
                if not ok and row[f"reaction_{chosen.lower()}"]:
                    st.markdown(f"😅 _{row[f'reaction_{chosen.lower()}']}_")
            else:
                st.markdown("**Your answer:** _(left blank)_")
            st.markdown(f"**Correct answer:** {correct}. {row[f'option_{correct.lower()}']}")
            if row[f"reaction_{correct.lower()}"]:
                st.markdown(f"💡 {row[f'reaction_{correct.lower()}']}")

    st.divider()
    show_leaderboard(cfg)

    if st.button("Try again"):
        start_quiz(df, shuffle=True)
        st.rerun()


main()
