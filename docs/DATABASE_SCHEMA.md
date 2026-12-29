# Database schema (local development)
users, session_epochs, recovery_tokens (digest/expiry) for account lifecycle.
institutions, departments, academic_periods, class_context, holidays for organization metadata.
classes, enrollments, sessions, attendance, corrections: role-scoped unique records. Session roster snapshot and one-open-session constraint.
class_schedule stores UTC start times, holiday guard checks the local IST date.
notifications and audit store owner-scoped notices and admin audit events.
biometric_consents, face_templates and voice_consents, voice_templates: separately opt-in, encrypted bytes, deleted on withdrawal and deactivation.
SQLite schema and parameterized access in attendance/core.py. No original Supabase schema or production data accessed. Local metadata is not multi-tenant RLS.

Local PostgreSQL milestone: dedicated cluster on 127.0.0.1:55435, distinct classpulse_dev and classpulse_test databases; restricted runtime role with no schema creation or audit update/delete; DPAPI-protected separate credentials. Full PostgreSQL synthetic role, class, session, correction, report, consent and recovery test passed; full suite 13 passed. Application-scope permissions verified, not cloud tenant RLS. No cloud connection or deployment.
