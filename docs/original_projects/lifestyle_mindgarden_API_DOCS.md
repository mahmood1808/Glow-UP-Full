# Lifestyle & Habits: API documentation

Base URL: `http://127.0.0.1:5000/api`. All requests and responses are JSON.
Errors return `{"error": "message"}` with status 400 (bad input), 404 (not found), 503 (model files missing, also `"code": "model_unavailable"`) or 500.

Dates are `YYYY-MM-DD`. Bedtime is `HH:MM` (24 hour).

**Login required.** Every endpoint except `/health` and `/auth/*` needs a logged-in session (cookie set by login or register); otherwise it returns 401.
The user is always the logged-in user. `user_id` is optional: if you send it, it must equal your own id, otherwise 403. Using another user's task, habit or goal id returns 404.

## Health and accounts

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | `{"ok": true, "models": {"habit_adherence": {"ready": bool, "errors": []}, "productivity": {...}}}` (no login needed) |
| POST | `/auth/register` | Body: `name`, `username`, `password` (required); `age`, `gender`, `occupation`, `chronotype`. Creates the profile and its 5 automatic habits, and logs in. 201 with `{"user": {...}}`. 409 if the username is taken. |
| POST | `/auth/login` | Body: `username`, `password`. 200 with `{"user": {...}}`; 401 for a wrong username or password; 429 after 5 wrong attempts (5 minute wait). |
| POST | `/auth/logout` | Ends the session. |
| GET | `/auth/me` | `{"user": {...}}` for the logged-in user, or `{"user": null}`. |

Usernames: 3 to 30 characters (letters, numbers, `_ . -`), stored in lower case. Passwords: 6 to 200 characters, stored only as a salted hash (PBKDF2-SHA256). The login cookie is signed, HttpOnly and SameSite=Lax, and lasts 7 days.

## Sleep Tracker (daily check-in)

`POST /daily-log` saves one day (saving the same date again updates it). It writes `sleep_logs` and `daily_metrics`, and records the 5 automatic habits for that day.

```json
{ "user_id": 1, "log_date": "2025-08-16", "bedtime": "23:30", "sleep_hours": 7.5,
  "screen_time_hours": 5, "steps": 9000, "exercise_minutes": 40, "caffeine_mg": 100,
  "mood_score": 7, "productivity_rating": 8 }
```

Validation: `sleep_hours` 0-24, `screen_time_hours` 0-24, `steps` 0-100000, `exercise_minutes` 0-600, `caffeine_mg` 0-2000, `mood_score` 1-10, `productivity_rating` 1-10.
Response (201): `{"saved": true, "habits_done": 5, "habit_flags": {...}, "productivity_class": "High"}`

`GET /daily-log?user_id=1&limit=30` returns the latest logs (max 365), each with `bedtime_num`, `habits_done`, `habit_rate`, `productivity_class`.

## Habit Tracker

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/habits?user_id=1` | Each habit with `current_streak`, `best_streak`, `adherence_30d`, `total_completions`, `last7` (1 done, 0 missed, null not logged) |
| POST | `/habits` | Add a manual habit. Body: `user_id`, `name` |
| POST | `/habits/<id>/log` | Mark a manual habit. Body: `log_date`, `completed` (bool). Automatic habits are refused (400). |

Automatic habits (same definitions as the notebook): sleep >= 7 h, bedtime before 12 AM (`bedtime_num <= 6`), exercise >= 30 min, steps >= 7500, caffeine <= 200 mg.

## Task Manager

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/tasks?user_id=1[&status=pending\|done]` | List tasks with `overdue` and `postponed_times` |
| POST | `/tasks` | Body: `user_id`, `title`, optional `due_date`, `priority` (low, medium, high) |
| POST | `/tasks/<id>/complete` | Mark done |
| POST | `/tasks/<id>/postpone` | Body: `new_due_date` (logged in `task_logs`) |
| DELETE | `/tasks/<id>` | Delete |

