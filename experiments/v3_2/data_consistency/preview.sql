-- Run locally only. No raw notes, names or automatic merges.
BEGIN READ ONLY;
SELECT a.trained_at, a.id AS first_session, b.id AS second_session,
       x.id AS first_line, y.id AS second_line,
       CASE WHEN x.sets_data=y.sets_data THEN 'review_equal_sets' ELSE 'review_overlap' END AS reason,
       'verify with user before changing either line' AS preview
FROM workout_sessions a JOIN workout_sessions b
 ON a.user_id=b.user_id AND a.trained_at=b.trained_at AND a.id<b.id
JOIN session_exercises x ON x.session_id=a.id
JOIN session_exercises y ON y.session_id=b.id AND y.exercise_id=x.exercise_id
WHERE a.status='completed' AND b.status='completed'
ORDER BY a.trained_at;
ROLLBACK;
