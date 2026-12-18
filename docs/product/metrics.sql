-- Run on an isolated dataset. Cohorts are never blended. Durations are in milliseconds.
WITH flow AS (
 SELECT cohort,user_id,flow,
        bool_or(action='voice_start') AS started,
        bool_or(action='extract_ready') AS previewed,
        count(*) FILTER(WHERE action='extract_ready') > 1 AS revised,
        bool_or(action='capture_confirm') AS confirmed,
        bool_or(action='capture_confirm' AND source IN ('voice','voice_edited')) AS saved,
        bool_or(action='capture_confirm' AND source='voice_edited') AS edited,
        min(duration_ms) FILTER (WHERE action='capture_confirm') AS duration
 FROM evolve_events WHERE flow IS NOT NULL GROUP BY 1,2,3
)
SELECT cohort,count(*) FILTER(WHERE started) voice_starts,
 count(*) FILTER(WHERE started AND previewed) voice_previews,
 count(*) FILTER(WHERE started AND saved) voice_saved,
 count(*) FILTER(WHERE started AND saved)::numeric/nullif(count(*) FILTER(WHERE started),0) voice_completion,
 count(*) FILTER(WHERE saved AND edited)::numeric/nullif(count(*) FILTER(WHERE saved),0) transcript_edit_rate,
 count(*) FILTER(WHERE confirmed AND revised)::numeric/nullif(count(*) FILTER(WHERE confirmed AND previewed),0) preview_revision_rate,
 avg(duration) avg_record_ms FROM flow GROUP BY 1;

SELECT cohort,
 count(*) FILTER(WHERE action='memory_update')::numeric/nullif(count(*) FILTER(WHERE action IN ('memory_add','memory_update')),0) memory_revision_rate,
 count(*) FILTER(WHERE action='advice_accept')::numeric/nullif(count(*) FILTER(WHERE action='advice_created'),0) proposal_adoption,
 count(*) FILTER(WHERE action='advice_reject') declines,
 count(*) FILTER(WHERE action='report_view') reports FROM evolve_events GROUP BY 1;

-- At least one completed session on the new plan within 14 days. Not proof of exact compliance.
WITH accepted AS (
 SELECT e.cohort,e.user_id,e.at,p.result_plan_id
 FROM evolve_events e JOIN agent_proposals p ON p.id=e.flow AND p.user_id=e.user_id
 WHERE e.action='advice_accept' AND e.at<=now()-interval '14 days'
)
SELECT cohort,count(*) eligible,
 avg(EXISTS (SELECT 1 FROM workout_sessions w WHERE w.user_id=a.user_id AND w.plan_id=a.result_plan_id
 AND w.completed_at>a.at AND w.completed_at<=a.at+interval '14 days' AND w.status='completed')::int) execution_14d
FROM accepted a GROUP BY 1;

WITH activity AS (
 SELECT DISTINCT cohort,user_id,(at AT TIME ZONE 'Asia/Shanghai')::date AS day FROM evolve_events WHERE action='home_view'
), cohorts AS (
 SELECT cohort,user_id,min(day) AS first_day FROM activity GROUP BY 1,2
)
SELECT c.cohort,c.first_day,k.n,count(*) users,count(a.user_id)::numeric/count(*) retention
 FROM cohorts c CROSS JOIN (VALUES(1),(7)) AS k(n)
 LEFT JOIN activity a ON c.cohort=a.cohort AND c.user_id=a.user_id AND a.day=c.first_day+k.n
 WHERE c.first_day+k.n < (now() AT TIME ZONE 'Asia/Shanghai')::date GROUP BY 1,2,3;
