"""Only students can borrow items."""

from django.test import TestCase
from django.urls import reverse

from inventory.models import Category, Instrument
from users.models import User

from . import services
from .models import IssueRequest


class StudentOnlyRequestingTests(TestCase):
    def setUp(self):
        self.student = User.objects.create_user("s@stu.xim.edu.in")
        self.staff = [
            User.objects.create_user("la@xim.edu.in", role=User.Role.LAB_ASSISTANT),
            User.objects.create_user("f@xim.edu.in", role=User.Role.FACULTY),
            User.objects.create_superuser("root@xim.edu.in", "pw"),  # role: faculty
        ]
        category = Category.objects.create(name="Boards")
        self.esp = Instrument.objects.create(
            name="ESP32", category=category, quantity_total=10, quantity_available=10
        )
        self.links = [reverse("issue_requests:list"), reverse("issue_requests:basket")]

    def test_staff_get_403_on_every_student_page(self):
        posts = [
            reverse(f"issue_requests:{name}", args=[self.esp.pk])
            for name in ("basket_add", "basket_update", "basket_remove")
        ]
        for user in self.staff:
            self.client.force_login(user)
            for url in self.links:
                self.assertEqual(self.client.get(url).status_code, 403)
            for url in posts + [reverse("issue_requests:basket")]:
                self.assertEqual(self.client.post(url, {"quantity": 1}).status_code, 403)
        self.assertFalse(IssueRequest.objects.exists())

    def test_service_refuses_staff(self):
        for user in self.staff:
            with self.assertRaises(services.RequestError):
                services.create_request(user, [(self.esp, 1)], "Class project", "", 7)

    def test_links_and_button_are_hidden_from_staff_but_not_students(self):
        pages = [reverse("home"), reverse("inventory:detail", args=[self.esp.pk])]
        for user in self.staff:
            self.client.force_login(user)
            for page in pages:
                response = self.client.get(page)
                for url in self.links:
                    self.assertNotContains(response, f'href="{url}"')
                self.assertNotContains(response, "Add to request")

        self.client.force_login(self.student)
        home = self.client.get(pages[0])
        for url in self.links:
            self.assertContains(home, f'href="{url}"')
        self.assertContains(self.client.get(pages[1]), "Add to request")
