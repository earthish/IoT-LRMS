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

    def card(self):
        page = self.client.get(self.list_url).context["page"]
        return next(item for item in page.object_list if item.pk == self.uno.pk)

    def test_plus_and_minus_quantities(self):
        for quantity, less, more in ((1, 0, 2), (3, 2, 4), (5, 4, None)):  # 5 in stock
            self.client.post(self.add_url, {"quantity": quantity, "next": self.list_url})
            card = self.card()
            self.assertEqual((card.in_basket, card.one_less, card.one_more), (quantity, less, more))

    def test_minus_fixes_a_quantity_that_is_no_longer_possible(self):
        self.client.post(self.add_url, {"quantity": 4, "next": self.list_url})
        Instrument.objects.filter(pk=self.uno.pk).update(quantity_available=2)
        self.assertEqual((self.card().one_less, self.card().one_more), (2, None))
        Instrument.objects.filter(pk=self.uno.pk).update(status=Instrument.Status.MAINTENANCE)
        self.assertEqual((self.card().one_less, self.card().one_more), (0, None))

    def test_minus_at_one_removes_and_returns_to_the_card(self):
        self.client.post(self.add_url, {"quantity": 1, "next": self.list_url})
        remove_url = reverse("issue_requests:basket_remove", args=[self.uno.pk])
        self.assertContains(self.client.get(self.list_url), f'action="{remove_url}"')
        response = self.client.post(remove_url, {"next": self.list_url})
        self.assertRedirects(
            response, f"{self.list_url}#item-{self.uno.pk}", fetch_redirect_response=False
        )
        self.assertEqual(self.actions()["Uno"], "add")

    def test_never_redirects_to_another_website(self):
        for bad in ("https://evil.example/", "//evil.example/", "javascript:alert(1)"):
            response = self.client.post(self.add_url, {"quantity": 1, "next": bad})
            self.assertRedirects(response, self.list_url, fetch_redirect_response=False)

    def test_staff_do_not_see_the_buttons(self):
        for role in (User.Role.LAB_ASSISTANT, User.Role.FACULTY):
            self.client.force_login(User.objects.create_user(f"{role}@xim.edu.in", role=role))
            self.assertNotContains(self.client.get(self.list_url), "Add to request")