## Goal Manager

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/goals?user_id=1` | Goals with `progress_pct`, `pace_per_day`, `projected_at_deadline`, `needed_per_day`, `status` (`on_track`, `at_risk`, `achieved`, `missed`) |
| POST | `/goals` | Body: `user_id`, `title`, `target_value`, `deadline`, optional `unit`, `start_value`, `start_date` |
| POST | `/goals/<id>/progress` | Body: `value` (the total so far), optional `log_date`. Returns the updated goal. |

Projection: pace = (current - start) / days elapsed; projected value at the deadline = current + pace x days left.

## Analytics, predictions, reports

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/analytics/productivity?user_id=1` | Average productivity by weekday and by number of habits done, class counts, best and weakest day. With fewer than 14 logged days it returns the findings from the full dataset (`"source": "dataset"`). |
| GET | `/predict/habit-adherence?user_id=1` | **Model 1.** Expected habit completion rate for the week after the last complete week. |
| POST | `/predict/productivity` | **Model 2.** Body: `user_id` and optionally `features`. Without `features` it uses the latest check-in. |
| GET | `/reports/weekly?user_id=1[&week_start=YYYY-MM-DD]` | Weekly report (latest complete week by default). Saved in `productivity_reports`. |
| GET | `/reports?user_id=1` | List saved reports |
| GET | `/dashboard?user_id=1` | Everything the dashboard needs in one call |

### Model 1 response

```json
{ "available": true, "target_week_start": "2025-08-11", "predicted_habit_rate": 0.382,
  "last_week_rate": 0.457, "trend": "down", "weeks_used": 11, "features": { "...": 0 } }
```

If the user has no complete week: `{"available": false, "reason": "..."}`.
The 9 features, in order: `prev_week_rate`, `prev_avg_sleep`, `prev_avg_steps`, `prev_avg_exercise`, `prev_avg_caffeine`, `prev_avg_mood`, `prev_avg_productivity`, `prev_rate_mean3` (mean of the last 3 weeks), `prev_rate_mean_all` (mean of all previous weeks). All come from weeks before the predicted one.

### Model 2 request and response

```json
{ "user_id": 1, "features": { "sleep_hours": 8, "screen_time_hours": 4, "steps": 9000,
  "exercise_minutes": 40, "caffeine_mg": 100, "bedtime": "23:00" } }
```

```json
{ "available": true, "source": "manual", "label": "High",
  "probabilities": {"High": 0.706, "Low": 0.007, "Moderate": 0.287},
  "features_used": {"...": 0},
  "suggestions": [{"change": "Exercise 20 more minutes", "delta": 0.095, "high_before": 0.706, "high_after": 0.801}] }
```

`bedtime` can be replaced by `bedtime_num` (hours after 6 PM, so midnight = 6). Inputs are clipped to the same ranges used in training. The model does not use `mood_score` (it is recorded on the same day as productivity, so it would leak the answer).

## Database tables

| Table | Purpose |
| --- | --- |
| `lifestyle_profiles` | Users (profile fields plus `username` and `password_hash`) |
| `sleep_logs` | Date, bedtime, sleep hours per user per day |
| `daily_metrics` | Screen time, steps, exercise, caffeine, mood, productivity per day (extra table: the model inputs) |
| `habits` | Habit definitions (`kind` = auto or manual) |
| `habit_logs` | One row per habit per day (completed 0 or 1) |
| `tasks` | Tasks with due date, priority, status |
| `task_logs` | History: created, completed, postponed |
| `personal_goals` | Goal title, start and target value, dates |
| `goal_progress` | Goal value over time |
| `lifestyle_predictions` | Every prediction made (inputs and outputs, as JSON) |
| `productivity_reports` | Saved weekly reports (one per user per week) |

The first ten are the tables listed in the project brief, plus `daily_metrics`.
