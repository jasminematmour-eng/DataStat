import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase

from .testutils import PASSWORD, TempDatasetsMixin, make_dataset, make_user

User = get_user_model()


class RegisterTests(TempDatasetsMixin, TestCase):
    def test_register_creates_account_and_logs_in(self):
        r = self.client.post(
            "/accounts/register/",
            {"username": "nora", "email": "nora@example.com", "password1": PASSWORD, "password2": PASSWORD},
            follow=True,
        )
        self.assertRedirects(r, "/")
        user = User.objects.get(username="nora")
        self.assertTrue(user.check_password(PASSWORD))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
        self.assertContains(r, "Bienvenue")

    def test_duplicate_email_rejected_case_insensitive(self):
        make_user("old", "Nora@Example.com")
        r = self.client.post(
            "/accounts/register/",
            {"username": "nora", "email": "nora@example.COM", "password1": PASSWORD, "password2": PASSWORD},
        )
        self.assertContains(r, "existe déjà")
        self.assertFalse(User.objects.filter(username="nora").exists())

    def test_weak_password_rejected(self):
        r = self.client.post(
            "/accounts/register/",
            {"username": "nora", "email": "n@example.com", "password1": "12345678", "password2": "12345678"},
        )
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(username="nora").exists())

    def test_password_mismatch_rejected(self):
        r = self.client.post(
            "/accounts/register/",
            {"username": "nora", "email": "n@example.com", "password1": PASSWORD, "password2": PASSWORD + "x"},
        )
        self.assertFalse(User.objects.filter(username="nora").exists())
        self.assertEqual(r.status_code, 200)

    def test_logged_in_user_is_redirected_away(self):
        self.client.force_login(make_user("u"))
        self.assertRedirects(self.client.get("/accounts/register/"), "/")


class LoginLogoutTests(TempDatasetsMixin, TestCase):
    def setUp(self):
        self.user = make_user("alice")

    def test_login_ok(self):
        r = self.client.post("/accounts/login/", {"username": "alice", "password": PASSWORD})
        self.assertRedirects(r, "/")

    def test_login_wrong_password(self):
        r = self.client.post("/accounts/login/", {"username": "alice", "password": "nope"})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_respects_next(self):
        ds = make_dataset(self.user)
        r = self.client.post(f"/accounts/login/?next=/datasets/{ds.pk}/", {"username": "alice", "password": PASSWORD})
        self.assertRedirects(r, f"/datasets/{ds.pk}/")

    def test_logout_requires_post_and_ends_session(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get("/accounts/logout/").status_code, 405)
        r = self.client.post("/accounts/logout/")
        self.assertRedirects(r, "/accounts/login/")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_required_everywhere(self):
        ds = make_dataset(self.user)
        for url in ("/", "/history/", f"/datasets/{ds.pk}/"):
            with self.subTest(url=url):
                r = self.client.get(url)
                self.assertRedirects(r, f"/accounts/login/?next={url}")
        for url in ("/datasets/new/", f"/datasets/{ds.pk}/delete/"):
            with self.subTest(url=url):
                r = self.client.post(url, {})
                self.assertEqual(r.status_code, 302)
                self.assertTrue(r["Location"].startswith("/accounts/login/"))
        self.assertTrue(type(ds).objects.filter(pk=ds.pk).exists())


class PasswordResetTests(TempDatasetsMixin, TestCase):
    def setUp(self):
        self.user = make_user("alice", "alice@example.com")

    def _link_from_mail(self):
        self.assertEqual(len(mail.outbox), 1)
        match = re.search(r"https?://\S+/accounts/reset/\S+", mail.outbox[0].body)
        self.assertIsNotNone(match, mail.outbox[0].body)
        return match.group(0)

    def test_full_reset_flow(self):
        r = self.client.post("/accounts/password_reset/", {"email": "alice@example.com"})
        self.assertRedirects(r, "/accounts/password_reset/done/")
        self.assertIn("StatLab", mail.outbox[0].subject)
        link = self._link_from_mail()

        path = link.split("testserver", 1)[1]
        r = self.client.get(path, follow=True)
        self.assertContains(r, "Nouveau mot de passe")
        set_url = r.redirect_chain[-1][0]
        new_password = "Un-Autre-Mdp-Solide-77"
        r = self.client.post(set_url, {"new_password1": new_password, "new_password2": new_password})
        self.assertRedirects(r, "/accounts/reset/done/")

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))
        self.assertTrue(self.client.login(username="alice", password=new_password))

        # le lien est à usage unique
        r = self.client.get(path, follow=True)
        self.assertContains(r, "Lien invalide")

    def test_unknown_email_gives_same_answer_and_sends_nothing(self):
        r = self.client.post("/accounts/password_reset/", {"email": "ghost@example.com"})
        self.assertRedirects(r, "/accounts/password_reset/done/")
        self.assertEqual(len(mail.outbox), 0)

    def test_password_change(self):
        self.client.force_login(self.user)
        new_password = "Encore-Un-Mdp-Solide-55"
        r = self.client.post(
            "/accounts/password_change/",
            {"old_password": PASSWORD, "new_password1": new_password, "new_password2": new_password},
        )
        self.assertRedirects(r, "/accounts/password_change/done/")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))
