# R Quiz

A Streamlit quiz for R students: 36 questions with funny wrong answers, a reaction for every option, a score with compliments above 80%, and a weekly / monthly leaderboard backed by Supabase.

## Files
- `app.py`: the app. `scores.py`: Supabase save + leaderboard. `questions.csv`: the questions.
- `build_questions.py`: source of the questions (edit, then `python build_questions.py` to regenerate the CSV).
- `supabase/schema.sql`: database setup. `requirements.txt`: dependencies for Streamlit Cloud.

## Run locally
```
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/streamlit run app.py        # without Supabase secrets, scores go to scores.csv
```

## Deploy (Streamlit Community Cloud + Supabase)
See the steps in the chat message, summarised here:
1. Supabase: create a project, open SQL Editor, run `supabase/schema.sql`.
2. Copy Project URL and the anon/publishable key (Project Settings -> API).
3. share.streamlit.io -> New app -> this repo, branch `main`, file `app.py` -> Advanced settings -> Secrets:
   ```
   [supabase]
   url = "https://YOUR-PROJECT-REF.supabase.co"
   key = "YOUR-ANON-OR-PUBLISHABLE-KEY"
   ```
4. Deploy.

## How scores and the leaderboard work
- Each submitted quiz inserts one row into `quiz_scores` (name, score, total, answers, quiz version).
- The public key can only insert rows and call `get_leaderboard()`; it cannot read the raw table.
- Leaderboard: best attempt per player (names are case-insensitive), weeks start on Monday, months on the 1st, both in India time. Quizzes without a name are saved but not listed.
- Rows are visible to you in Supabase -> Table Editor. Remove test rows there.

## Privacy
Names appear publicly on the leaderboard. Tell students to use a nickname if they prefer.
