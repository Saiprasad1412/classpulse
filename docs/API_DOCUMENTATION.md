# Local service interface

No public REST API yet. Streamlit invokes attendance.core.Store from server-side handlers. Every protected function resolves the actor from the active server-side session and checks current role and permissions.

- bootstrap(email,name,password): only when DB has zero accounts. login returns public identity fields; account checks active status.
- user_create/deactivate/users/organization/institution/department/period/assign_class/holiday: admins only.
- create_class: teacher; classes/sessions/report_rows/schedule/analytics/low_attendance: actor-scoped.
- enroll: student with valid code; duplicate is idempotent.
- open_session/roster/mark/close_session: assigned teacher or admin for manual workflows. Roster snapshot; closed records changed through correction approval.
- request_correction: student, own closed record; decide: scoped teacher/admin.
- announce/add_schedule: class owner/admin. notifications/read_notification: own account.
- consent/voice_consent: student's own opt-in; withdrawal deletes corresponding template. store_template/store_voice: student and active consent. get_template/get_voice: assigned teacher, open session, rostered active consenting student. Raw biometric media never persisted by these methods.
- All validation failures raise Denied; UI shows safe error messages. No raw credentials returned.
