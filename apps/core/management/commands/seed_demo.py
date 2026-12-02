"""
Demo data for presenting UIMS (development only; never run in production).

Every record is created through the real services, so business rules, notifications and the audit
trail behave exactly as in normal use. All demo accounts share DEMO_PASSWORD (or --password).
Demo email addresses end in .local, so no real email is ever sent to them.

Accounts (username -> what it shows) are listed in DEMO_GUIDE below and printed after seeding.
"""

import io
from datetime import timedelta
from decimal import Decimal

from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test.utils import override_settings
from django.utils import timezone

from apps.accounts.models import Department, User
from apps.core.exporters import SimplePDF
from apps.core.models import Announcement, PublicInternStory, Semester
from apps.evaluations import services as evaluation_services
from apps.evaluations.models import FinalReport, GradingComponent
from apps.extensions import services as extension_services
from apps.internships import services as internship_services
from apps.internships.models import Application, Internship, Placement
from apps.meetings import services as meeting_services
from apps.meetings.models import CalendarEvent, Meeting
from apps.profiles import services as profile_services
from apps.profiles.models import Company, CompanySupervisorProfile, StudentProfile, UniversitySupervisorProfile
from apps.proposals import services as proposal_services
from apps.proposals.models import ProjectProposal, ProposalReview
from apps.reports.backup import run_backup
from apps.reports.services import generate_report, record_audit
from apps.tasks import services as task_services
from apps.tasks.models import Task, TaskSubmission

DEMO_PASSWORD = 'Uims-Demo-2027!'

DEMO_GUIDE = [
    ('admin', 'University Admin', 'Approvals, company requests, assignments, sign-off, reports, audit, backups'),
    ('usv.rahman', 'University Supervisor (CSE)', 'Students at every stage, proposals, tasks, grading, AI summary'),
    ('usv.karim', 'University Supervisor (EEE)', 'On-hold student, extension opinion'),
    ('usv.hossain', 'University Supervisor (BBA)', 'Student limit reached notice'),
    ('csv.nova', 'Company Supervisor, Nova Software', 'Posts, AI draft, applicants, selection, reviews, certificate'),
    ('csv.orbit', 'Company Supervisor, Orbit Data Labs', 'Shortlist, interns, extension opinion'),
    ('csv.delta', 'Company Supervisor, Delta Fintech', 'Final evaluation pending, history of past interns'),
    ('student1', 'Ayesha Akter - active intern', 'Journey rail, tasks and reviews, meeting, extension in progress'),
    ('student2', 'Rafi Ahmed - active intern', 'Proposal needs revision, overdue task, meeting request'),
    ('student3', 'Nusrat Jahan - applicant', 'Applications in several states, recommendations'),
    ('student4', 'Sakib Hasan - one application', 'Search, filters, AI recommendations, apply'),
    ('student5', 'Tahmid Kabir - on hold', 'On-hold internship'),
    ('student6', 'Mim Sultana - completed', 'Final grade, certificate download, public story'),
    ('student9', 'Farhan Islam - final stage', 'Final report uploaded, waiting for company evaluation'),
    ('student10', 'Lamia Rahman - extension ready', 'Extension with both opinions, waiting for admin'),
    ('student.pending', 'Pending registration', 'Cannot log in until the admin approves'),
]


def demo_pdf(title, lines):
    pdf = SimplePDF(title=title)
    pdf.rect(0, pdf.height - 60, pdf.width, 60, fill='#10233A')
    pdf.text(40, pdf.height - 38, title, size=16, bold=True, color='#FFFFFF')
    y = pdf.height - 100
    for line in lines:
        y = pdf.paragraph(40, y, line, size=11, max_width=pdf.width - 80) - 8
    return ContentFile(pdf.render())


