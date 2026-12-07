from django.test import TestCase
from django.urls import reverse

from issue_requests import services as workflow
from issue_requests.models import IssueRequest
from users.models import User

from . import services
from .models import Category, Instrument


class AddEditInstrumentTests(TestCase):
    def setUp(self):
        self.student = User.objects.create_user("s@stu.xim.edu.in")
        self.assistant = User.objects.create_user("la@xim.edu.in", role=User.Role.LAB_ASSISTANT)
        self.faculty = User.objects.create_user("f@xim.edu.in", role=User.Role.FACULTY)
        self.category = Category.objects.create(name="Boards")
        self.uno = Instrument.objects.create(
            name="Uno", category=self.category, quantity_total=10, quantity_available=10
        )
        self.add_url = reverse("inventory:add")
        self.edit_url = reverse("inventory:edit", args=[self.uno.pk])

    def data(self, **changes):
        data = {
            "name": "Uno",
            "category": self.category.pk,
            "description": "",
            "status": "available",
            "quantity_total": 10,
            "quantity_available": 10,
            "seen": services.edit_token(self.uno),
        }
        data.update(changes)
        return data

    def test_only_faculty_can_open_or_post(self):
        for url in (self.add_url, self.edit_url):
            self.assertEqual(self.client.get(url).status_code, 302)  # to login
        for user in (self.student, self.assistant):
            self.client.force_login(user)
            for url in (self.add_url, self.edit_url):
                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(self.client.post(url, self.data(name="X")).status_code, 403)
        self.assertEqual(list(Instrument.objects.values_list("name", flat=True)), ["Uno"])

    def test_buttons_show_only_for_faculty(self):
        pages = {
            reverse("inventory:list"): self.add_url,
            reverse("inventory:detail", args=[self.uno.pk]): self.edit_url,
        }
        for page, link in pages.items():
            self.client.force_login(self.assistant)
            self.assertNotContains(self.client.get(page), f'href="{link}"')
            self.client.force_login(self.faculty)
            self.assertContains(self.client.get(page), f'href="{link}"')

    def test_add(self):
        self.client.force_login(self.faculty)
        self.client.post(self.add_url, self.data(name="ESP32", seen=""))
        self.assertEqual(Instrument.objects.get(name="ESP32").quantity_total, 10)

    def test_edit(self):
        self.client.force_login(self.faculty)
        self.client.post(self.edit_url, self.data(name="Uno R3", quantity_total=12))
        self.uno.refresh_from_db()
        self.assertEqual((self.uno.name, self.uno.quantity_total), ("Uno R3", 12))

    def test_available_cannot_exceed_total(self):
        self.client.force_login(self.faculty)
        response = self.client.post(self.edit_url, self.data(quantity_available=11))
        self.assertContains(response, "Cannot be more than the total quantity.")
        self.uno.refresh_from_db()
        self.assertEqual(self.uno.quantity_available, 10)

    def test_stale_form_does_not_overwrite_stock(self):
        old = self.data(name="Renamed")  # page opened while 10 were available
        req = workflow.create_request(self.student, [(self.uno, 3)], "Class project", "", 7)
        workflow.approve(req, self.assistant)
        workflow.issue(req, self.assistant)

        self.client.force_login(self.faculty)
        response = self.client.post(self.edit_url, old, follow=True)
        self.assertContains(response, "changed while you were editing")
        self.assertContains(response, "3 units currently issued")
        self.uno.refresh_from_db()
        self.assertEqual((self.uno.name, self.uno.quantity_available), ("Uno", 7))

    def test_setting_maintenance_rejects_waiting_requests(self):
        req = workflow.create_request(self.student, [(self.uno, 1)], "Class project", "", 7)
        self.client.force_login(self.faculty)
        self.client.post(self.edit_url, self.data(status="maintenance"))
        req.refresh_from_db()
        self.assertEqual(req.status, IssueRequest.Status.REJECTED)

    def test_stale_maintenance_edit_rejects_nothing(self):
        req = workflow.create_request(self.student, [(self.uno, 1)], "Class project", "", 7)
        self.client.force_login(self.faculty)
        self.client.post(self.edit_url, self.data(status="maintenance", seen="available:3"))
        req.refresh_from_db()
        self.assertEqual(req.status, IssueRequest.Status.PENDING)
