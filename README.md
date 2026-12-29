# ClassPulse

A role-based attendance management portfolio pilot built with Python, Streamlit and PostgreSQL. Includes admin, teacher, and student dashboards, day-wise attendance, class enrollment, manual/bulk roll call, corrections, timetable, notifications, attendance analytics, and CSV/XLSX/PDF reports.

## Safety and scope
The hosted pilot requires credential sign-in and uses fictional records only. Biometric login, biometric attendance decisions and long-lived biometric templates remain disabled. An authenticated, opt-in Recognition lab is limited to the designated fictional pilot identities: consenting adults can test two of their own face or voice samples. Comparisons run with checksum-pinned official models in transient subprocesses; samples are not recorded by application code, and no result changes attendance. Local experimental modules are also included. See [the biometric evaluation plan](docs/BIOMETRIC_VALIDATION.md) and [model provenance](docs/MODEL_PROVENANCE.md). Synthetic inference and local role tests do not establish real-world accuracy, liveness, or production readiness.

The server connects over verified TLS to a dedicated Supabase PostgreSQL private schema. Application-side role and ownership checks, a restricted database role, forced schema RLS, and no direct browser data API access protect the pilot. A single-institution pilot is not a multi-tenant production release. Login attempt limits are process-local; further multi-worker and institutional policy validation are needed before real use.

## Run locally with fictional records
Install the Python 3.12 dependencies in requirements-hosted.txt, then set ATTENDANCE_DEMO=1 and run streamlit run app.py --server.address 127.0.0.1. Use the local fictional demo buttons. The real local database and optional biometric models are separate. Set CLASSPULSE_BIOMETRIC_LAB=1 for authorized self-testing in the non-demo app. The model dependencies and exact checkpoint provenance are documented in docs/MODEL_PROVENANCE.md.

## Hosted deployment
Docker starts the authentication-gated cloud pilot. Configure the dedicated, non-public Supabase project's session pooler identity with CLASSPULSE_PROJECT_REF and CLASSPULSE_POOLER_HOST, its least-privilege CLASSPULSE_RUNTIME_PASSWORD, and an independent STREAMLIT_SERVER_COOKIE_SECRET through the host's private environment settings. Never commit credentials, databases or samples. The public server CA is included for certificate-verified TLS. Host PORT is used for the HTTP listener.

The project is an authorized local upgrade and public portfolio publication of course material originally based on https://github.com/shradha-khapra/ai-attendance-project-app. Original course history and legacy implementations are not included. See model provenance for separate model attribution.
