from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from inventory.models import Category, Instrument
from users.models import User

from . import services
from .models import IssueRequest, UsageLog

ACTIONS = ("approve", "reject", "issue", "return")


class StaffPagesTests(TestCase):
    def setUp(self):
        self.student = User.objects.create_user("s@stu.xim.edu.in")
        self.assistant = User.objects.create_user("la@xim.edu.in", role=User.Role.LAB_ASSISTANT)
        self.faculty = User.objects.create_user("f@xim.edu.in", role=User.Role.FACULTY)
        category = Category.objects.create(name="Boards")
        self.esp = Instrument.objects.create(
            name="ESP32", category=category, quantity_total=10, quantity_available=10
        )
        self.req = services.create_request(self.student, [(self.esp, 3)], "Class project", "", 7)

    def url(self, name):
        return reverse(f"issue_requests:{name}", args=[self.req.pk])

    def post(self, name, data=None):
        response = self.client.post(self.url(name), data or {}, follow=True)
        self.req.refresh_from_db()
        return response

    def stock(self):
        self.esp.refresh_from_db()
        return self.esp.quantity_available

    def test_anonymous_is_sent_to_login(self):
        for url in (reverse("issue_requests:manage_list"), self.url("manage_detail")):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn("/accounts/login/", response["Location"])

    def test_student_is_forbidden_everywhere(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("issue_requests:manage_list")).status_code, 403)
        self.assertEqual(self.client.get(self.url("manage_detail")).status_code, 403)
        for action in ACTIONS:
            self.assertEqual(self.client.post(self.url(action)).status_code, 403)
        self.req.refresh_from_db()
        self.assertEqual(self.req.status, IssueRequest.Status.PENDING)

    def test_lab_assistant_and_faculty_can_open_both_pages(self):
        for user in (self.assistant, self.faculty):
            self.client.force_login(user)
            self.assertContains(
                self.client.get(reverse("issue_requests:manage_list")), self.req.reference
            )
            self.assertContains(self.client.get(self.url("manage_detail")), "Class project")

    def test_actions_refuse_get(self):
        self.client.force_login(self.assistant)
        for action in ACTIONS:
            self.assertEqual(self.client.get(self.url(action)).status_code, 405)

    def test_approve_issue_return_with_condition_notes(self):
        self.client.force_login(self.assistant)
        self.post("approve")
        self.assertEqual(self.req.status, IssueRequest.Status.APPROVED)
        self.assertEqual(self.req.reviewed_by, self.assistant)

        self.post("issue", {"condition": "All boards boot"})
        self.assertEqual(self.req.status, IssueRequest.Status.ISSUED)
        self.assertEqual(self.req.condition_on_issue, "All boards boot")
        self.assertEqual(self.stock(), 7)

        self.post("return", {"condition": "One pin bent"})
        self.assertEqual(self.req.status, IssueRequest.Status.RETURNED)
        self.assertEqual(self.req.condition_on_return, "One pin bent")
        self.assertEqual(self.stock(), 10)

    def test_empty_condition_keeps_an_earlier_note(self):
        services.approve(self.req, self.assistant)
        IssueRequest.objects.filter(pk=self.req.pk).update(condition_on_issue="Typed in admin")
        services.issue(self.req, self.assistant)
        self.req.refresh_from_db()
        self.assertEqual(self.req.condition_on_issue, "Typed in admin")

    def test_reject_needs_a_reason_and_logs_it(self):
        self.client.force_login(self.assistant)
        response = self.post("reject", {"reason": "  "})
        self.assertContains(response, "Give a reason for rejecting.")
        self.assertEqual(self.req.status, IssueRequest.Status.PENDING)

        self.post("reject", {"reason": "Needed for an exam"})
        self.assertEqual(self.req.status, IssueRequest.Status.REJECTED)
        log = UsageLog.objects.get(action="rejected")
        self.assertIn("Needed for an exam", log.note)

    def test_wrong_status_shows_an_error_and_changes_nothing(self):
        self.client.force_login(self.assistant)
        response = self.post("issue")  # still pending
        self.assertContains(response, "this action does not apply")
        self.assertEqual(self.req.status, IssueRequest.Status.PENDING)
        self.assertEqual(self.stock(), 10)

    def test_filters(self):
        self.client.force_login(self.assistant)
        list_url = reverse("issue_requests:manage_list")
        self.assertContains(self.client.get(list_url), self.req.reference)  # default: pending
        self.assertNotContains(self.client.get(list_url + "?status=issued"), self.req.reference)

        services.approve(self.req, self.assistant)
        services.issue(self.req, self.assistant)
        self.assertNotContains(self.client.get(list_url + "?status=overdue"), self.req.reference)
        IssueRequest.objects.filter(pk=self.req.pk).update(
            due_at=timezone.now() - timedelta(days=1)
        )
        self.assertContains(self.client.get(list_url + "?status=overdue"), self.req.reference)
        self.assertContains(self.client.get(list_url + "?status=all"), self.req.reference)

    def test_navbar_and_dashboard_link_to_staff_pages(self):
        list_url = reverse("issue_requests:manage_list")
        self.client.force_login(self.student)
        self.assertNotContains(self.client.get(reverse("home")), list_url)

        self.client.force_login(self.assistant)
        self.assertContains(self.client.get(reverse("home")), f'href="{list_url}"')
        dashboard = self.client.get(reverse("dashboard:index"))
        for status in ("pending", "issued", "overdue"):
            self.assertContains(dashboard, f"{list_url}?status={status}")
        self.assertNotContains(dashboard, "/admin/issue_requests/")
