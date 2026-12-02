# University Intern Management System (UIMS)

UIMS is a web application that runs university internships from start to finish: account approval,
internship posts and applications, project proposals, weekly tasks, meetings, extension requests,
evaluations, grading, completion certificates, reports and an audit trail.

It has four user roles: **Student**, **University Supervisor**, **Company Supervisor** and
**University Admin**, plus a public intern page that anyone can open without logging in.

---

## Contents

- [Quick start (Windows)](#quick-start-windows)
- [How it works: the order of steps](#how-it-works-the-order-of-steps)
- [Demo accounts and walkthrough](#demo-accounts-and-walkthrough)
- [Features](#features)
- [Business rules](#business-rules)
- [Tech stack](#tech-stack)
- [Project structure](#project-structure)
- [Configuration](#configuration)
- [Email (Gmail) and AI (Groq)](#email-gmail-and-ai-groq)
- [Switching to PostgreSQL](#switching-to-postgresql)
- [Running tests](#running-tests)
- [Scheduled jobs](#scheduled-jobs)
- [Documentation](#documentation)
- [Contributing rules](#contributing-rules)

---

## Quick start (Windows)

Requirements: **Python 3.13 with Django 5.2** (already installed on the project machine). Nothing else
needs to be installed: there is no virtual environment, and the default database is SQLite.

1. Double-click **`start.bat`**. On the first run it:
   - creates `.env` from `.env.example`,
   - applies the database migrations,
   - loads the demo data,
   - starts the server in a window named "UIMS Server",
   - opens http://127.0.0.1:8000 in your browser.
2. Double-click **`stop.bat`** to stop the server.

Manual start (same result):

```powershell
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

To start again with fresh demo data, stop the server, delete `db.sqlite3`, and run `start.bat`.

---

## How it works: the order of steps

Who does what, and in which order. **Adm** = University Admin, **Co** = Company Supervisor,
**Stu** = Student, **Usv** = University Supervisor. A detailed swimlane version (every step in its
role's column, with the menu to use) is in [`doc/diagrams/UIMS_Workflow.html`](doc/diagrams/UIMS_Workflow.html);
open it in a browser.

```mermaid
flowchart TD
    subgraph S1["1 Set up (once)"]
        A1["Adm: log in"] --> A2["Adm: Settings"] --> A3["Adm: departments"] --> A4["Adm: semester, make current"] --> A5["Adm: grading weights = 100%"]
    end
    subgraph S2["2 Join"]
        J1["Co: register company"] & J2["Stu: register"] & J3["Usv: register"] --> J4["Adm: approve accounts and company"] --> J5["All: log in, complete My Profile (students add skills and CV)"]
    end
    subgraph S3["3 Hire"]
        H1["Co: post internship (Draft with AI)"] --> H2["Stu: search, recommendations, apply"] --> H3["Co: applicants by AI match, shortlist"] --> H4["Co: select = placement"]
    end
    subgraph S4["4 Assign"]
        G1["Adm: assign university + company supervisor (Suggest supervisors)"]
    end
    subgraph S5["5 Proposal"]
        P1["Stu: submit proposal"] --> P2{"Usv: review"}
        P2 -- "revision" --> P3["Stu: revise"] --> P2
        P2 -- "approved" --> P4["Proposal approved"]
    end
    subgraph S6["6 Weekly work (repeats)"]
        W1["Usv: assign task with deadline"] --> W2["Stu: submit work"] --> W3["Co: comment"] & W4["Usv: rate Good / Satisfactory / Bad"] --> W5["Stu: reads both reviews"]
        W5 -. "next week" .-> W1
    end
    subgraph S7["7 Finish"]
        F1["Stu: upload final report"] --> F2["Usv: marks + report marks"] & F3["Co: final evaluation"] --> F4["Co: issue certificate"] --> F5["Usv or Adm: complete internship (read-only)"] --> F6["Stu: results, certificate, story"]
    end
    subgraph S8["8 After"]
        Z1["Public intern page"] --- Z2["Adm: reports, audit trail, backups"]
    end
    S1 --> S2 --> S3 --> S4 --> S5 --> S6 --> S7 --> S8
    S4 -. "any time until finish" .-> X1["Meetings: Stu requests, supervisor schedules with link, Stu accepts"]
    S4 -. "any time until finish" .-> X2["Extension: Stu requests, Co + Usv opinions, Adm decides"]
```

Rules checked along the way: nobody can log in before approval; a proposal needs an assigned supervisor;
supervisors have a student limit; the certificate needs the company's final evaluation; an internship can be
completed only when every mark is in. Every hand-off sends a dashboard notification and an email.

---

## Demo accounts and walkthrough

`seed_demo` creates a complete, realistic data set built through the real application logic, so rules,
notifications and the audit trail behave exactly as in normal use. Every demo account uses the same
password, `DEMO_PASSWORD` in `apps/core/management/commands/seed_demo.py`. Demo email addresses end in
`.local`, so no real email is sent to them.

| Username | Who | What to show |
|---|---|---|
| `admin` | University Admin | Dashboard, approvals, company requests, assignments (with AI suggestions), placements, semester and grading weights, extension sign-off, reports (PDF/Excel + AI summary), audit trail, backups, announcements |
| `usv.rahman` | University Supervisor (CSE) | Students at every stage, journey rail, proposals, assign tasks, review work, AI work summary, grading, meetings |
| `usv.karim` | University Supervisor (EEE) | A student on hold |
| `usv.hossain` | University Supervisor (BBA) | "Maximum students reached" notice |
| `csv.nova` | Company Supervisor, Nova Software | Posts (draft/open), "Draft with AI", applicants sorted by AI match, shortlist and select, reviews with AI comment drafts |
| `csv.orbit` | Company Supervisor, Orbit Data Labs | Shortlisted applicant, interns, extension opinion |
| `csv.delta` | Company Supervisor, Delta Fintech | Final evaluation pending, certificate, history of past interns |
| `student1` | Ayesha, active intern | Journey rail, tasks and reviews (one late), upcoming meeting, extension in progress |
| `student2` | Rafi, active intern | Proposal needs revision, overdue task, meeting request |
| `student3` | Nusrat, applicant | Applications shortlisted / applied / rejected |
| `student4` | Sakib | Search, filters, AI recommendations, apply |
| `student5` | Tahmid | Internship on hold |
| `student6` | Mim, completed | Final grade (Excellent), certificate PDF, public story with contact details (opt-in) |
| `student9` | Farhan | Final report uploaded, waiting for company evaluation |
| `student10` | Lamia | Extension with both opinions, ready for admin sign-off |
| `student.pending` | Pending registration | Login refused until the admin approves |

Also seeded: a pending company (GreenGrid) and supervisor, a rejected company, a pending university
supervisor, last semester's completed internships, announcements per audience, generated reports and a
backup.

**Suggested 10-minute demo**

1. **Public:** open the home page, then the Public Intern Page (privacy: Mim shows contact details because
   she opted in; Arif does not). Register a new student account, and see that login is refused while it
   is pending.
2. **`admin`:** approve that student, approve the GreenGrid company request (this also approves its waiting
   supervisor, who can then log in), and assign a supervisor
   (try "Suggest supervisors"). Then sign off Lamia's extension under Extensions; the placement end date
   moves.
3. **`csv.nova`:**
   - Create a post with **Draft with AI**.
   - Open Applicants: they are sorted by AI match score. Shortlist and select someone.
   - Review a submission with **Draft comment with AI**.
4. **`usv.rahman`:**
   - Open My Students and a student overview (journey rail).
   - Request a proposal revision.
   - Assign a task, then open the **AI summary** of a student's work.
   - Enter marks and watch the grade level preview.
5. **`csv.delta`:** submit Farhan's final evaluation, then issue the certificate (PDF).
6. **`student1`:** dashboard and journey rail, tasks and reviews, accept the meeting, calendar, extension
   tracker, notifications.
7. **`admin`:** Reports & Analytics → download a PDF/Excel report, "Summarise" with AI, Audit Trail
   (every action above is recorded), Backups → "Run backup now".

---

## Account and settings highlights

- **My Profile** for every role, including the admin: name, email, phone and profile picture (JPG/PNG/WebP up to
  2 MB), plus the role's own details.
- **Change password** requires a 6-digit code sent to the account email.
- **Forgot password:** enter your email, receive a code, then set a new password. Codes expire after
  10 minutes, are single-use and allow 5 wrong attempts.
  - Demo accounts use `.local` addresses that cannot receive email; while `DEBUG=True` their code is shown on
    screen instead.
- **Settings** (admin): institution name, registration on/off per role, default supervisor limit, upload size,
  meeting length, email on/off, AI on/off, AI model (from the models your key can use), AI limits, public page
  and backup retention. Changes are audited.
- **Semesters:** three terms a year (Spring Jan–Apr, Summer May–Aug, Fall Sep–Dec), each with its own dates,
  late-work rule and grading weights; one is marked current.
- **Light and dark mode:** follows the system setting; toggle in the top bar.
- Professional branded emails (HTML with a plain-text version) for notifications and codes.

## Features

### Student
- Register (pending until approved), then log in to a dashboard with the Internship Journey Rail.
- Edit the profile and upload a CV (only the student, assigned supervisors, companies applied to and the
  admin can open it).
- Search and filter internships by company, field, location and duration.
- See AI recommendations with a match score.
- Apply, follow each application's status, and cancel.
- Submit a project proposal, read comments, and send a revised version.
- Submit task work or daily logs (late work is flagged) and read reviews from both supervisors.
- Request meetings, accept a time or ask for a new one; calendar of meetings and deadlines.
- Request an extension and follow a three-step approval tracker.
- Upload the final report, see grades, and download the certificate.
- Dashboard and email notifications plus an alerts page; write a story for the public intern page.

### University Supervisor
- Assigned students with status, progress and limit notice.
- Review proposals (approve / reject / request revision).
- Assign weekly tasks; review submissions; AI summary of a student's work.
- Grade with automatic grade levels; complete internships.
- Fix meetings with Zoom / Google Meet links.
- Give opinions on extensions.

### Company Supervisor
- Register a company and request access.
- Create posts with AI drafting.
- Applicants sorted by AI match score, filtered by department, CGPA, skills and projects; shortlist and
  select.
- Review interns' work with AI comment drafts.
- Final evaluation and certificate PDF; history of past interns.

### University Admin
- Overview dashboard.
- Approve, reject, suspend, reactivate or delete accounts; change roles; manage departments.
- Approve company access.
- Assign supervisors within limits, with AI allocation suggestions.
- Semesters and grading weights.
- Extension sign-off.
- Analytics, PDF/Excel reports with AI summaries, audit trail, backups, announcements, moderation of
  intern stories.

### AI principles
- AI only suggests; a person makes every final decision.
- AI output is always labelled "AI generated".
- Matching uses only skills, projects, CV text and internship details. It never uses names, gender,
  contact details or CGPA, and CVs never leave the server.
- When the AI provider is slow, rate-limited or unavailable, UIMS falls back to its built-in assistant.

---

## Business rules

| ID | Rule |
|---|---|
| BR1 | Student accounts, supervisor accounts and company access become active only after admin approval. |
| BR2 | A student can be in only one internship at a time. |
| BR3 | A task submitted after its deadline is marked as late (or refused, if the semester says so). |
| BR4 | An extension needs opinions from the university and company supervisors, then the admin's final approval. |
| BR5 | Final mark = University Supervisor marks + Company Supervisor evaluation + Final Report/Presentation, weighted by the admin (total 100%). |
| BR6 | Grade levels: Excellent (90–100), Good (80–89), Satisfactory (70–79), Need Improvement (60–69), Poor (below 60). |
| BR8 | Each university supervisor has a maximum number of students. |
| BR9 | Student status is Active, Pending, On-hold or Completed. |

---

## Tech stack

| Layer | Technology |
|---|---|
| Language | Python 3.13 |
| Web framework | Django 5.2 (server-rendered templates) |
| Database | PostgreSQL via psycopg2 in production; SQLite for development until a PostgreSQL server is available |
| UI | Django templates, Bootstrap 5.3 (CDN), IBM Plex fonts (Google Fonts), vanilla JavaScript |
| PDF / Excel | Written with the Python standard library (no extra packages) |
| AI | Groq (OpenAI-compatible API) through `urllib`, with a built-in local fallback |
| Email | Django email over SMTP (Gmail); console output in development |

Only packages already installed with Python 3.13 are used (see `requirements.txt`).

---

## Project structure

```
University_Intern_Management_System/
├── config/                  # settings (reads .env), root URLs, WSGI/ASGI
├── apps/
│   ├── accounts/            # users, roles, registration, login approval gate, admin user management
│   ├── core/                # dashboards, semesters, announcements, public page, files, AI adapter, exporters
│   ├── profiles/            # profiles, CV, company access, supervisor assignment
│   ├── internships/         # posts, search, applications, placements, history
│   ├── proposals/  tasks/  meetings/  extensions/  evaluations/
│   ├── notifications/       # dashboard + email notifications, alerts page
│   └── reports/             # analytics, PDF/Excel reports, audit trail, backups
├── templates/               # base layout, partials, error pages
├── static/                  # css/style.css (design system), css/effects.css, js/main.js, js/calendar.js
├── media/                   # uploaded and generated files (git-ignored, served only through /files/)
├── backups/                 # database backups (git-ignored)
├── start.bat  stop.bat      # one-click start / stop on Windows
├── manage.py  requirements.txt  .env.example
└── doc/                     # requirements (.docx), diagrams; working docs kept locally
```

Each app keeps business rules in `services.py`, user-scoped queries in `selectors.py`, and thin views.

---

## Configuration

All machine-specific settings are read from `.env` (copy `.env.example`). Never commit `.env`.

| Variable | Default | Purpose |
|---|---|---|
| `SECRET_KEY` | dev key | Required when `DEBUG=False` |
| `DEBUG` | `True` | Use `False` in production (enables secure cookies, HSTS, SSL redirect) |
| `ALLOWED_HOSTS` | `127.0.0.1,localhost` | Comma-separated host names |
| `TIME_ZONE` | `UTC` | e.g. `Asia/Dhaka` |
| `SITE_URL` | `http://127.0.0.1:8000` | Used for links in emails |
| `DB_ENGINE` | `sqlite` | `sqlite` or `postgresql` |
| `DB_NAME` / `DB_USER` / `DB_PASSWORD` / `DB_HOST` / `DB_PORT` | `uims_db` / `postgres` / – / `127.0.0.1` / `5432` | PostgreSQL connection |
| `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | console | SMTP email |
| `MAX_UPLOAD_SIZE_MB` | `10` | Upload size limit |
| `AI_PROVIDER` | `local` | `groq`, `local` (built-in, no key) or `none` |
| `AI_API_KEY` / `AI_MODEL` | – / `openai/gpt-oss-120b` | Groq key and preferred model |
| `AI_TIMEOUT_SECONDS` | `15` | Timeout per AI call |
| `AI_USER_HOURLY_LIMIT` | `20` | AI requests per user per hour (`0` = no cap) |
| `MEETING_LINK_PROVIDER` | `manual` | Supervisor pastes the Zoom / Meet link |
| `BACKUP_DIR` / `BACKUP_KEEP` / `PG_DUMP_PATH` | `backups` / `30` / `pg_dump` | Backups |

---

## Email (Gmail) and AI (Groq)

**Gmail:** turn on 2-Step Verification, create an *App password*, and set:

```
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=<your address>
EMAIL_HOST_PASSWORD=<16-character app password>
```

Spaces in the app password are ignored. Failed emails are retried by `manage.py send_pending_emails`.

**Groq:** set `AI_PROVIDER=groq` and `AI_API_KEY=<key>`.
- Model retirement: providers retire models from time to time. UIMS checks which models the key can use,
  and if `AI_MODEL` is no longer available it switches to the best available one and logs a warning.
- Limits of the current key (from Groq's response headers): **1,000 requests per day** and
  **8,000 tokens per minute** per model.
- One AI action uses about 500–1,500 tokens. When Groq answers "rate limited", UIMS waits as long as Groq
  asks and uses the built-in assistant meanwhile.
- `AI_USER_HOURLY_LIMIT` stops a single user from using up the shared daily budget.

---

## Switching to PostgreSQL

1. Install PostgreSQL server, create a database: `CREATE DATABASE uims_db;`
2. In `.env`: `DB_ENGINE=postgresql` and the `DB_*` values.
3. `python manage.py migrate` and `python manage.py seed_demo` (or `createsuperuser`).

The driver (psycopg2) is already installed. Backups then use `pg_dump`.

---

## Running tests

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test apps --parallel 4
```

The suite covers:
- every business rule (BR1–BR9) and status transition;
- role and object-level permissions;
- protected files, notifications and email, the audit trail;
- PDF/Excel generation, AI fallbacks and rate limits;
- a smoke test that opens every page of every role with the demo data;
- regression tests for every issue found in the end-to-end browser check (135 tests in total).

Tests never call Groq or SMTP. Every feature of every role was also checked end to end in a browser at
desktop and phone widths.

---

## Scheduled jobs

Use Windows Task Scheduler (or cron) to run:
- `python manage.py send_pending_emails`, every minute: retries emails that failed.
- `python manage.py run_backup`, daily: database backup, keeps the newest 30.

---

## Documentation

These files are tracked in Git:
- `doc/source/UIMS_Requirement_Engineering_Final.docx`: requirements specification.
- `doc/diagrams/`: use case diagram and ERD (draw.io), and `UIMS_Workflow.html`, the step-by-step workflow.

The working documentation is kept locally and not committed:
- `doc/PRD.md`, `ARCHITECTURE.md`, `DESIGN.md`, `CONVENTIONS.md`, `STATUS.md`, `DECISIONS.md` and
  `FEEDBACK.md`;
- `OPENCODE_PROJECT_WORKFLOW.md`.

---

## Contributing rules

- **Do not commit** the documentation `.md` files above, `.env`, `db.sqlite3`, `media/`, `backups/` or
  virtual environments (all in `.gitignore`).
- PEP 8 with 120-character lines and single quotes. Business rules go in services; views stay thin.
- Change the database only through new migrations.
- Run the checks in [Running tests](#running-tests) before committing.