class Command(BaseCommand):
    help = 'Create a complete demo data set that shows every UIMS feature (development only).'

    def add_arguments(self, parser):
        parser.add_argument('--password', default=DEMO_PASSWORD)
        parser.add_argument('--no-files', action='store_true', help='Skip generated report and backup files.')

    # --- helpers -------------------------------------------------------------------------------------------

    def user(self, username, role, first, last, approved=True, **extra):
        user = User(username=username, email=f'{username}@demo.uims.local', first_name=first, last_name=last,
                    role=role, approval_status=User.ApprovalStatus.APPROVED if approved else User.ApprovalStatus.PENDING,
                    approved_at=timezone.now() if approved else None, **extra)
        user.set_password(self.password)
        user.save()
        return user

    def student(self, username, first, last, sid, dept, cgpa, skills, projects, approved=True, **extra):
        u = self.user(username, User.Role.STUDENT, first, last, approved=approved, phone=extra.pop('phone', ''))
        profile = StudentProfile.objects.create(user=u, student_id=sid, department=dept, batch=extra.pop('batch', 'Spring 2022'),
                                                cgpa=Decimal(cgpa), skills=skills, projects=projects, **extra)
        if approved:
            User.objects.filter(pk=u.pk).update(approved_at=timezone.now() - timedelta(days=240),
                                                date_joined=timezone.now() - timedelta(days=245))
            record_audit(self.admin, 'ACCOUNT_APPROVED', u, old={'approval_status': 'PENDING'},
                         new={'approval_status': 'APPROVED'})
        return profile

    def cv(self, student, extra_line=''):
        name = student.user.get_full_name()
        student.cv_file.save(f'cv-{student.student_id}.pdf', demo_pdf(f'Curriculum Vitae - {name}', [
            f'{name}, {student.department.name}, CGPA {student.cgpa}.',
            f'Skills: {student.skills}.', f'Projects: {student.projects}.', extra_line]), save=True)

    def place(self, student, internship, supervisor, start_days_ago):
        """Apply -> shortlist -> select through the services, then move the dates into the past."""
        app = internship_services.apply(actor=student.user, internship=internship)
        internship_services.decide_application(actor=supervisor.user, application=app, action='shortlist')
        placement = internship_services.decide_application(actor=supervisor.user, application=app, action='select')
        start = timezone.localdate() - timedelta(days=start_days_ago)
        Placement.objects.filter(pk=placement.pk).update(start_date=start,
                                                         end_date=start + timedelta(weeks=internship.duration_weeks))
        applied = timezone.now() - timedelta(days=start_days_ago + 12)
        Application.objects.filter(pk=app.pk).update(applied_at=applied, updated_at=applied + timedelta(days=9))
        placement.refresh_from_db()
        return placement

    def backdate_proposal(self, proposal, days_ago):
        when = timezone.now() - timedelta(days=days_ago)
        ProjectProposal.objects.filter(pk=proposal.pk).update(submitted_at=when)
        ProposalReview.objects.filter(proposal=proposal).update(reviewed_at=when + timedelta(days=2))

    def task(self, usv, placement, title, instructions, deadline_days):
        task = task_services.assign_task(actor=usv.user, placements=[placement], title=title, instructions=instructions,
                                         deadline=timezone.now() + timedelta(days=1))[0]
        deadline = timezone.now() + timedelta(days=deadline_days)
        Task.objects.filter(pk=task.pk).update(deadline=deadline)
        CalendarEvent.objects.filter(task=task).update(start_at=deadline)
        task.refresh_from_db()
        return task

    def submit(self, student, task, text, days_ago=0, late=False):
        """Submit now through the service, then move it ``days_ago`` into the past (late = after the deadline, BR3)."""
        sub = task_services.submit_work(actor=student.user, task=task, description=text)
        when = timezone.now() - timedelta(days=days_ago)
        if late:
            Task.objects.filter(pk=task.pk).update(deadline=when - timedelta(days=1))
            CalendarEvent.objects.filter(task=task).update(start_at=when - timedelta(days=1))
        task.refresh_from_db()
        TaskSubmission.objects.filter(pk=sub.pk).update(submitted_at=when, is_late=when > task.deadline)
        sub.refresh_from_db()
        return sub

    def final_report(self, placement, lines):
        report = FinalReport(placement=placement)
        report.report_file.save(f'final-report-{placement.pk}.pdf', demo_pdf('Final internship report', lines), save=False)
        report.save()
        return report

    # --- main ----------------------------------------------------------------------------------------------

    def handle(self, *args, **opts):
        if User.objects.filter(username='admin').exists():
            raise CommandError('Demo data already exists (user "admin"). Delete db.sqlite3 and run migrate first.')
        self.password = opts['password']
        with override_settings(AI_PROVIDER='local', AI_API_KEY=''):  # seeding never spends AI quota
            with transaction.atomic():
                self.seed()
            if not opts['no_files']:
                generate_report(actor=self.admin, report_type='ACTIVE_INTERNS', file_format='PDF')
                generate_report(actor=self.admin, report_type='SUPERVISOR_WORKLOAD', file_format='EXCEL')
                generate_report(actor=self.admin, report_type='COMPLETED_INTERNSHIPS', file_format='EXCEL')
                job = run_backup(triggered_by=self.admin)
                record_audit(self.admin, 'BACKUP_RUN', job, new={'status': job.status})
        out = io.StringIO()
        out.write('\nDemo data created. Password for every account: see DEMO_PASSWORD in '
                  'apps/core/management/commands/seed_demo.py\n\n')
        for username, who, shows in DEMO_GUIDE:
            out.write(f'  {username:<16} {who:<38} {shows}\n')
        self.stdout.write(self.style.SUCCESS(out.getvalue()))

    def seed(self):
        today = timezone.localdate()
        now = timezone.now()

        # Departments, admin, semesters, grading weights ------------------------------------------------------
        cse = Department.objects.create(name='Computer Science and Engineering', code='CSE')
        eee = Department.objects.create(name='Electrical and Electronic Engineering', code='EEE')
        bba = Department.objects.create(name='Business Administration', code='BBA')
        Department.objects.create(name='Pharmacy', code='PHR', is_active=False)
        self.admin = self.user('admin', User.Role.ADMIN, 'Nadia', 'Chowdhury', is_staff=True, is_superuser=True)

        from apps.core.models import SiteSettings
        from apps.core.services import save_semester
        site = SiteSettings.load()
        site.university_name = 'East Valley University'
        site.support_email = 'internship-office@demo.uims.local'
        site.updated_by = self.admin
        site.save()

        # Three terms a year (Spring Jan-Apr, Summer May-Aug, Fall Sep-Dec): last, current and next term,
        # worked out from today's date so the demo always looks current.
        term, year = Semester.term_for(today)
        semesters = {}
        for key, (t, y) in (('past', Semester.previous_term(term, year)), ('current', (term, year)),
                            ('next', Semester.next_term(term, year))):
            start, end = Semester.standard_dates(t, y)
            sem = Semester(term=t, year=y, start_date=start, end_date=end, is_current=key == 'current',
                           late_rule=Semester.LateRule.MARK_LATE)
            save_semester(actor=self.admin, semester=sem)
            semesters[key] = sem
        past, current = semesters['past'], semesters['current']
        for sem in semesters.values():
            evaluation_services.set_grading_weights(actor=self.admin, semester=sem, weights={
                GradingComponent.Component.UNIVERSITY_SUPERVISOR: Decimal('40'),
                GradingComponent.Component.COMPANY_SUPERVISOR: Decimal('40'),
                GradingComponent.Component.FINAL_REPORT: Decimal('20')})

        # University supervisors ----------------------------------------------------------------------------
        def usv(username, first, last, dept, designation, limit):
            u = self.user(username, User.Role.UNIVERSITY_SUPERVISOR, first, last)
            return UniversitySupervisorProfile.objects.create(user=u, department=dept, designation=designation,
                                                              max_students=limit)
        rahman = usv('usv.rahman', 'Tanvir', 'Rahman', cse, 'Assistant Professor', 6)
        karim = usv('usv.karim', 'Farzana', 'Karim', eee, 'Lecturer', 4)
        hossain = usv('usv.hossain', 'Mahbub', 'Hossain', bba, 'Senior Lecturer', 1)
        pending_usv = self.user('usv.pending', User.Role.UNIVERSITY_SUPERVISOR, 'Shirin', 'Akhter', approved=False)
        UniversitySupervisorProfile.objects.create(user=pending_usv, department=cse, designation='Lecturer')

        # Companies and company supervisors -----------------------------------------------------------------
        def company(name, industry, address, website, description, status='APPROVED'):
            return Company.objects.create(name=name, industry=industry, address=address, website=website,
                                          description=description, access_status=status,
                                          reviewed_by=self.admin if status != 'PENDING' else None,
                                          reviewed_at=now if status != 'PENDING' else None)
        nova = company('Nova Software Ltd.', 'Software', 'Gulshan 2, Dhaka', 'https://nova.example.com',
                       'Product studio building web and mobile apps for fintech and logistics clients.')
        orbit = company('Orbit Data Labs', 'Data & AI', 'Banani, Dhaka', 'https://orbit.example.com',
                        'Analytics consultancy working with telecom and retail data across Bangladesh.')
        delta = company('Delta Fintech', 'Financial services', 'Motijheel, Dhaka', 'https://delta.example.com',
                        'Digital payments provider serving small merchants.')
        greengrid = company('GreenGrid Energy', 'Energy', 'Uttara, Dhaka', 'https://greengrid.example.com',
                            'Start-up building smart-grid monitoring for rooftop solar.', status='PENDING')
        courier = company('QuickCourier BD', 'Logistics', 'Mirpur, Dhaka', '', 'Same-day parcel delivery.',
                          status='REJECTED')
        record_audit(self.admin, 'COMPANY_ACCESS_REJECTED', courier, new={'remark': 'Could not verify the trade licence.'})

        def csv(username, first, last, comp, designation, approved=True):
            u = self.user(username, User.Role.COMPANY_SUPERVISOR, first, last, approved=approved)
            return CompanySupervisorProfile.objects.create(user=u, company=comp, designation=designation)
        c_nova = csv('csv.nova', 'Imran', 'Hossain', nova, 'Engineering Manager')
        c_orbit = csv('csv.orbit', 'Sadia', 'Islam', orbit, 'Lead Data Scientist')
        c_delta = csv('csv.delta', 'Kamal', 'Uddin', delta, 'Head of Engineering')
        csv('csv.greengrid', 'Rubina', 'Ferdous', greengrid, 'CTO', approved=False)

        # Internship posts ------------------------------------------------------------------------------------
        def post(comp, by, title, field, location, weeks, slots, desc, reqs, status='OPEN', sem=current, deadline=20, ai=False):
            return Internship.objects.create(company=comp, posted_by=by, semester=sem, title=title, field=field,
                                             location=location, duration_weeks=weeks, slots=slots, status=status,
                                             application_deadline=today + timedelta(days=deadline) if deadline else None,
                                             description=desc, requirements=reqs, text_ai_assisted=ai)
        backend = post(nova, c_nova, 'Backend Developer Intern', 'Web Development', 'Dhaka', 12, 3,
                       'Build REST APIs and internal tools for our fintech products with a senior mentor. '
                       'You will ship code to production from your second week.',
                       '- Python\n- Django\n- SQL\n- Git')
        frontend = post(nova, c_nova, 'Frontend Developer Intern', 'Web Development', 'Remote', 10, 2,
                        'Create responsive interfaces with our design team and turn Figma designs into components.',
                        '- JavaScript\n- React\n- CSS\n- Figma', ai=True)
        post(nova, c_nova, 'Mobile App Developer Intern', 'Mobile Development', 'Dhaka', 10, 2,
             'Help build our Flutter app for delivery riders.', '- Flutter\n- Dart\n- Firebase', status='DRAFT', deadline=None)
        analyst = post(orbit, c_orbit, 'Data Analyst Intern', 'Data Science', 'Dhaka', 12, 3,
                       'Clean telecom usage data and build dashboards that our clients use every week.',
                       '- Python\n- Pandas\n- SQL\n- Power BI')
        ml = post(orbit, c_orbit, 'Machine Learning Intern', 'Data Science', 'Hybrid', 16, 1,
                  'Prototype churn-prediction models with our data science team.',
                  '- Python\n- Machine learning\n- Statistics')
        hardware = post(orbit, c_orbit, 'IoT Engineering Intern', 'Embedded Systems', 'Dhaka', 12, 2,
                        'Build sensor prototypes for retail footfall counting.', '- C\n- Embedded systems\n- Arduino')
        payments = post(delta, c_delta, 'Payments QA Intern', 'Quality Assurance', 'Dhaka', 12, 2,
                        'Test our merchant payment flows and automate regression checks.',
                        '- Testing\n- SQL\n- Python\n- Attention to detail')
        finance = post(delta, c_delta, 'Business Analyst Intern', 'Business', 'Dhaka', 12, 2,
                       'Analyse merchant growth and prepare weekly reports for management.',
                       '- Excel\n- Data analysis\n- Communication')
        past_post = post(delta, c_delta, f'Backend Intern ({past.name})', 'Web Development', 'Dhaka', 12, 2,
                         'Fall cohort of backend interns.', '- Python\n- Django\n- SQL', sem=past, deadline=None)

        # Students --------------------------------------------------------------------------------------------
        s1 = self.student('student1', 'Ayesha', 'Akter', '2022-1-60-101', cse, '3.72', 'python, django, sql, git, docker',
                          'Library management system in Django; REST API for a campus canteen', phone='01711-000101')
        s2 = self.student('student2', 'Rafi', 'Ahmed', '2022-1-60-102', cse, '3.45', 'react, javascript, css, figma',
                          'Portfolio site and a React todo app', phone='01711-000102')
        s3 = self.student('student3', 'Nusrat', 'Jahan', '2022-1-60-103', cse, '3.88',
                          'python, pandas, machine learning, sql, statistics', 'Sentiment analysis of product reviews')
        s4 = self.student('student4', 'Sakib', 'Hasan', '2022-1-60-104', cse, '3.10', 'java, spring, sql, testing',
                          'Spring Boot REST API for a bookshop')
        s5 = self.student('student5', 'Tahmid', 'Kabir', '2022-1-50-105', eee, '3.30', 'c, embedded systems, arduino, matlab',
                          'Arduino smart irrigation controller')
        s6 = self.student('student6', 'Mim', 'Sultana', '2021-1-60-106', cse, '3.91', 'python, django, sql, testing',
                          'Clinic appointment system', phone='01711-000106', public_profile_opt_in=True, batch='Fall 2021')
        s7 = self.student('student7', 'Arif', 'Chowdhury', '2021-1-60-107', cse, '3.25', 'python, django, git',
                          'Blog engine with Django', batch='Fall 2021')
        s8 = self.student('student8', 'Tania', 'Begum', '2022-1-10-108', bba, '3.60', 'excel, data analysis, communication',
                          'Market survey of mobile banking users')
        s9 = self.student('student9', 'Farhan', 'Islam', '2022-1-60-109', cse, '3.55', 'testing, sql, python, selenium',
                          'Automated test suite for an e-commerce site')
        s10 = self.student('student10', 'Lamia', 'Rahman', '2022-1-60-110', cse, '3.68', 'python, pandas, sql, power bi',
                           'Dashboard of Dhaka air quality data')
        s11 = self.student('student11', 'Ovi', 'Sarker', '2022-1-60-111', cse, '2.95', 'javascript, react, node',
                           'Chat app with Socket.IO')
        s12 = self.student('student12', 'Jannat', 'Ferdousi', '2022-1-50-112', eee, '3.40', 'matlab, c, power systems',
                           'Load-flow analysis tool')
        pending = self.user('student.pending', User.Role.STUDENT, 'Pending', 'Student', approved=False)
        StudentProfile.objects.create(user=pending, student_id='2023-1-60-200', department=cse, batch='Spring 2023')
        for s in (s1, s2, s3, s6, s9, s10):
            self.cv(s)

        # Supervisor assignments (ADM-FR5). Hossain gets one student -> limit reached notice. ----------------
        assign = profile_services.assign_supervisors
        for s in (s1, s2, s6, s7, s9, s10):
            assign(actor=self.admin, student=s, university_supervisor=rahman)
        assign(actor=self.admin, student=s5, university_supervisor=karim)
        assign(actor=self.admin, student=s8, university_supervisor=hossain)

        # Completed internships last semester (history, certificate, public stories) -------------------------
        for student, story_title, story in (
            (s6, 'Shipping payment features in my first month',
             'Delta trusted interns with real merchant features. Weekly code reviews taught me more than any course.'),
            (s7, 'What I learned testing payments at scale',
             'I learned to write tests before fixing bugs. The team was patient and the work mattered.'),
        ):
            p = self.place(student, past_post, c_delta, start_days_ago=170)
            assign(actor=self.admin, student=student, university_supervisor=rahman, company_supervisor=c_delta)
            t = self.task(rahman, p, 'Set up the payments sandbox', 'Run the sandbox locally and document the steps.', 3)
            sub = self.submit(student, t, 'Ran the sandbox, wrote a setup guide and fixed two broken scripts.')
            task_services.review_submission(actor=rahman.user, submission=sub, rating='GOOD',
                                            comments='Clear guide. Well done.')
            task_services.review_submission(actor=c_delta.user, submission=sub, comments='Useful for the next intern too.')
            self.final_report(p, [f'{student.user.get_full_name()} - internship report at Delta Fintech.',
                                  'Summary of work, lessons learned and next steps.'])
            marks = (Decimal('92'), Decimal('95'), Decimal('88')) if student == s6 else (Decimal('74'), Decimal('70'), Decimal('68'))
            evaluation_services.save_marks(actor=rahman.user, placement=p, component='UNIVERSITY_SUPERVISOR', marks=marks[0],
                                           comments='Consistent, independent work.')
            evaluation_services.save_marks(actor=c_delta.user, placement=p, component='COMPANY_SUPERVISOR', marks=marks[1],
                                           comments='Reliable team member.')
            evaluation_services.save_marks(actor=rahman.user, placement=p, component='FINAL_REPORT', marks=marks[2])
            if student == s6:  # approved extension in history
                req = extension_services.request_extension(actor=student.user, reason='Finish the refunds module.',
                                                           new_end_date=p.end_date + timedelta(days=14))
                extension_services.give_opinion(actor=rahman.user, req=req, opinion='RECOMMEND', comments='Worth finishing.')
                extension_services.give_opinion(actor=c_delta.user, req=req, opinion='RECOMMEND')
                extension_services.decide_extension(actor=self.admin, req=req, decision='APPROVED', remarks='Approved.')
            evaluation_services.issue_certificate(actor=c_delta.user, placement=p)
            evaluation_services.complete_placement(actor=rahman.user, placement=p)
            Placement.objects.filter(pk=p.pk).update(completed_at=now - timedelta(days=60))
            PublicInternStory.objects.create(student=student, company=delta, title=story_title, experience_text=story,
                                             is_visible=True, published_at=now - timedelta(days=50))
        past_post.status = Internship.Status.CLOSED
        past_post.save(update_fields=['status'])

        # student1 Ayesha: active intern with the full workflow ---------------------------------------------
        p1 = self.place(s1, backend, c_nova, start_days_ago=35)
        assign(actor=self.admin, student=s1, university_supervisor=rahman, company_supervisor=c_nova)
        prop = proposal_services.submit_proposal(actor=s1.user, title='Payment reconciliation microservice',
                                                 description='A Django service that matches bank statements with orders '
                                                             'and flags mismatches for the finance team.')
        prop.file.save('proposal-ayesha.pdf', demo_pdf('Project proposal', ['Payment reconciliation microservice.',
                                                                            'Goals, scope, timeline and risks.']), save=True)
        proposal_services.review_proposal(actor=rahman.user, proposal=prop, decision='APPROVED',
                                          comments='Clear scope and a realistic plan. Go ahead.')
        self.backdate_proposal(prop, 31)
        work = [
            ('Week 1: set up the project', 'Create the repository, models and a first API endpoint.',
             'Created the Django project, the Order and Statement models and a list endpoint with tests.', 28, False),
            ('Week 2: matching rules', 'Implement exact and fuzzy matching.',
             'Implemented exact matching by reference and amount; fuzzy matching by date window is next.', 21, False),
            ('Week 3: mismatch report', 'Produce a daily mismatch report.',
             'Built the daily report as a CSV export and an admin page. Added pagination.', 14, True),
        ]
        for title, instructions, text, days_ago, late in work:
            t = self.task(rahman, p1, title, instructions, -days_ago + 2)
            sub = self.submit(s1, t, text, days_ago=days_ago - 1, late=late)
            task_services.review_submission(actor=rahman.user, submission=sub, rating='GOOD' if not late else 'SATISFACTORY',
                                            comments='Good progress.' if not late else 'Solid work, but please keep to deadlines.')
            task_services.review_submission(actor=c_nova.user, submission=sub,
                                            comments='Works well in our staging environment.', ai_assisted=(days_ago == 21))
        self.task(rahman, p1, 'Week 4: deploy to staging', 'Containerise the service and deploy it to staging.', 3)
        log = task_services.submit_work(actor=s1.user, description='Daily log: pair-programmed the Docker setup with '
                                                                   'the DevOps team; staging build is green.')
        task_services.review_submission(actor=c_nova.user, submission=log, comments='Great teamwork today.')
        task_services.create_submission_summary(actor=rahman.user, placement=p1, start=today - timedelta(days=30), end=today)
        req = meeting_services.request_meeting(actor=s1.user, supervisor=rahman.user,
                                               reason='I want feedback on the matching algorithm before week 4.',
                                               preferred_time=now + timedelta(days=2))
        m = meeting_services.schedule_meeting(actor=rahman.user, student=s1, title='Matching algorithm review',
                                              scheduled_at=now + timedelta(days=2, hours=1), platform='GOOGLE_MEET',
                                              join_link='https://meet.google.com/abc-defg-hij', agenda=req.reason,
                                              meeting_request=req)
        meeting_services.respond(actor=s1.user, meeting=m, accept=True)
        done = meeting_services.schedule_meeting(actor=c_nova.user, student=s1, title='Onboarding check-in',
                                                 scheduled_at=now + timedelta(hours=3), platform='ZOOM',
                                                 join_link='https://us02web.zoom.us/j/81234567890')
        meeting_services.respond(actor=s1.user, meeting=done, accept=True)
        meeting_services.close_meeting(actor=c_nova.user, meeting=done, status=Meeting.Status.COMPLETED)
        Meeting.objects.filter(pk=done.pk).update(scheduled_at=now - timedelta(days=30))
        CalendarEvent.objects.filter(meeting=done).update(start_at=now - timedelta(days=30), end_at=now - timedelta(days=30, minutes=-30))
        ext1 = extension_services.request_extension(actor=s1.user, reason='Deployment to production needs two more weeks.',
                                                    new_end_date=p1.end_date + timedelta(days=14))
        extension_services.give_opinion(actor=rahman.user, req=ext1, opinion='RECOMMEND', comments='Good reason.')

        # student2 Rafi: proposal needs revision, overdue task, meeting request pending -------------------------
        p2 = self.place(s2, frontend, c_nova, start_days_ago=20)
        assign(actor=self.admin, student=s2, university_supervisor=rahman, company_supervisor=c_nova)
        prop2 = proposal_services.submit_proposal(actor=s2.user, title='Design system for merchant dashboard',
                                                  description='Reusable React components for the merchant dashboard.')
        proposal_services.review_proposal(actor=rahman.user, proposal=prop2, decision='REVISION',
                                          comments='Add a timeline and explain how you will test the components.')
        self.backdate_proposal(prop2, 6)
        self.task(rahman, p2, 'Week 1: component inventory', 'List every UI component used in the dashboard.', -2)
        self.task(rahman, p2, 'Week 2: button and form components', 'Build accessible button and form components.', 5)
        meeting_services.request_meeting(actor=s2.user, supervisor=c_nova.user,
                                         reason='I am stuck on the build pipeline for Storybook.')

        # student3 Nusrat: applications in several states (shortlisted, applied, rejected) ---------------------
        a = internship_services.apply(actor=s3.user, internship=analyst)
        internship_services.decide_application(actor=c_orbit.user, application=a, action='shortlist')
        internship_services.apply(actor=s3.user, internship=ml)
        r = internship_services.apply(actor=s3.user, internship=finance)
        internship_services.decide_application(actor=c_delta.user, application=r, action='reject')
        internship_services.apply(actor=s4.user, internship=payments)
        internship_services.apply(actor=s11.user, internship=frontend)
        w = internship_services.apply(actor=s11.user, internship=backend)
        internship_services.withdraw_application(actor=s11.user, application=w)

        # student5 Tahmid: on hold ----------------------------------------------------------------------------
        p5 = self.place(s5, hardware, c_orbit, start_days_ago=25)
        assign(actor=self.admin, student=s5, university_supervisor=karim, company_supervisor=c_orbit)
        internship_services.change_placement_status(actor=karim.user, placement=p5, status='ON_HOLD',
                                                    reason='Medical leave for two weeks.')

        # student9 Farhan: final stage, waiting for the company evaluation -----------------------------------
        p9 = self.place(s9, payments, c_delta, start_days_ago=80)
        assign(actor=self.admin, student=s9, university_supervisor=rahman, company_supervisor=c_delta)
        t9 = self.task(rahman, p9, 'Regression suite', 'Automate the checkout regression tests.', -30)
        sub9 = self.submit(s9, t9, 'Automated 42 checkout tests with Selenium; runtime 6 minutes.', days_ago=31)
        task_services.review_submission(actor=rahman.user, submission=sub9, rating='GOOD', comments='Excellent coverage.')
        self.final_report(p9, ['Farhan Islam - QA internship at Delta Fintech.', 'Automation results and recommendations.'])
        evaluation_services.save_marks(actor=rahman.user, placement=p9, component='UNIVERSITY_SUPERVISOR', marks=Decimal('86'))
        evaluation_services.save_marks(actor=rahman.user, placement=p9, component='FINAL_REPORT', marks=Decimal('82'))

        # student10 Lamia: extension with both opinions, ready for admin sign-off ------------------------------
        p10 = self.place(s10, analyst, c_orbit, start_days_ago=60)
        assign(actor=self.admin, student=s10, university_supervisor=rahman, company_supervisor=c_orbit)
        ext = extension_services.request_extension(actor=s10.user, reason='The client extended the dashboard project by '
                                                                         'three weeks and asked me to stay on it.',
                                                   new_end_date=p10.end_date + timedelta(days=21))
        extension_services.give_opinion(actor=rahman.user, req=ext, opinion='RECOMMEND', comments='Good learning opportunity.')
        extension_services.give_opinion(actor=c_orbit.user, req=ext, opinion='RECOMMEND', comments='We need her on the project.')

        # Announcements ---------------------------------------------------------------------------------------
        Announcement.objects.create(title=f'{current.name} internship period', audience='ALL', published_by=self.admin,
                                    body='The internship semester runs until the end of the term. Submit weekly tasks on time; '
                                         'late work is marked as late.')
        Announcement.objects.create(title='Final report template', audience='STUDENTS', published_by=self.admin,
                                    body='Use the department template for your final report and upload it under Results.')
        Announcement.objects.create(title='Grading deadline', audience='UNIVERSITY_SUPERVISORS', published_by=self.admin,
                                    body='Please enter all marks within one week after an internship ends.')
        Announcement.objects.create(title='Company orientation day', audience='COMPANY_SUPERVISORS', published_by=self.admin,
                                    body='Join the online orientation for new company supervisors next Thursday.',
                                    is_published=False)
