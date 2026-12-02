"""Public pages: home, About, FAQ, Contact, Privacy, Terms render for visitors; the contact form sends one email."""

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.core.models import SiteSettings


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class TestPublicPages(TestCase):
    def test_pages_render_for_visitors(self):
        for name in ('core:home', 'core:about', 'core:faq', 'core:contact', 'core:privacy', 'core:terms', 'core:credits'):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'lp-nav')

    def test_home_links_to_the_other_public_pages(self):
        html = self.client.get(reverse('core:home')).content.decode()
        for name in ('core:about', 'core:faq', 'core:contact', 'core:privacy', 'core:terms'):
            self.assertIn(reverse(name), html)

    def test_faq_groups_are_shown(self):
        self.assertContains(self.client.get(reverse('core:faq')), 'What if I need more time?')

    def _settings(self, email):
        site = SiteSettings.load()
        site.support_email = email
        site.save()

    def test_contact_without_support_email_explains_why(self):
        self._settings('')
        response = self.client.get(reverse('core:contact'))
        self.assertContains(response, 'Messages are not available yet')
        self.client.post(reverse('core:contact'), {'name': 'A', 'email': 'a@x.org', 'subject': 'Hi', 'message': 'Hello'})
        self.assertEqual(len(mail.outbox), 0)

    def test_contact_sends_one_email_with_reply_to(self):
        self._settings('office@uni.test')
        data = {'name': 'Ayesha', 'email': 'ayesha@x.org', 'subject': 'Account\nBcc: evil@x.org', 'message': 'I cannot log in.'}
        response = self.client.post(reverse('core:contact'), data)
        self.assertRedirects(response, reverse('core:contact'))
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ['office@uni.test'])
        self.assertEqual(sent.reply_to, ['ayesha@x.org'])
        self.assertNotIn('\n', sent.subject)

    def test_contact_cooldown_blocks_a_second_message(self):
        self._settings('office@uni.test')
        data = {'name': 'A', 'email': 'a@x.org', 'subject': 'One', 'message': 'First'}
        self.client.post(reverse('core:contact'), data)
        self.client.post(reverse('core:contact'), {**data, 'subject': 'Two'})
        self.assertEqual(len(mail.outbox), 1)

    def test_contact_honeypot_rejects_bots(self):
        self._settings('office@uni.test')
        self.client.post(reverse('core:contact'), {'name': 'Bot', 'email': 'b@x.org', 'subject': 'Buy', 'message': 'Spam', 'website': 'http://spam'})
        self.assertEqual(len(mail.outbox), 0)
