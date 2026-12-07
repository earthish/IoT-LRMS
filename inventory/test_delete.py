from django.test import TestCase
from django.urls import reverse

from dashboard import services as dashboard
from issue_requests import services as workflow
from issue_requests.models import IssueRequest
from users.models import User

from .models import Category, Instrument


class DeleteInstrumentTests(TestCase):
    def setUp(self):
        self.student = User.objects.create_user("s@stu.xim.edu.in")
        self.assistant = User.objects.create_user("la@xim.edu.in", role=User.Role.LAB_ASSISTANT)
        self.faculty = User.objects.create_user("f@xim.edu.in", role=User.Role.FACULTY)
        category = Category.objects.create(name="Boards")
        self.uno = Instrument.objects.create(
            name="Uno", category=category, quantity_total=2, quantity_available=2
        )

    def url(self, name):
        return reverse(f"inventory:{name}", args=[self.uno.pk])

    def new_request(self):
        return workflow.create_request(self.student, [(self.uno, 1)], "Class project", "", 7)

    def delete(self):
        self.client.force_login(self.faculty)
        return self.client.post(self.url("delete"), follow=True)

    def test_only_faculty_can_delete_restore_or_list_retired(self):
        for user in (self.student, self.assistant):
            self.client.force_login(user)
            self.assertEqual(self.client.post(self.url("delete")).status_code, 403)
            self.assertEqual(self.client.post(self.url("restore")).status_code, 403)
            self.assertEqual(self.client.get(reverse("inventory:retired")).status_code, 403)
        self.assertTrue(Instrument.objects.filter(pk=self.uno.pk, is_retired=False).exists())

    def test_get_only_asks_for_confirmation(self):
        self.client.force_login(self.faculty)
        self.assertContains(self.client.get(self.url("delete")), "deleted for good")
        self.assertTrue(Instrument.objects.filter(pk=self.uno.pk).exists())

    def test_never_used_instrument_is_deleted(self):
        self.delete()
        self.assertFalse(Instrument.objects.filter(pk=self.uno.pk).exists())

    def test_used_instrument_is_retired_and_waiting_requests_rejected(self):
        req = self.new_request()
        response = self.delete()
        self.assertContains(response, "1 waiting request(s) rejected.")
        self.uno.refresh_from_db()
        req.refresh_from_db()
        self.assertTrue(self.uno.is_retired)
        self.assertEqual(req.status, IssueRequest.Status.REJECTED)
        self.assertIn("removed from the lab inventory", req.rejection_reason)

    def test_refused_while_units_are_issued_and_nothing_changes(self):
        issued = self.new_request()
        workflow.approve(issued, self.assistant)
        workflow.issue(issued, self.assistant)
        waiting = self.new_request()

        response = self.delete()
        self.assertContains(response, "still issued")
        self.uno.refresh_from_db()
        waiting.refresh_from_db()
        self.assertFalse(self.uno.is_retired)
        self.assertEqual(waiting.status, IssueRequest.Status.PENDING)

    def test_retired_is_hidden_and_cannot_be_requested(self):
        self.new_request()
        Instrument.objects.filter(pk=self.uno.pk).update(
            is_retired=True, quantity_available=0, status="maintenance"
        )
        self.uno.refresh_from_db()
        link = f'href="{self.url("detail")}"'

        for user in (self.student, self.assistant):
            self.client.force_login(user)
            self.assertNotContains(self.client.get(reverse("inventory:list")), link)
            self.assertEqual(self.client.get(self.url("detail")).status_code, 404)
        self.assertNotContains(self.client.get(reverse("inventory:maintenance")), link)
        self.assertIn("removed", workflow.request_blocker(self.student, self.uno))
        self.assertEqual(list(dashboard.low_stock_instruments()), [])
        self.assertEqual(dashboard.summary_counts([], [])["maintenance"], 0)

        self.client.force_login(self.faculty)
        self.assertContains(self.client.get(reverse("inventory:retired")), link)
        self.assertContains(self.client.get(self.url("detail")), "This instrument is retired")

    def test_restore(self):
        self.new_request()
        self.delete()
        self.client.post(self.url("restore"))
        self.uno.refresh_from_db()
        self.assertFalse(self.uno.is_retired)
