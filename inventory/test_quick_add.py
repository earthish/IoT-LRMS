from django.test import TestCase
from django.urls import reverse

from issue_requests import services as workflow
from users.models import User

from .models import Category, Instrument


class QuickAddTests(TestCase):
    """The button under the stock bar on the inventory cards."""

    def setUp(self):
        self.student = User.objects.create_user("s@stu.xim.edu.in")
        self.category = Category.objects.create(name="Boards")
        self.uno = self.make("Uno")
        self.list_url = reverse("inventory:list")
        self.add_url = reverse("issue_requests:basket_add", args=[self.uno.pk])
        self.client.force_login(self.student)

    def make(self, name, **changes):
        fields = {"category": self.category, "quantity_total": 5, "quantity_available": 5, **changes}
        return Instrument.objects.create(name=name, **fields)

    def actions(self):
        page = self.client.get(self.list_url).context["page"]
        return {item.name: item.action for item in page.object_list}

    def test_each_card_gets_the_right_button(self):
        self.make("Empty", quantity_available=0)
        self.make("Broken", status=Instrument.Status.MAINTENANCE)
        self.make("Printer", is_bookable=True)
        self.make("Broken printer", is_bookable=True, status=Instrument.Status.MAINTENANCE)
        asked = self.make("Asked")
        workflow.create_request(self.student, [(asked, 1)], "Line follower robot", "", 5)
        self.assertEqual(
            self.actions(),
            {"Uno": "add", "Empty": "", "Broken": "", "Printer": "book",
             "Broken printer": "", "Asked": "requested"},
        )

    def test_add_returns_to_the_same_search_and_card(self):
        page_url = self.list_url + "?q=uno&sort=name"
        response = self.client.post(self.add_url, {"quantity": 1, "next": page_url})
        self.assertRedirects(
            response, f"{page_url}#item-{self.uno.pk}", fetch_redirect_response=False
        )
        self.assertEqual(self.actions()["Uno"], "in_basket")
        self.assertContains(self.client.get(self.list_url), "In your request")

    def test_never_redirects_to_another_website(self):
        for bad in ("https://evil.example/", "//evil.example/", "javascript:alert(1)"):
            response = self.client.post(self.add_url, {"quantity": 1, "next": bad})
            self.assertRedirects(response, self.list_url, fetch_redirect_response=False)

    def test_staff_do_not_see_the_buttons(self):
        for role in (User.Role.LAB_ASSISTANT, User.Role.FACULTY):
            self.client.force_login(User.objects.create_user(f"{role}@xim.edu.in", role=role))
            self.assertNotContains(self.client.get(self.list_url), "Add to request")
