from io import StringIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse

from users.models import User

from . import services
from .management.commands.seed_inventory import SAMPLE_ITEMS, SEED_IMAGES
from .models import Category, Instrument
from .tests import TempMediaTestCase

# A real JPG from the sample photos, used as a valid upload.
JPG_BYTES = (SEED_IMAGES / "arduino-uno-r3.jpg").read_bytes()


def photo(name="uno.jpg", content=JPG_BYTES):
    return SimpleUploadedFile(name, content, content_type="image/jpeg")


class PhotoDisplayTests(TempMediaTestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_user("s@stu.xim.edu.in"))
        category = Category.objects.create(name="Boards")
        self.uno = Instrument.objects.create(name="Uno", category=category)
        self.pages = [reverse("inventory:list"), reverse("inventory:detail", args=[self.uno.pk])]

    def test_placeholder_without_photo(self):
        for page in self.pages:
            response = self.client.get(page)
            self.assertContains(response, "No photo yet")
            self.assertNotContains(response, "/media/instruments/")

    def test_photo_shown_when_set(self):
        self.uno.image.save("uno.jpg", photo(), save=True)
        for page in self.pages:
            response = self.client.get(page)
            self.assertContains(response, f'src="{self.uno.image.url}"')
            self.assertNotContains(response, "No photo yet")


class SeedPhotoTests(TempMediaTestCase):
    def test_every_sample_item_has_a_photo_file(self):
        call_command("seed_inventory", stdout=StringIO())
        names = [item[1] for item in SAMPLE_ITEMS]
        missing = Instrument.objects.filter(name__in=names, image="")
        self.assertEqual(list(missing.values_list("name", flat=True)), [])

    def test_existing_photo_is_kept_and_second_run_adds_none(self):
        call_command("seed_inventory", stdout=StringIO())
        uno = Instrument.objects.get(name="Arduino Uno R3")
        uno.image.save("my-own-photo.jpg", photo(), save=True)
        out = StringIO()
        call_command("seed_inventory", stdout=out)
        uno.refresh_from_db()
        self.assertIn("my-own-photo", uno.image.name)
        self.assertIn("Added 0 photo(s)", out.getvalue())


class PhotoUploadTests(TempMediaTestCase):
    def setUp(self):
        self.client.force_login(
            User.objects.create_user("f@xim.edu.in", role=User.Role.FACULTY)
        )
        self.category = Category.objects.create(name="Boards")
        self.uno = Instrument.objects.create(
            name="Uno", category=self.category, quantity_total=10, quantity_available=10
        )
        self.url = reverse("inventory:edit", args=[self.uno.pk])

    def post(self, upload=None, **extra):
        data = {
            "name": "Uno",
            "category": self.category.pk,
            "description": "",
            "status": "available",
            "quantity_total": 10,
            "quantity_available": 10,
            "seen": services.edit_token(self.uno),
            **extra,
        }
        if upload:
            data["image"] = upload
        return self.client.post(self.url, data)

    def test_faculty_uploads_a_photo(self):
        response = self.post(photo())
        self.assertRedirects(response, reverse("inventory:detail", args=[self.uno.pk]))
        self.uno.refresh_from_db()
        self.assertTrue(self.uno.image.name.startswith("instruments/"))

    def test_rejects_files_that_are_not_photos(self):
        bad_uploads = {
            "an HTML page renamed to .jpg": photo("page.jpg", b"<html><script>alert(1)</script></html>"),
            "a .gif": photo("anim.gif", b"GIF89a" + b"0" * 20),
            "a photo over 2 MB": photo("big.jpg", b"\xff\xd8\xff" + b"0" * (2 * 1024 * 1024)),
        }
        for label, upload in bad_uploads.items():
            with self.subTest(label):
                response = self.post(upload)
                self.assertEqual(response.status_code, 200)  # form shown again with an error
                self.uno.refresh_from_db()
                self.assertFalse(self.uno.image)

    def test_remove_photo(self):
        self.uno.image.save("uno.jpg", photo(), save=True)
        page = self.client.get(self.url)
        self.assertContains(page, "Remove photo")
        self.post(**{"image-clear": "on"})
        self.uno.refresh_from_db()
        self.assertFalse(self.uno.image)
