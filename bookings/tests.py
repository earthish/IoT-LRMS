from datetime import time, timedelta
from unittest import mock

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from inventory import services as inventory_services
from inventory.models import Category, Instrument
from issue_requests.models import UsageLog
from users.models import User

from . import services
from .models import Booking
from .services import BookingError, at

DAY = Booking.Kind.DAYTIME
NIGHT = Booking.Kind.OVERNIGHT


def next_monday():
    """The coming Monday: always 1 to 7 days ahead, so Monday to Friday of that
    week are inside the 14-day booking window whatever day the tests run."""
    today = timezone.localdate()
    return today + timedelta(days=7 - today.weekday())


def make_printer(**kwargs):
    category, _ = Category.objects.get_or_create(name="Fabrication")
    fields = dict(name="3D Printer", category=category, quantity_total=1, quantity_available=1, is_bookable=True)
    fields.update(kwargs)
    return Instrument.objects.create(**fields)


class BookingTestBase(TestCase):
    def setUp(self):
        self.student = User.objects.create_user("s@stu.xim.edu.in")
        self.other = User.objects.create_user("o@stu.xim.edu.in")
        self.staff = User.objects.create_user("la@xim.edu.in", role=User.Role.LAB_ASSISTANT)
        self.printer = make_printer()
        self.monday = next_monday()
        self.friday = self.monday + timedelta(days=4)

    def book(self, start, end, user=None, kind=DAY, day=None):
        day = day or self.monday
        return services.create_booking(
            user or self.student, self.printer, kind, at(day, start), at(day, end), "Phone stand"
        )

    def book_night(self, day=None, user=None):
        start, end = services.overnight_times(day or self.monday)
        return services.create_booking(user or self.student, self.printer, NIGHT, start, end, "Long print")

    def make_raw(self, start, end, status=Booking.Status.CONFIRMED, user=None):
        """Save directly, skipping the rules (e.g. a booking in the past)."""
        return Booking.objects.create(
            resource=self.printer, user=user or self.student, purpose="x",
            start_time=start, end_time=end, status=status,
        )


