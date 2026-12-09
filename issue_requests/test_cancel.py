from django.test import TestCase
from django.urls import reverse

from users.models import User

from . import services
from .models import IssueRequest, UsageLog
from .tests import make_instrument


class CancelRequestTests(TestCase):
    def setUp(self):
        self.student = User.objects.create_user("s@stu.xim.edu.in")
        self.other = User.objects.create_user("o@stu.xim.edu.in")
        self.staff = User.objects.create_user("la@xim.edu.in", role=User.Role.LAB_ASSISTANT)
        self.esp = make_instrument("ESP32", available=10, total=10)
        self.dht = make_instrument("DHT22", available=4, total=4)
        self.client.force_login(self.student)

    def new_request(self, user=None):
        return services.create_request(
            user or self.student, [(self.esp, 3), (self.dht, 1)], "Weather station for class", "", 7
        )

    def cancel_url(self, issue_request):
        return reverse("issue_requests:cancel", args=[issue_request.pk])

    def status(self, issue_request):
        issue_request.refresh_from_db()
        return issue_request.status

    # ---- the rule

    def test_student_cancels_pending_request(self):
        req = self.new_request()
        response = self.client.post(self.cancel_url(req))
        self.assertRedirects(response, reverse("issue_requests:list"))
        self.assertEqual(self.status(req), IssueRequest.Status.CANCELLED)
        # One log entry per item, and stock does not change.
        self.assertEqual(UsageLog.objects.filter(action=UsageLog.Action.CANCELLED).count(), 2)
        self.esp.refresh_from_db()
        self.assertEqual(self.esp.quantity_available, 10)

    def test_student_cancels_approved_request(self):
        req = services.approve(self.new_request(), self.staff)
        self.client.post(self.cancel_url(req))
        self.assertEqual(self.status(req), IssueRequest.Status.CANCELLED)

    def test_issued_request_cannot_be_cancelled(self):
        req = services.issue(services.approve(self.new_request(), self.staff), self.staff)
        response = self.client.post(self.cancel_url(req), follow=True)
        self.assertContains(response, "can no longer be cancelled")
        self.assertEqual(self.status(req), IssueRequest.Status.ISSUED)

    def test_cancelled_request_cannot_be_approved_or_issued(self):
        req = services.cancel(self.new_request(), self.student)
        with self.assertRaises(services.RequestError):
            services.approve(req, self.staff)
        with self.assertRaises(services.RequestError):
            services.issue(req, self.staff)

    def test_items_can_be_requested_again_after_cancelling(self):
        services.cancel(self.new_request(), self.student)
        self.assertIsNone(services.request_blocker(self.student, self.esp))

    # ---- who may cancel

    def test_cannot_cancel_someone_elses_request(self):
        req = self.new_request(user=self.other)
        response = self.client.post(self.cancel_url(req))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.status(req), IssueRequest.Status.PENDING)

    def test_staff_cannot_use_the_student_cancel(self):
        req = self.new_request()
        self.client.force_login(self.staff)
        self.assertEqual(self.client.post(self.cancel_url(req)).status_code, 403)
        self.assertEqual(self.status(req), IssueRequest.Status.PENDING)

    def test_cancel_needs_post(self):
        req = self.new_request()
        self.assertEqual(self.client.get(self.cancel_url(req)).status_code, 405)
        self.assertEqual(self.status(req), IssueRequest.Status.PENDING)

    # ---- pages

    def test_button_shown_only_while_cancellable(self):
        pending = self.new_request()
        relay = make_instrument("Relay module", available=5, total=5)
        issued = services.issue(
            services.approve(services.create_request(self.student, [(relay, 1)], "Pump control project", "", 7), self.staff),
            self.staff,
        )
        page = self.client.get(reverse("issue_requests:list"))
        self.assertContains(page, self.cancel_url(pending))
        self.assertNotContains(page, self.cancel_url(issued))

    def test_staff_see_cancelled_requests_in_their_own_filter(self):
        req = services.cancel(self.new_request(), self.student)
        self.client.force_login(self.staff)
        response = self.client.get(reverse("issue_requests:manage_list") + "?status=cancelled")
        self.assertContains(response, req.reference)
        self.assertNotContains(self.client.get(reverse("issue_requests:manage_list")), req.reference)
