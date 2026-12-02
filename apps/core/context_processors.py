"""Role menus for the app shell sidebar (DESIGN.md §2.2, NF6)."""

from django.urls import NoReverseMatch, reverse

# (label, url name, icon, group)
MENUS = {
    'STUDENT': [
        ('Dashboard', 'core:dashboard', 'dashboard', ''),
        ('Internships', 'internships:search', 'search', 'Internship'),
        ('My Applications', 'internships:my_applications', 'inbox', 'Internship'),
        ('Proposal', 'proposals:my_proposals', 'file', 'Internship'),
        ('Tasks', 'tasks:student_tasks', 'check', 'Internship'),
        ('Meetings & Calendar', 'meetings:calendar', 'calendar', 'Internship'),
        ('Extension', 'extensions:my_extensions', 'clock', 'Internship'),
        ('Results', 'evaluations:student_result', 'award', 'Internship'),
        ('Notifications', 'notifications:list', 'bell', 'Account'),
        ('Public Intern Page', 'core:public_page', 'globe', 'Account'),
        ('My Profile', 'profiles:my_profile', 'user', 'Account'),
    ],
    'UNIVERSITY_SUPERVISOR': [
        ('Dashboard', 'core:dashboard', 'dashboard', ''),
        ('My Students', 'profiles:my_students', 'users', 'Supervision'),
        ('Proposals', 'proposals:queue', 'file', 'Supervision'),
        ('Tasks', 'tasks:supervisor_tasks', 'check', 'Supervision'),
        ('Meetings & Calendar', 'meetings:calendar', 'calendar', 'Supervision'),
        ('Extensions', 'extensions:supervisor_list', 'clock', 'Supervision'),
        ('Grading', 'evaluations:grading_list', 'award', 'Supervision'),
        ('Notifications', 'notifications:list', 'bell', 'Account'),
        ('My Profile', 'profiles:my_profile', 'user', 'Account'),
    ],
    'COMPANY_SUPERVISOR': [
        ('Dashboard', 'core:dashboard', 'dashboard', ''),
        ('Company Profile', 'profiles:company_profile', 'building', 'Company'),
        ('Internship Posts', 'internships:company_posts', 'briefcase', 'Company'),
        ('Applicants', 'internships:company_applicants', 'inbox', 'Company'),
        ('Interns', 'internships:company_interns', 'users', 'Company'),
        ('Meetings & Calendar', 'meetings:calendar', 'calendar', 'Company'),
        ('Extensions', 'extensions:supervisor_list', 'clock', 'Company'),
        ('History', 'internships:history', 'archive', 'Company'),
        ('Notifications', 'notifications:list', 'bell', 'Account'),
        ('My Profile', 'profiles:my_profile', 'user', 'Account'),
    ],
    'ADMIN': [
        ('Dashboard', 'core:dashboard', 'dashboard', ''),
        ('Users', 'accounts:user_list', 'users', 'People'),
        ('Company Requests', 'profiles:company_requests', 'building', 'People'),
        ('Assignments', 'profiles:assignments', 'link', 'People'),
        ('Placements', 'internships:placement_list', 'briefcase', 'Internships'),
        ('Semester & Grading', 'core:semester_list', 'sliders', 'Internships'),
        ('Extensions', 'extensions:admin_list', 'clock', 'Internships'),
        ('Reports & Analytics', 'reports:analytics', 'chart', 'Insight'),
        ('Audit Trail', 'reports:audit_trail', 'shield', 'Insight'),
        ('Backups', 'reports:backups', 'database', 'Insight'),
        ('Announcements', 'core:announcement_list', 'megaphone', 'Insight'),
        ('Settings', 'core:site_settings', 'settings', 'Account'),
        ('Notifications', 'notifications:list', 'bell', 'Account'),
        ('My Profile', 'profiles:my_profile', 'user', 'Account'),
    ],
}


def build_menu(user, current_path):
    items = []
    for label, url_name, icon, group in MENUS.get(user.role, []):
        try:
            url = reverse(url_name)
        except NoReverseMatch:
            continue
        if url == '/dashboard/':
            active = current_path == url
        else:
            active = current_path.startswith(url)
        items.append({'label': label, 'url': url, 'icon': icon, 'group': group, 'active': active})
    # Only the most specific match stays active.
    active_items = [i for i in items if i['active']]
    if len(active_items) > 1:
        best = max(active_items, key=lambda i: len(i['url']))
        for item in active_items:
            item['active'] = item is best
    return items


def navigation(request):
    from .site import site_settings
    site = site_settings()
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated or not user.is_approved:
        return {'app_shell': False, 'portal': site}
    menu = build_menu(user, request.path)
    groups = []
    for item in menu:
        if not groups or groups[-1]['name'] != item['group']:
            groups.append({'name': item['group'], 'items': []})
        groups[-1]['items'].append(item)
    current = next((i for i in menu if i['active']), None)
    from .models import Semester
    return {'app_shell': True, 'menu_groups': groups, 'current_menu_item': current, 'portal': site,
            'current_semester': Semester.objects.filter(is_current=True).first()}
