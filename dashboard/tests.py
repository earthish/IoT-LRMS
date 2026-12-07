from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from inventory.models import Category, Instrument
from issue_requests import services as workflow
from issue_requests.models import IssueRequest
from users.models import User

from . import services


def make_instrument(name, available=10, total=10, **kwargs):
    category, _ = Category.objects.get_or_create(name="Sensors")
    return Instrument.objects.create(
        name=name, category=category, quantity_available=available, quantity_total=total, **kwargs
    )


class DashboardTestBase(TestCase):
    def setUp(self):
        self.student = User.objects.create_user("s@stu.xim.edu.in")
        self.assistant = User.objects.create_user("la@xim.edu.in", role=User.Role.LAB_ASSISTANT)
        self.faculty = User.objects.create_user("f@xim.edu.in", role=User.Role.FACULTY)
        self.esp = make_instrument("ESP32")

    def issued_request(self, instrument=None, quantity=2):
        """A request that has gone all the way to 'issued'."""
        req = workflow.create_request(
            self.student, [(instrument or self.esp, quantity)], "Project work", "", 7
        )
        workflow.approve(req, self.assistant)
        workflow.issue(req, self.assistant)
        req.refresh_from_db()
        return req


class AccessTests(DashboardTestBase):
    url = "/dashboard/"

    def test_anonymous_is_sent_to_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_student_is_forbidden(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_lab_assistant_and_faculty_can_open_it(self):
        for user in (self.assistant, self.faculty):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_superuser_can_open_it(self):
        admin = User.objects.create_superuser("root@xim.edu.in", "pw")
        self.client.force_login(admin)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_navbar_link_only_for_staff(self):
        link = f'href="{reverse("dashboard:index")}"'
        self.client.force_login(self.student)
        self.assertNotContains(self.client.get(reverse("home")), link)
        self.client.force_login(self.assistant)
        self.assertContains(self.client.get(reverse("home")), link)


class ServiceTests(DashboardTestBase):
    def test_overdue_only_lists_issued_requests_past_due(self):
        late = self.issued_request()
        IssueRequest.objects.filter(pk=late.pk).update(due_at=timezone.now() - timedelta(days=3))
        self.issued_request()  # issued but not due yet
        self.assertEqual([r.pk for r in services.overdue_requests()], [late.pk])

    def test_returned_request_is_not_overdue(self):
        req = self.issued_request()
        workflow.mark_returned(req, self.assistant)
        IssueRequest.objects.filter(pk=req.pk).update(due_at=timezone.now() - timedelta(days=3))
        self.assertEqual(list(services.overdue_requests()), [])

    def test_low_stock_uses_the_inventory_rule_and_skips_bookable(self):
        make_instrument("Empty", available=0, total=10)
        make_instrument("Few", available=3, total=50)  # 3 or fewer units
        make_instrument("Fifth", available=20, total=100)  # exactly 20%
        make_instrument("Fine", available=21, total=100)
        make_instrument("Printer", available=0, total=1, is_bookable=True)
        names = [i.name for i in services.low_stock_instruments()]
        self.assertEqual(names, ["Empty", "Few", "Fifth"])

    def test_summary_counts(self):
        servo = make_instrument("Servo")
        pending = workflow.create_request(self.student, [(servo, 1)], "x", "", 7)
        late = self.issued_request()
        IssueRequest.objects.filter(pk=late.pk).update(due_at=timezone.now() - timedelta(days=1))
        make_instrument("Broken", status=Instrument.Status.MAINTENANCE)
        make_instrument("Empty", available=0, total=5)
        counts = services.summary_counts(
            list(services.overdue_requests()), list(services.low_stock_instruments())
        )
        self.assertEqual(
            counts, {"pending": 1, "issued": 1, "overdue": 1, "maintenance": 1, "low_stock": 1}
        )
        self.assertEqual(pending.status, IssueRequest.Status.PENDING)

    def test_top_instruments_sums_units_and_ignores_unissued(self):
        dht = make_instrument("DHT22")
        self.issued_request(self.esp, quantity=5)
        self.issued_request(dht, quantity=2)
        # A pending request has not been handed out, so it does not count.
        workflow.create_request(self.student, [(dht, 4)], "x", "", 7)
        top = services.top_instruments()
        self.assertEqual([(r["name"], r["total"]) for r in top], [("ESP32", 5), ("DHT22", 2)])
        self.assertEqual([r["percent"] for r in top], [100, 40])

    def test_requests_per_month_has_six_months_and_counts_this_month(self):
        workflow.create_request(self.student, [(self.esp, 1)], "x", "", 7)
        rows = services.requests_per_month()
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[-1]["total"], 1)  # newest month is last
        self.assertEqual(sum(r["total"] for r in rows[:-1]), 0)

    def test_requests_per_month_counts_an_older_request_in_its_own_month(self):
        req = workflow.create_request(self.student, [(self.esp, 1)], "x", "", 7)
        IssueRequest.objects.filter(pk=req.pk).update(
            requested_at=timezone.now() - timedelta(days=70)
        )
        rows = services.requests_per_month()
        self.assertEqual(sum(r["total"] for r in rows), 1)
        self.assertEqual(rows[-1]["total"], 0)

    def test_recent_activity_is_limited_and_newest_first(self):
        self.issued_request()  # requested, approved, issued = 3 entries
        activity = list(services.recent_activity(limit=2))
        self.assertEqual(len(activity), 2)
        self.assertEqual(activity[0].action, "issued")


class PageContentTests(DashboardTestBase):
    def test_page_shows_overdue_request_and_low_stock(self):
        late = self.issued_request()
        IssueRequest.objects.filter(pk=late.pk).update(due_at=timezone.now() - timedelta(days=2))
        make_instrument("Empty Sensor", available=0, total=5)
        self.client.force_login(self.faculty)
        response = self.client.get(reverse("dashboard:index"))
        self.assertContains(response, late.reference)
        self.assertContains(response, "Empty Sensor")

    def test_empty_lab_renders(self):
        self.client.force_login(self.assistant)
        response = self.client.get(reverse("dashboard:index"))
        self.assertContains(response, "Nothing is overdue.")
        self.assertContains(response, "No instruments have been issued yet.")
