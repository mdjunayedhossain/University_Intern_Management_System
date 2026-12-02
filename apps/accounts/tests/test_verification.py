"""Forgot password, change password with email code, profile pictures, branded emails (FB-006)."""

import re
import shutil
import tempfile

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts import verification
from apps.accounts.models import VerificationCode
from apps.core.tests import factories as f
from apps.reports.models import AuditEvent

LOCMEM = override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
TMP_MEDIA = tempfile.mkdtemp()
PNG = bytes.fromhex('89504e470d0a1a0a') + b'\x00' * 64


def last_code():
    return re.search(r'\b(\d{6})\b', mail.outbox[-1].body).group(1)


@LOCMEM
class TestForgotPassword(TestCase):
    def setUp(self):
        self.user = f.user(email='ayesha@example.edu')

    def test_full_reset_flow_with_branded_email(self):
        resp = self.client.post(reverse('accounts:forgot_password'), {'email': 'Ayesha@Example.edu'})
        self.assertRedirects(resp, reverse('accounts:reset_password'))
        msg = mail.outbox[-1]
        self.assertIn('password reset code', msg.subject)
        self.assertEqual(msg.alternatives[0][1], 'text/html')
        self.assertIn('Internship Office', msg.body)
        self.assertNotIn(last_code(), VerificationCode.objects.get().code_hash)  # stored hashed only
        resp = self.client.post(reverse('accounts:reset_password'), {'code': last_code(), 'new_password1': 'New-Pass-2027!',
                                                                     'new_password2': 'New-Pass-2027!'})
        self.assertRedirects(resp, reverse('accounts:login'))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('New-Pass-2027!'))
        self.assertTrue(AuditEvent.objects.filter(action='PASSWORD_RESET').exists())

    def test_unknown_email_gets_same_answer_and_no_mail(self):
        resp = self.client.post(reverse('accounts:forgot_password'), {'email': 'nobody@example.edu'}, follow=True)
        self.assertContains(resp, 'If an account exists for that email')
        self.assertEqual(len(mail.outbox), 0)

    def test_wrong_code_limited_attempts_and_single_use(self):
        verification.issue_code(self.user, 'PASSWORD_RESET')
        code = last_code()
        wrong = '000000' if code != '000000' else '111111'
        for _ in range(verification.MAX_ATTEMPTS):
            with self.assertRaises(Exception):
                verification.use_code(self.user, 'PASSWORD_RESET', wrong)
        with self.assertRaises(Exception):  # locked after too many attempts, even with the right code
            verification.use_code(self.user, 'PASSWORD_RESET', code)

    def test_code_reusable_never_and_resend_throttled(self):
        verification.issue_code(self.user, 'PASSWORD_RESET')
        code = last_code()
        verification.use_code(self.user, 'PASSWORD_RESET', code)
        with self.assertRaises(Exception):
            verification.use_code(self.user, 'PASSWORD_RESET', code)
        with self.assertRaises(Exception):  # less than a minute since the last code
            verification.issue_code(self.user, 'PASSWORD_RESET')

    @override_settings(DEBUG=True)
    def test_demo_addresses_show_code_only_in_debug(self):
        demo = f.user(email='demo@demo.uims.local')
        sent, dev_code = verification.issue_code(demo, 'PASSWORD_RESET')
        self.assertFalse(sent)
        self.assertRegex(dev_code, r'^\d{6}$')
        self.assertEqual(len(mail.outbox), 0)


@LOCMEM
class TestChangePasswordWithCode(TestCase):
    def test_code_required_before_change(self):
        user = f.user(email='rafi@example.edu')
        self.client.login(username=user.username, password=f.PASSWORD)
        data = {'code': '123456', 'new_password1': 'Another-Pass-2027', 'new_password2': 'Another-Pass-2027'}
        resp = self.client.post(reverse('profiles:change_password'), data)
        self.assertEqual(resp.status_code, 200)  # no code issued: refused
        user.refresh_from_db()
        self.assertFalse(user.check_password('Another-Pass-2027'))
        self.client.post(reverse('profiles:change_password'), {'action': 'send'})
        data['code'] = last_code()
        resp = self.client.post(reverse('profiles:change_password'), data)
        self.assertRedirects(resp, reverse('profiles:my_profile'))
        user.refresh_from_db()
        self.assertTrue(user.check_password('Another-Pass-2027'))
        self.assertEqual(self.client.get(reverse('core:dashboard')).status_code, 409)  # still logged in (no role profile)


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class TestProfilePicture(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def post_profile(self, user, upload):
        return self.client.post(reverse('profiles:my_profile'), {
            'user-first_name': 'A', 'user-last_name': 'B', 'user-email': user.email, 'user-phone': '',
            'user-avatar': upload})

    def test_upload_view_and_reject_fake_images(self):
        admin = f.admin_user()
        self.client.login(username=admin.username, password=f.PASSWORD)
        resp = self.post_profile(admin, SimpleUploadedFile('me.png', PNG, content_type='image/png'))
        self.assertRedirects(resp, reverse('profiles:my_profile'))
        admin.refresh_from_db()
        self.assertTrue(admin.avatar)
        url = reverse('core:file_download', args=['avatar', admin.pk])
        self.assertEqual(self.client.get(url)['Content-Type'], 'image/png')
        resp = self.post_profile(admin, SimpleUploadedFile('fake.png', b'<script>alert(1)</script>', content_type='image/png'))
        self.assertContains(resp, 'not a JPG, PNG or WebP image')
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)  # login required
