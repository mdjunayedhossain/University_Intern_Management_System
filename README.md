# University Intern Management System (UIMS)

A web application that manages university internships end to end: account approval,
internship posting and applications, project proposals, weekly tasks, meetings,
extensions, evaluations, grading and completion certificates.

**Actors:** Student, University Supervisor, Company Supervisor, University Admin.

## Tech stack

- Python / Django 6
- MySQL (via PyMySQL)
- Django templates + Bootstrap 5

## Project structure

```
University_Intern_Management_System/
├── config/              # Django project settings and root URLs
├── apps/
│   ├── accounts/        # users, roles, registration, login, account approval
│   ├── core/            # home page, dashboards, public intern page
│   ├── profiles/        # student, supervisor and company profiles
│   ├── internships/     # internship posts, applications, placements
│   ├── proposals/       # project proposals and reviews
│   ├── tasks/           # weekly tasks, submissions, task reviews
│   ├── meetings/        # meeting requests, meetings, calendar
│   ├── extensions/      # extension requests, opinions, decisions
│   ├── evaluations/     # evaluations, grading, final grades, certificates
│   ├── notifications/   # dashboard and email notifications
│   └── reports/         # analytics, reports, audit trail, backups
├── templates/           # shared templates (base layout)
├── static/              # CSS, JavaScript, images
├── media/               # uploaded files (CVs, proposals, task files)
├── manage.py
└── requirements.txt
```

## Setup

1. Install Python 3.12+ and MySQL Server 8.
2. Create the database:
   ```sql
   CREATE DATABASE uims_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   ```
3. Create and activate a virtual environment, then install dependencies:
   ```
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   ```
4. Copy `.env.example` to `.env` and set your MySQL password and a secret key.
5. Apply migrations and start the server:
   ```
   python manage.py migrate
   python manage.py createsuperuser
   python manage.py runserver
   ```
6. Open http://127.0.0.1:8000/

## Design documents

- `UIMS_Requirement_Engineering_Final.docx`: requirements specification
- `UIMS_UseCase_Diagram_Final.drawio`: use case diagram
- `UIMS_ERD (2).drawio`: entity relationship diagram
