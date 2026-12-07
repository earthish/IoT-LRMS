from django.test import TestCase
from django.urls import reverse

from issue_requests import services as workflow
from issue_requests.models import IssueRequest, UsageLog
from users.models import User

from .models import Category, Instrument


class MaintenanceTests(TestCase):
    def setUp(self):
        self.student = User.objects.create_user("s@stu.xim.edu.in")
        self.other = User.objects.create_user("o@stu.xim.edu.in")
        self.assistant = User.objects.create_user("la@xim.edu.in", role=User.Role.LAB_ASSISTANT)
        category = Category.objects.create(name="Boards")
        self.uno = Instrument.objects.create(
            name="Arduino Uno", category=category, quantity_total=10, quantity_available=10
        )
        self.relay = Instrument.objects.create(
            name="Relay", category=category, quantity_total=10, quantity_available=10
        )

    def new_request(self, instruments, user=None):
        items = [(instrument, 1) for instrument in instruments]
        return workflow.create_request(user or self.student, items, "Class project", "", 7)

    def post(self, name, instrument=None):
        url = reverse(f"inventory:{name}", args=[(instrument or self.uno).pk])
        return self.client.post(url, follow=True)

    def status_of(self, obj):
        obj.refresh_from_db()
        return obj.status

    def test_students_and_visitors_are_kept_out(self):
        page = reverse("inventory:maintenance")
        self.assertEqual(self.client.get(page).status_code, 302)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(page).status_code, 403)
        self.assertEqual(self.post("maintenance_start").status_code, 403)
        self.assertEqual(self.post("maintenance_end").status_code, 403)
        self.assertEqual(self.status_of(self.uno), Instrument.Status.AVAILABLE)

    def test_get_changes_nothing(self):
        self.client.force_login(self.assistant)
        url = reverse("inventory:maintenance_start", args=[self.uno.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.status_of(self.uno), Instrument.Status.AVAILABLE)

    def test_start_rejects_pending_and_approved_but_not_issued(self):
        issued = self.new_request([self.uno])
        workflow.approve(issued, self.assistant)
        workflow.issue(issued, self.assistant)
        pending = self.new_request([self.uno])
        approved = self.new_request([self.uno], user=self.other)
        workflow.approve(approved, self.assistant)
        unrelated = self.new_request([self.relay])

        self.client.force_login(self.assistant)
        response = self.post("maintenance_start")

        self.assertContains(response, "2 waiting request(s) rejected.")
        self.assertEqual(self.status_of(self.uno), Instrument.Status.MAINTENANCE)
        self.assertEqual(self.status_of(pending), IssueRequest.Status.REJECTED)
        self.assertEqual(self.status_of(approved), IssueRequest.Status.REJECTED)
        self.assertEqual(self.status_of(issued), IssueRequest.Status.ISSUED)
        self.assertEqual(self.status_of(unrelated), IssueRequest.Status.PENDING)
        self.assertEqual(pending.rejection_reason, "Arduino Uno is under maintenance.")
        self.assertEqual(UsageLog.objects.filter(action="rejected").count(), 2)
        self.uno.refresh_from_db()
        self.assertEqual(self.uno.quantity_available, 9)  # only the issued unit is out

    def test_request_with_other_items_is_rejected_whole_and_student_sees_why(self):
        both = self.new_request([self.uno, self.relay])
        self.client.force_login(self.assistant)
        self.post("maintenance_start")
        self.assertEqual(self.status_of(both), IssueRequest.Status.REJECTED)

        self.client.force_login(self.student)
        response = self.client.get(reverse("issue_requests:list"))
        self.assertContains(response, "Arduino Uno is under maintenance.")
        self.assertContains(response, "please request the other items again")

    def test_end_makes_it_available_and_requests_stay_rejected(self):
        pending = self.new_request([self.uno])
        self.client.force_login(self.assistant)
        self.post("maintenance_start")
        self.post("maintenance_end")
        self.assertEqual(self.status_of(self.uno), Instrument.Status.AVAILABLE)
        self.assertEqual(self.status_of(pending), IssueRequest.Status.REJECTED)

    def test_end_does_not_overwrite_another_status(self):
        Instrument.objects.filter(pk=self.uno.pk).update(status=Instrument.Status.RESERVED)
        self.client.force_login(self.assistant)
        self.post("maintenance_end")
        self.assertEqual(self.status_of(self.uno), Instrument.Status.RESERVED)

    def test_cannot_issue_an_instrument_under_maintenance(self):
        approved = self.new_request([self.uno])
        workflow.approve(approved, self.assistant)
        # Status changed without going through the maintenance rule.
        Instrument.objects.filter(pk=self.uno.pk).update(status=Instrument.Status.MAINTENANCE)
        with self.assertRaises(workflow.RequestError):
            workflow.issue(approved, self.assistant)

    def test_page_warns_about_waiting_requests(self):
        self.new_request([self.uno])
        self.client.force_login(self.assistant)
        response = self.client.get(reverse("inventory:maintenance"))
        self.assertContains(response, "1 waiting request will be rejected")

    def test_admin_change_to_maintenance_also_rejects(self):
        pending = self.new_request([self.uno])
        self.client.force_login(self.assistant)
        url = reverse("admin:inventory_instrument_change", args=[self.uno.pk])
        # Lab assistants can change only the status in the admin.
        self.client.post(url, {"status": Instrument.Status.MAINTENANCE})
        self.assertEqual(self.status_of(self.uno), Instrument.Status.MAINTENANCE)
        self.assertEqual(self.status_of(pending), IssueRequest.Status.REJECTED)

    def test_dashboard_tile_links_to_the_page(self):
        self.client.force_login(self.assistant)
        response = self.client.get(reverse("dashboard:index"))
        self.assertContains(response, f'href="{reverse("inventory:maintenance")}"')
