# LMS main extract (daily)

Generic version of a production Power Automate flow. Action names, URLs, connection and object names are replaced; structure, loops, expressions and Moodle web service calls match the original.

Trigger: every 1 day at 10:00

| Measure | Count |
|---|---|
| Actions | 41 |
| Loops | 6 |
| Deepest loop nesting | 4 |
| Web service calls | 11 |
| JSON parses | 10 |
| SQL Server calls | 12 |

## Step tree

```
Get_courses  [HTTP]  core_course_get_courses_by_field
Parse_courses  [Parse JSON]
Remove_site_home_course  [Filter array]
SQL_upsert_courses  [SQL Server]  [etl].[usp_BulkUpsert_Courses]
For_each_course  [Loop]  5 in parallel
    Get_enrolled_users  [HTTP]  core_enrol_get_enrolled_users
    Parse_enrolled_users  [Parse JSON]
    SQL_load_enrolments  [SQL Server]  [etl].[usp_BulkReplace_Enrolments]
    SQL_load_user_roles  [SQL Server]  [etl].[usp_BulkReplace_UserRoles]
    Get_grade_items  [HTTP]  gradereport_user_get_grade_items
    Parse_grade_items  [Parse JSON]
    SQL_load_grade_items  [SQL Server]  [etl].[usp_BulkReplace_GradeItems]
    Get_assignments  [HTTP]  mod_assign_get_assignments
    Parse_assignments  [Parse JSON]
    For_each_assignment_course  [Loop]  sequential
        SQL_load_assignments  [SQL Server]  [etl].[usp_BulkReplace_Assignments]
        For_each_assignment  [Loop]  sequential
            Get_submissions  [HTTP]  mod_assign_get_submissions
            Parse_submissions  [Parse JSON]
            For_each_submission_set  [Loop]  sequential
                SQL_load_submissions  [SQL Server]  [etl].[usp_BulkReplace_AssignmentSubmissions]
        Build_assignment_id_list  [Select]
        Get_assignment_grades  [HTTP]  mod_assign_get_grades
        SQL_load_assignment_grades  [SQL Server]  [etl].[usp_BulkReplace_AssignmentGrades]
    Get_quizzes  [HTTP]  mod_quiz_get_quizzes_by_courses
    Parse_quizzes  [Parse JSON]
    SQL_load_quizzes  [SQL Server]  [etl].[usp_BulkReplace_Quizzes]
    For_each_quiz  [Loop]  sequential
        Get_quiz_attempts  [HTTP]  mod_quiz_get_user_attempts
        Parse_quiz_attempts  [Parse JSON]
        SQL_load_quiz_attempts  [SQL Server]  [etl].[usp_BulkReplace_QuizAttempts]
    Get_feedback_forms  [HTTP]  mod_feedback_get_feedbacks_by_courses
    Parse_feedback_forms  [Parse JSON]
    SQL_load_feedback_forms  [SQL Server]  [etl].[usp_BulkReplace_Feedbacks]
    For_each_feedback_form  [Loop]  sequential
        Get_feedback_responses  [HTTP]  mod_feedback_get_responses_analysis
        Parse_feedback_responses  [Parse JSON]
        SQL_load_feedback_responses  [SQL Server]  [etl].[usp_BulkReplace_FeedbackResponses]
    Get_course_contents  [HTTP]  core_course_get_contents
    Parse_course_contents  [Parse JSON]
    SQL_load_course_modules  [SQL Server]  [etl].[usp_BulkReplace_CourseModules]
```
