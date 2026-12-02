"""Text for the public pages (home, About, FAQ). Kept here so the home page and the FAQ page never disagree.

Every statement below describes behaviour the system already enforces (README "How it works" and business rules).
"""

FAQ_GROUPS = [
    ('Getting started', [
        ('Who can use the system?',
         'Students, university supervisors, company supervisors and the university admin. Each role sees only its own pages and what it needs to do next.'),
        ('Do I need approval before I can log in?',
         'Yes. Accounts and companies are approved by the university admin, and nobody can log in before approval. You can register at any time and you are notified once you are approved.'),
        ('Can anyone register?',
         'The admin can open or close registration separately for students, university supervisors and companies. If a form is closed, the register page says so.'),
        ('What should I do after my account is approved?',
         'Log in and complete My Profile. Students add their skills and CV, because the match score for each internship is based on the profile.'),
    ]),
    ('For students', [
        ('How are internships matched to me?',
         'When you search, each open post shows an AI match score based on your profile, and you can see recommendations. Companies see their applicants ranked in the same way and then shortlist them.'),
        ('What happens after a company selects me?',
         'Selection creates your placement. The admin then assigns a university supervisor and a company supervisor, and you can submit your project proposal.'),
        ('How does the proposal work?',
         'You submit a proposal to your university supervisor, who either approves it or asks for a revision. You revise and resubmit until it is approved. A proposal needs an assigned supervisor first.'),
        ('How do the weekly tasks work?',
         'Your university supervisor assigns a task with a deadline and you submit your work. Your company supervisor comments, your university supervisor rates it Good, Satisfactory or Bad, and you read both reviews.'),
        ('Can I meet my supervisors?',
         'Yes. You request a meeting, the supervisor schedules it with a link, and you accept it. This is available any time until the internship is finished.'),
        ('What if I need more time?',
         'Request an extension in the portal. The company supervisor and the university supervisor give their opinions, and the admin makes the decision.'),
        ('How do I get my certificate?',
         'The company supervisor issues it after giving the final evaluation. You then see your results and certificate in the portal.'),
    ]),
    ('For companies and supervisors', [
        ('How does a company join?',
         'A company supervisor registers the company, and the university admin approves the account and the company before anything can be posted.'),
        ('Can the system help write an internship post?',
         'Yes. You can draft the post with AI help and then edit it. AI drafting can be turned off by the admin, and match scores always work either way.'),
        ('How many students can a university supervisor take?',
         'Each supervisor has a student limit. New supervisors get the default limit set by the admin, and the admin can change it for a person.'),
        ('When can an internship be marked complete?',
         'Only when every mark is in. After that the internship becomes read-only. Either the university supervisor or the admin completes it.'),
    ]),
    ('Accounts, files and privacy', [
        ('Will I be told when something needs my attention?',
         'Every hand-off sends a dashboard notification and an email, so you do not need to keep checking. The admin can switch email notifications off, but dashboard alerts stay on.'),
        ('Is there a limit on uploads?',
         'Yes. The admin sets the largest file size. The upload form tells you the limit if a file is too big.'),
        ('What is shown on the public intern page?',
         'Approved companies and the intern stories that students chose to publish. Private details appear only when the student opts in. The admin can hide a story.'),
        ('Who can see my work?',
         'You, your assigned supervisors and the admin. A company can see your profile and CV when you apply to it. Uploaded files are never public: access is checked on every download.'),
    ]),
]

# The five shown on the home page.
HOME_FAQ_KEYS = (
    'Who can use the system?',
    'Do I need approval before I can log in?',
    'How are internships matched to me?',
    'What if I need more time?',
    'What is shown on the public intern page?',
)


def home_faqs():
    wanted = {q: a for _group, items in FAQ_GROUPS for q, a in items}
    return [(q, wanted[q]) for q in HOME_FAQ_KEYS]


# About page: the order of steps, in plain words (README "How it works").
STEPS = [
    ('Set up', 'Admin', 'The admin sets the system up once: departments, the current semester and the grading weights, which must add up to 100%.'),
    ('Join', 'Everyone', 'Companies, students and university supervisors register, and the admin approves each account and company. Everyone then completes their profile.'),
    ('Hire', 'Company and student', 'The company posts an internship, students search and apply, the company reads its applicants by match score, shortlists, and selects. Selection is the placement.'),
    ('Assign', 'Admin', 'The admin assigns a university supervisor and a company supervisor to each placement, with suggestions to help choose.'),
    ('Propose', 'Student and university supervisor', 'The student submits a project proposal. The supervisor approves it or asks for a revision.'),
    ('Weekly work', 'All three', 'Each week a task is assigned, the student submits work, the company supervisor comments and the university supervisor rates it.'),
    ('Finish', 'All three', 'The student uploads a final report. Marks and the final evaluation are entered, the certificate is issued, and the internship is completed and becomes read-only.'),
    ('After', 'Admin and public', 'Students can publish a story on the public page, and the admin has reports, an audit trail and backups.'),
]


# Photographs on the landing page (static/img/photos). All from Wikimedia Commons; keep in step with the files.
PHOTOS = [
    ('Home, top of page', 'WTC02394', 'waketechcc', 'CC0 1.0', 'https://commons.wikimedia.org/wiki/File:WTC02394_(53115976665).jpg'),
    ('Home, support section', 'WTC02396', 'waketechcc', 'CC0 1.0', 'https://commons.wikimedia.org/wiki/File:WTC02396_(53115976635).jpg'),
    ('Home, roles section', 'Students walking towards Komaba Campus, University of Tokyo', 'Tokyo538', 'CC0 1.0',
     'https://commons.wikimedia.org/wiki/File:Students_walking_towards_Komaba_Campus,_University_of_Tokyo.jpg'),
    ('Footer band', 'Student on the green - laptop-1', 'University of the Fraser Valley', 'CC BY 2.0',
     'https://commons.wikimedia.org/wiki/File:Student_on_the_green_-_laptop-1_(25812934293).jpg'),
]