class DaytimeRuleTests(BookingTestBase):
    def assertRefused(self, start, end, message, day=None):
        with self.assertRaisesMessage(BookingError, message):
            self.book(start, end, day=day)
        self.assertFalse(Booking.objects.exists())

    def test_student_booking_waits_for_approval_and_is_logged(self):
        booking = self.book(time(10, 0), time(12, 0))
        self.assertEqual(booking.status, Booking.Status.PENDING)
        log = UsageLog.objects.get()
        self.assertEqual(log.action, UsageLog.Action.BOOKED)
        self.assertEqual(log.user, self.student)

    def test_staff_booking_approved_at_once(self):
        booking = self.book(time(10, 0), time(12, 0), user=self.staff)
        self.assertEqual(booking.status, Booking.Status.CONFIRMED)
        self.assertEqual(booking.reviewed_by, self.staff)

    def test_whole_lab_day_edges_are_allowed(self):
        self.book(time(9, 30), time(11, 0))
        self.book(time(15, 0), time(17, 0))

    def test_before_opening_refused(self):
        self.assertRefused(time(9, 0), time(10, 0), "within lab hours")

    def test_after_closing_refused(self):
        self.assertRefused(time(16, 0), time(17, 30), "within lab hours")

    def test_longer_than_four_hours_refused(self):
        self.assertRefused(time(10, 0), time(14, 30), "at most 4 hours")

    def test_end_before_start_refused(self):
        self.assertRefused(time(12, 0), time(10, 0), "must be after the start")

    def test_odd_minutes_refused(self):
        self.assertRefused(time(10, 15), time(11, 0), "half hour")

    def test_weekend_refused(self):
        self.assertRefused(time(10, 0), time(11, 0), "closed on Saturday", day=self.monday - timedelta(days=1))

    def test_past_refused(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        self.assertRefused(time(10, 0), time(11, 0), "already started", day=yesterday)

    def test_too_far_ahead_refused(self):
        self.assertRefused(time(10, 0), time(11, 0), "14 days ahead", day=self.monday + timedelta(days=14))

    def test_shown_in_lab_time_zone(self):
        # 10:00 in India is 04:30 UTC: the database stores UTC, the rules use local time.
        booking = self.book(time(10, 0), time(11, 0))
        self.assertEqual(timezone.localtime(booking.start_time).time(), time(10, 0))


class OverlapTests(BookingTestBase):
    def approved(self, start, end, user=None):
        return services.approve(self.book(start, end, user=user), self.staff)

    def test_several_students_may_ask_for_the_same_time(self):
        self.book(time(10, 0), time(12, 0))
        self.book(time(11, 0), time(13, 0), user=self.other)
        self.assertEqual(Booking.objects.filter(status=Booking.Status.PENDING).count(), 2)

    def test_approving_one_rejects_the_clashing_requests(self):
        toy = self.book(time(10, 0), time(12, 0))
        thesis = self.book(time(11, 0), time(13, 0), user=self.other)
        later = self.book(time(13, 0), time(14, 0))  # touches, does not overlap

        services.approve(thesis, self.staff)

        toy.refresh_from_db()
        later.refresh_from_db()
        self.assertEqual(toy.status, Booking.Status.REJECTED)
        self.assertEqual(toy.staff_note, services.CLASH_REASON)
        self.assertEqual(later.status, Booking.Status.PENDING)

    def test_cannot_request_over_an_approved_booking(self):
        self.approved(time(10, 0), time(12, 0))
        with self.assertRaisesMessage(BookingError, services.TAKEN_MESSAGE):
            self.book(time(11, 0), time(13, 0), user=self.other)

    def test_booking_inside_an_approved_one_refused(self):
        self.approved(time(10, 0), time(14, 0))
        with self.assertRaises(BookingError):
            self.book(time(11, 0), time(12, 0), user=self.other)

    def test_student_cannot_send_two_overlapping_requests(self):
        self.book(time(10, 0), time(12, 0))
        with self.assertRaisesMessage(BookingError, "already have a booking or request"):
            self.book(time(11, 0), time(13, 0))

    def test_back_to_back_allowed(self):
        self.approved(time(10, 0), time(11, 0))
        self.approved(time(11, 0), time(12, 0), user=self.other)
        self.assertEqual(Booking.objects.filter(status=Booking.Status.CONFIRMED).count(), 2)

    def test_cancelled_booking_frees_the_slot(self):
        first = self.approved(time(10, 0), time(12, 0))
        services.cancel(first, self.student)
        self.approved(time(10, 0), time(12, 0), user=self.other)

    def test_staff_booking_rejects_clashing_requests(self):
        waiting = self.book(time(10, 0), time(12, 0))
        self.book(time(11, 0), time(12, 0), user=self.staff)
        waiting.refresh_from_db()
        self.assertEqual(waiting.status, Booking.Status.REJECTED)

    def test_approving_over_an_approved_booking_refused(self):
        waiting = self.book(time(10, 0), time(12, 0))
        self.make_raw(at(self.monday, time(11, 0)), at(self.monday, time(12, 0)), user=self.other)
        with self.assertRaisesMessage(BookingError, "already approved"):
            services.approve(waiting, self.staff)

    def test_other_resource_not_affected(self):
        self.approved(time(10, 0), time(12, 0))
        second = make_printer(name="Laser Cutter")
        services.create_booking(
            self.other, second, DAY, at(self.monday, time(10, 0)), at(self.monday, time(12, 0)), "Box"
        )

    def test_database_refuses_overlap_even_without_the_python_check(self):
        # What protects two staff members approving clashing requests at the
        # same moment: the ExclusionConstraint in PostgreSQL, not the Python check.
        self.make_raw(at(self.monday, time(10, 0)), at(self.monday, time(12, 0)))
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_raw(at(self.monday, time(11, 0)), at(self.monday, time(13, 0)), user=self.other)

    def test_database_allows_overlapping_waiting_requests(self):
        for status in (Booking.Status.PENDING, Booking.Status.CANCELLED, Booking.Status.REJECTED):
            self.make_raw(at(self.monday, time(10, 0)), at(self.monday, time(12, 0)), status=status)
        self.make_raw(at(self.monday, time(10, 0)), at(self.monday, time(12, 0)))  # no error

    def test_database_refuses_end_before_start(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_raw(at(self.monday, time(12, 0)), at(self.monday, time(10, 0)))


class OvernightTests(BookingTestBase):
    def test_overnight_runs_to_next_morning(self):
        start, end = services.overnight_times(self.monday)
        self.assertEqual(timezone.localtime(start).time(), time(17, 0))
        self.assertEqual(timezone.localtime(end).date(), self.monday + timedelta(days=1))
        self.assertEqual(timezone.localtime(end).time(), time(9, 30))

    def test_friday_overnight_runs_to_monday(self):
        _, end = services.overnight_times(self.friday)
        self.assertEqual(timezone.localtime(end).date(), self.friday + timedelta(days=3))

    def test_student_overnight_waits_for_approval(self):
        self.assertEqual(self.book_night().status, Booking.Status.PENDING)

    def test_staff_overnight_approved_at_once(self):
        self.assertEqual(self.book_night(user=self.staff).status, Booking.Status.CONFIRMED)

    def test_approved_overnight_holds_the_night(self):
        services.approve(self.book_night(), self.staff)
        with self.assertRaises(BookingError):
            self.book_night(user=self.other)

    def test_overnight_and_daytime_do_not_clash(self):
        services.approve(self.book_night(), self.staff)
        self.book(time(15, 0), time(17, 0), user=self.other)  # ends as the night starts
        tuesday = self.monday + timedelta(days=1)
        self.book(time(9, 30), time(11, 0), user=self.other, day=tuesday)  # starts as it ends

    def test_one_upcoming_overnight_per_person(self):
        self.book_night()
        with self.assertRaisesMessage(BookingError, "already have an upcoming overnight"):
            self.book_night(day=self.monday + timedelta(days=1))

    def test_rejected_overnight_allows_another(self):
        services.reject(self.book_night(), self.staff, "Printer needs a nozzle change")
        self.book_night(day=self.monday + timedelta(days=1))

    def test_custom_overnight_times_refused(self):
        start = at(self.monday, time(18, 0))
        with self.assertRaisesMessage(BookingError, "17:00 to 9:30"):
            services.create_booking(self.student, self.printer, NIGHT, start, start + timedelta(hours=12), "x")


class TimelineDataTests(BookingTestBase):
    def test_overnight_listed_under_the_day_it_starts(self):
        services.approve(self.book_night(), self.staff)
        self.assertEqual(
            services.taken_slots(self.printer),
            [{"date": self.monday.isoformat(), "kind": "overnight", "start": "17:00", "end": "09:30"}],
        )

    def test_cancelled_and_rejected_not_listed(self):
        services.cancel(services.approve(self.book(time(10, 0), time(11, 0)), self.staff), self.student)
        services.reject(self.book(time(12, 0), time(13, 0)), self.staff, "Class booked it")
        self.assertEqual(services.taken_slots(self.printer), [])

    def test_first_bookable_day_moves_to_tomorrow_after_closing(self):
        today = timezone.localdate()
        with mock.patch("bookings.services.timezone.localtime", return_value=at(today, time(16, 59))):
            self.assertEqual(services.first_bookable_day(), today)
        with mock.patch("bookings.services.timezone.localtime", return_value=at(today, time(17, 0))):
            self.assertEqual(services.first_bookable_day(), today + timedelta(days=1))


class ReviewAndCancelTests(BookingTestBase):
    def test_approve_records_who_and_when(self):
        booking = services.approve(self.book_night(), self.staff)
        self.assertEqual(booking.status, Booking.Status.CONFIRMED)
        self.assertEqual(booking.reviewed_by, self.staff)
        self.assertIsNotNone(booking.reviewed_at)
        self.assertTrue(UsageLog.objects.filter(action=UsageLog.Action.APPROVED).exists())

    def test_reject_needs_a_reason_and_keeps_it(self):
        booking = self.book_night()
        with self.assertRaisesMessage(BookingError, "reason"):
            services.reject(booking, self.staff, "  ")
        booking = services.reject(booking, self.staff, "Lab is being cleaned")
        self.assertEqual(booking.status, Booking.Status.REJECTED)
        self.assertEqual(booking.staff_note, "Lab is being cleaned")

    def test_only_waiting_requests_can_be_reviewed(self):
        booking = self.book(time(10, 0), time(11, 0), user=self.staff)  # already approved
        with self.assertRaises(BookingError):
            services.approve(booking, self.staff)

    def test_cannot_approve_after_start(self):
        start = timezone.now() - timedelta(hours=1)
        booking = self.make_raw(start, start + timedelta(hours=16), status=Booking.Status.PENDING)
        with self.assertRaisesMessage(BookingError, "already started"):
            services.approve(booking, self.staff)

    def test_cancel_before_start(self):
        booking = services.cancel(self.book(time(10, 0), time(11, 0)), self.student)
        self.assertEqual(booking.status, Booking.Status.CANCELLED)
        self.assertTrue(UsageLog.objects.filter(action=UsageLog.Action.CANCELLED).exists())

    def test_cannot_cancel_after_start(self):
        start = timezone.now() - timedelta(minutes=30)
        booking = self.make_raw(start, start + timedelta(hours=2))
        with self.assertRaisesMessage(BookingError, "already started"):
            services.cancel(booking, self.student)

    def test_cannot_cancel_twice(self):
        booking = services.cancel(self.book(time(10, 0), time(11, 0)), self.student)
        with self.assertRaises(BookingError):
            services.cancel(booking, self.student)


class ResourceStateTests(BookingTestBase):
    def test_not_bookable_refused(self):
        self.printer.is_bookable = False
        self.printer.save()
        with self.assertRaisesMessage(BookingError, "cannot be booked"):
            self.book(time(10, 0), time(11, 0))

    def test_under_maintenance_refused(self):
        self.printer.status = Instrument.Status.MAINTENANCE
        self.printer.save()
        with self.assertRaisesMessage(BookingError, "under maintenance"):
            self.book(time(10, 0), time(11, 0))

    def test_maintenance_cancels_future_bookings_only(self):
        future = self.book(time(10, 0), time(11, 0))
        night = self.book_night(user=self.other)
        running_start = timezone.now() - timedelta(minutes=30)
        running = self.make_raw(running_start, running_start + timedelta(hours=2))

        inventory_services.start_maintenance(self.printer, self.staff)

        for booking in (future, night, running):
            booking.refresh_from_db()
        self.assertEqual(future.status, Booking.Status.CANCELLED)
        self.assertEqual(night.status, Booking.Status.CANCELLED)
        self.assertIn("under maintenance", future.staff_note)
        self.assertEqual(running.status, Booking.Status.CONFIRMED)  # already printing

    def test_retiring_cancels_future_bookings(self):
        booking = self.book(time(10, 0), time(11, 0))  # its usage log counts as history
        was_deleted, _ = inventory_services.delete_or_retire(self.printer, self.staff)
        self.assertFalse(was_deleted)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.CANCELLED)


class PageTests(BookingTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.student)

    def post_booking(self, **fields):
        data = {"kind": "daytime", "date": self.monday.isoformat(), "start": "10:00", "end": "12:00",
                "purpose": "Enclosure for my thesis sensor"}
        data.update(fields)
        return self.client.post(reverse("bookings:book", args=[self.printer.pk]), data)

    def test_signed_out_visitor_sent_to_login(self):
        self.client.logout()
        response = self.client.get(reverse("bookings:list"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response.url)

    def test_book_page_has_form_and_timeline_data(self):
        approved = services.approve(self.book(time(10, 0), time(12, 0), user=self.other), self.staff)
        self.book(time(14, 0), time(15, 0), user=self.other)  # waiting: not shown as booked
        response = self.client.get(reverse("bookings:book", args=[self.printer.pk]))
        self.assertContains(response, "Send request")
        taken = response.context["timeline"]["taken"]
        self.assertEqual(taken, [{"date": self.monday.isoformat(), "kind": "daytime", "start": "10:00", "end": "12:00"}])
        self.assertContains(response, 'id="timeline-data"')
        self.assertEqual(approved.status, Booking.Status.CONFIRMED)

    def test_booking_from_the_page_creates_a_request(self):
        response = self.post_booking()
        self.assertRedirects(response, reverse("bookings:list"))
        booking = Booking.objects.get()
        self.assertEqual(booking.user, self.student)
        self.assertEqual(booking.status, Booking.Status.PENDING)

    def test_overnight_from_the_page_ignores_the_times(self):
        self.post_booking(kind="overnight", start="", end="")
        booking = Booking.objects.get()
        self.assertEqual((booking.start_time, booking.end_time), services.overnight_times(self.monday))

    def test_rule_broken_on_the_page_shows_the_message(self):
        response = self.post_booking(start="10:00", end="15:00")
        self.assertContains(response, "at most 4 hours")
        self.assertFalse(Booking.objects.exists())

    def test_non_bookable_instrument_has_no_booking_page(self):
        microscope = make_printer(name="Microscope", is_bookable=False)
        response = self.client.get(reverse("bookings:book", args=[microscope.pk]))
        self.assertEqual(response.status_code, 404)

    def test_student_can_cancel_own_booking(self):
        booking = self.book(time(10, 0), time(11, 0))
        self.client.post(reverse("bookings:cancel", args=[booking.pk]))
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.CANCELLED)

    def test_student_cannot_cancel_someone_elses_booking(self):
        booking = self.book(time(10, 0), time(11, 0), user=self.other)
        response = self.client.post(reverse("bookings:cancel", args=[booking.pk]))
        self.assertEqual(response.status_code, 403)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.PENDING)

    def test_cancel_needs_post(self):
        booking = self.book(time(10, 0), time(11, 0))
        response = self.client.get(reverse("bookings:cancel", args=[booking.pk]))
        self.assertEqual(response.status_code, 405)

    def test_students_cannot_open_the_staff_page_or_approve(self):
        booking = self.book(time(10, 0), time(11, 0))
        self.assertEqual(self.client.get(reverse("bookings:manage")).status_code, 403)
        self.assertEqual(self.client.post(reverse("bookings:approve", args=[booking.pk])).status_code, 403)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.PENDING)

    def test_staff_approve_from_the_page(self):
        booking = self.book(time(10, 0), time(11, 0))
        self.client.force_login(self.staff)
        response = self.client.get(reverse("bookings:manage"))
        self.assertContains(response, "Phone stand")
        self.client.post(reverse("bookings:approve", args=[booking.pk]))
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.CONFIRMED)

    def test_staff_page_shows_clashes(self):
        self.book(time(10, 0), time(12, 0))
        self.book(time(11, 0), time(13, 0), user=self.other)
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(reverse("bookings:manage")), "Clashes with 1 other request")

    def test_staff_reject_from_the_page_needs_a_reason(self):
        booking = self.book(time(10, 0), time(11, 0))
        self.client.force_login(self.staff)
        self.client.post(reverse("bookings:reject", args=[booking.pk]), {"reason": ""})
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.PENDING)
        self.client.post(reverse("bookings:reject", args=[booking.pk]), {"reason": "Printer is booked for a class"})
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.REJECTED)

    def test_student_sees_rejection_reason(self):
        services.reject(self.book(time(10, 0), time(11, 0)), self.staff, "Printer is booked for a class")
        self.assertContains(self.client.get(reverse("bookings:list")), "Printer is booked for a class")

    def test_staff_can_cancel_with_a_reason(self):
        booking = services.approve(self.book(time(10, 0), time(11, 0)), self.staff)
        self.client.force_login(self.staff)
        response = self.client.post(reverse("bookings:cancel", args=[booking.pk]), {"reason": "Nozzle broke"})
        self.assertRedirects(response, reverse("bookings:manage"))
        booking.refresh_from_db()
        self.assertEqual((booking.status, booking.staff_note), (Booking.Status.CANCELLED, "Nozzle broke"))

    def test_instrument_page_links_to_booking(self):
        response = self.client.get(reverse("inventory:detail", args=[self.printer.pk]))
        self.assertContains(response, reverse("bookings:book", args=[self.printer.pk]))
        self.assertNotContains(response, "Add to request")


class ManageSwitchTests(BookingTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.staff)

    def test_item_requests_page_links_to_bookings_with_count(self):
        self.book(time(10, 0), time(11, 0))
        response = self.client.get(reverse("issue_requests:manage_list"))
        self.assertContains(response, reverse("bookings:manage"))
        self.assertEqual(response.context["booking_count"], 1)

    def test_bookings_page_links_back_to_item_requests(self):
        response = self.client.get(reverse("bookings:manage"))
        self.assertContains(response, reverse("issue_requests:manage_list"))
        self.assertEqual(response.context["active"], "bookings")

    def test_no_separate_booking_requests_menu_item(self):
        self.assertNotContains(self.client.get(reverse("bookings:list")), "Booking requests")
