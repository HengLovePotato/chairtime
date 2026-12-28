"""Load a realistic demo salon: team, rota, services, clients and ~12 weeks of appointments.

    python manage.py seed_demo            # refuses if data exists
    python manage.py seed_demo --reset    # wipes salon data and users first

Everything is generated around *now* with a fixed random seed, so the day sheet always has
a busy today, a history for reports and a "due back" list worth calling.
"""

from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from accounts.models import Role, User
from salon.models import (
    Appointment,
    AppointmentEvent,
    AppointmentStatus,
    Client,
    SalonSettings,
    Service,
    Source,
    StaffService,
    TimeOff,
    WorkingHours,
)
from salon.services import clock
from salon.services.availability import day_bounds, find_slots, local_datetime

DEMO_PASSWORD = "chairtime-demo"  # noqa: S105 - documented demo credential

TEAM = [
    # email, name, role, takes bookings, colour, bio
    ("owner@chairtime.test", "Maya Tan", Role.OWNER, True, "#7c3aed", "Owner · cuts & colour"),
    ("desk@chairtime.test", "Nora Aziz", Role.RECEPTION, False, "#0891b2", "Front desk"),
    ("daniel@chairtime.test", "Daniel Lim", Role.STYLIST, True, "#2563eb", "Precision cuts"),
    ("priya@chairtime.test", "Priya Nair", Role.STYLIST, True, "#db2777", "Colour specialist"),
    ("hafiz@chairtime.test", "Hafiz Rahman", Role.STYLIST, True, "#059669", "Barber · fades"),
]

SERVICES = [
    # name, category, minutes, buffer, price, rebook days, online
    ("Women's cut & blow-dry", "Cuts", 60, 10, "120", 42, True),
    ("Men's cut", "Cuts", 30, 5, "45", 28, True),
    ("Skin fade", "Barbering", 45, 5, "55", 21, True),
    ("Beard trim", "Barbering", 15, 5, "25", 14, True),
    ("Kids' cut", "Cuts", 30, 5, "35", 42, True),
    ("Blow-dry", "Styling", 45, 5, "70", None, True),
    ("Root colour", "Colour", 90, 15, "220", 42, True),
    ("Full head highlights", "Colour", 150, 15, "380", 70, True),
    ("Keratin smoothing", "Treatments", 180, 15, "480", 120, True),
    ("Bridal trial", "Styling", 120, 10, "350", None, False),
]

SKILLS = {
    "owner@chairtime.test": [
        "Women's cut & blow-dry",
        "Men's cut",
        "Blow-dry",
        "Root colour",
        "Full head highlights",
        "Bridal trial",
    ],
    "daniel@chairtime.test": ["Women's cut & blow-dry", "Men's cut", "Kids' cut", "Blow-dry"],
    "priya@chairtime.test": [
        "Women's cut & blow-dry",
        "Root colour",
        "Full head highlights",
        "Keratin smoothing",
        "Blow-dry",
    ],
    "hafiz@chairtime.test": ["Men's cut", "Skin fade", "Beard trim", "Kids' cut"],
}
# Priya takes longer over a cut because she includes a gloss.
OVERRIDES = {("priya@chairtime.test", "Women's cut & blow-dry"): 75}

T = time
HOURS = {
    "owner@chairtime.test": {d: [(T(10), T(14)), (T(15), T(19))] for d in (1, 2, 3, 4, 5)},
    "daniel@chairtime.test": {d: [(T(10), T(19))] for d in (0, 1, 2, 3, 4)},
    "priya@chairtime.test": {d: [(T(11), T(20))] for d in (2, 3, 4, 5, 6)},
    "hafiz@chairtime.test": {d: [(T(9), T(13)), (T(14), T(18))] for d in (1, 2, 3, 4, 5, 6)},
}

CLIENTS = [
    ("Aisha", "Rahman", "Allergic to PPD: patch test 48h before any colour."),
    ("Ben", "Carter", ""),
    ("Chloe", "Wong", "Root colour: 6.1 + 7.0, 20 vol, 35 min."),
    ("Darren", "Teo", "Likes a 1.5 guard on the sides."),
    ("Elena", "Petrova", ""),
    ("Farah", "Ismail", "Prefers quiet appointments."),
    ("Gavin", "Ng", ""),
    ("Hannah", "Lee", "Highlights: foils, 8.1 lightener mix, toner 9.21."),
    ("Irfan", "Hakim", ""),
    ("Jason", "Ong", ""),
    ("Kavya", "Menon", "Curly cut, dry cutting only."),
    ("Liam", "O'Brien", ""),
    ("Mei Ling", "Chan", ""),
    ("Nadia", "Yusof", "Keratin every 4 months."),
    ("Oliver", "Grant", ""),
    ("Priyanka", "Das", ""),
    ("Qistina", "Azman", ""),
    ("Ryan", "Koh", "Skin fade, 0 to 2, beard lined."),
    ("Sofia", "Martins", ""),
    ("Tariq", "Aziz", ""),
    ("Uma", "Sundram", ""),
    ("Victor", "Lau", ""),
    ("Wen Hui", "Goh", ""),
    ("Xavier", "Pereira", ""),
    ("Yasmin", "Kader", ""),
    ("Zack", "Hamid", "Brings his son Adam (kids' cut)."),
    ("Amelia", "Foster", ""),
    ("Bryan", "Chua", ""),
    ("Cheryl", "Tan", ""),
    ("Dinesh", "Kumar", ""),
]


MALE_FIRST = {
    "Ben",
    "Darren",
    "Gavin",
    "Irfan",
    "Jason",
    "Liam",
    "Oliver",
    "Ryan",
    "Tariq",
    "Victor",
    "Xavier",
    "Zack",
    "Bryan",
    "Dinesh",
    "Adam",
    "Arjun",
    "Calvin",
    "Ethan",
    "Imran",
    "Kenji",
    "Marcus",
    "Omar",
    "Sam",
}
MENS_SERVICES = {"Men's cut", "Skin fade", "Beard trim"}
ANYONE_SERVICES = {"Kids' cut"}
PREFERRED = {
    "Aisha": "Women's cut & blow-dry",
    "Chloe": "Root colour",
    "Darren": "Skin fade",
    "Hannah": "Full head highlights",
    "Kavya": "Women's cut & blow-dry",
    "Nadia": "Keratin smoothing",
    "Ryan": "Skin fade",
    "Zack": "Men's cut",
    "Jason": "Men's cut",
}


def suits(first_name: str, service_name: str) -> bool:
    if service_name in ANYONE_SERVICES:
        return True
    return (service_name in MENS_SERVICES) == (first_name in MALE_FIRST)


WALK_IN_FIRST = [
    "Adam",
    "Alicia",
    "Arjun",
    "Bella",
    "Calvin",
    "Deepa",
    "Ethan",
    "Fiona",
    "Hui Min",
    "Imran",
    "Jia Yi",
    "Kenji",
    "Leah",
    "Marcus",
    "Nur",
    "Omar",
    "Pooja",
    "Rachel",
    "Sam",
    "Tasha",
]
WALK_IN_LAST = [
    "Abdullah",
    "Baker",
    "Chong",
    "Fernandez",
    "Ho",
    "Ibrahim",
    "Jones",
    "Krishnan",
    "Loh",
    "Mohd",
    "Nair",
    "Ooi",
    "Quek",
    "Raj",
    "Saw",
    "Thomas",
    "Vasquez",
    "Yap",
]


def _walk_in_names(rng: random.Random, count: int) -> list[tuple[str, str]]:
    names: set[tuple[str, str]] = set()
    while len(names) < count:
        names.add((rng.choice(WALK_IN_FIRST), rng.choice(WALK_IN_LAST)))
    return sorted(names)


class Command(BaseCommand):
    help = "Load demo team, services, clients and appointments around the current date."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--reset", action="store_true", help="Delete existing data first.")
        parser.add_argument("--timezone", default="Asia/Kuala_Lumpur")
        parser.add_argument("--seed", type=int, default=42)

    def handle(self, *args: Any, **options: Any) -> None:
        if (User.objects.exists() or Appointment.objects.exists()) and not options["reset"]:
            raise CommandError("Data already exists. Use --reset to replace it.")
        rng = random.Random(options["seed"])
        with transaction.atomic():
            if options["reset"]:
                AppointmentEvent.objects.all().delete()
                Appointment.objects.all().delete()
                Client.objects.all().delete()
                TimeOff.objects.all().delete()
                WorkingHours.objects.all().delete()
                StaffService.objects.all().delete()
                Service.objects.all().delete()
                User.objects.all().delete()
            counts = self._seed(rng, options["timezone"])
        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {counts['users']} team members, {counts['services']} services, "
                f"{counts['clients']} clients and {counts['appointments']} appointments. "
                f"Sign in as owner@chairtime.test / {DEMO_PASSWORD}"
            )
        )

    # -----------------------------------------------------------------------------------------

    def _seed(self, rng: random.Random, tz_name: str) -> dict[str, int]:
        salon = SalonSettings.load()
        salon.name = "Juniper & Co. Hair Studio"
        salon.tagline = "Cuts, colour and fades in Bangsar"
        salon.phone = "+60 3-2201 8890"
        salon.address = "12 Jalan Telawi 3, Bangsar Baru, 59100 Kuala Lumpur"
        salon.timezone = tz_name
        salon.currency = "MYR"
        salon.slot_step_minutes = 15
        salon.min_notice_minutes = 120
        salon.booking_horizon_days = 60
        salon.cancel_cutoff_hours = 24
        salon.no_show_flag_threshold = 2
        salon.online_booking_enabled = True
        salon.save()

        users = {}
        for email, name, role, books, color, bio in TEAM:
            users[email] = User.objects.create_user(
                email=email,
                password=DEMO_PASSWORD,
                display_name=name,
                role=role,
                takes_bookings=books,
                color=color,
                bio=bio,
                is_staff=role == Role.OWNER,
            )

        services = {}
        for order, (name, cat, mins, buf, price, rebook, online) in enumerate(SERVICES):
            services[name] = Service.objects.create(
                name=name,
                category=cat,
                duration_minutes=mins,
                buffer_minutes=buf,
                price=Decimal(price),
                rebook_after_days=rebook,
                online_bookable=online,
                sort_order=order,
            )
        for email, names in SKILLS.items():
            for name in names:
                StaffService.objects.create(
                    staff=users[email],
                    service=services[name],
                    duration_override=OVERRIDES.get((email, name)),
                )
        for email, days in HOURS.items():
            for weekday, blocks in days.items():
                for start, end in blocks:
                    WorkingHours.objects.create(
                        staff=users[email], weekday=weekday, start_time=start, end_time=end
                    )

        tz = salon.tz
        now = clock.now()
        today = now.astimezone(tz).date()
        # Daniel is on a course next Friday.
        friday = today + timedelta(days=(4 - today.weekday()) % 7 + 7)
        TimeOff.objects.create(
            staff=users["daniel@chairtime.test"],
            starts_at=local_datetime(friday, time(0), tz),
            ends_at=local_datetime(friday + timedelta(days=1), time(0), tz),
            reason="Training course",
        )

        regulars = [
            self._client(i, first, last, notes) for i, (first, last, notes) in enumerate(CLIENTS)
        ]
        walk_ins = [
            self._client(len(CLIENTS) + i, first, last, "")
            for i, (first, last) in enumerate(_walk_in_names(rng, 45))
        ]
        bookable = [u for u in users.values() if u.takes_bookings]
        skills = {
            u.pk: list(StaffService.objects.filter(staff=u).select_related("service"))
            for u in bookable
        }

        # 1. Regulars come back on their own rhythm with their own stylist. About one in five
        #    has drifted away (no booking since their due date): the "due back" list.
        for client in regulars:
            options = [
                sk
                for member_skills in skills.values()
                for sk in member_skills
                if sk.service.name == PREFERRED.get(client.first_name)
                or (
                    client.first_name not in PREFERRED and suits(client.first_name, sk.service.name)
                )
            ]
            skill = rng.choice(options)
            member = skill.staff
            interval = skill.service.rebook_after_days or 35
            lapsed = client.pk % 5 == 3
            offset = -84 + rng.randint(0, interval)
            stop = rng.randint(-interval - 20, -interval + 5) if lapsed else 15
            while offset < min(stop, 15):
                day = today + timedelta(days=offset)
                if client.first_name != "Jason":
                    self._book_near(rng, salon, member, skill, day, now, client)
                offset += max(7, round(interval * rng.uniform(0.8, 1.15)))

        # 2. Walk-ins and one-off clients fill the rest of each day.
        for offset in range(-84, 15):
            day = today + timedelta(days=offset)
            for member in bookable:
                if offset < 0:
                    target = rng.randint(2, 4)
                elif offset == 0:
                    target = 6
                else:
                    target = max(0, rng.randint(0, 3) - offset // 4)
                for _ in range(target):
                    skill = rng.choice(skills[member.pk])
                    fits = [c for c in walk_ins if suits(c.first_name, skill.service.name)]
                    self._book_near(
                        rng, salon, member, skill, day, now, rng.choice(fits), exact=True
                    )

        # A client who keeps missing appointments, so the flag shows up.
        jason = next(c for c in regulars if c.first_name == "Jason")
        for weeks in (3, 7):
            self._force_no_show(salon, jason, users["hafiz@chairtime.test"], today, weeks, now)
        return {
            "users": len(users),
            "services": len(services),
            "clients": Client.objects.count(),
            "appointments": Appointment.objects.count(),
        }

    def _client(self, index: int, first: str, last: str, notes: str) -> Client:
        slug = f"{first}.{last}".lower().replace(" ", "").replace("'", "")
        return Client.objects.create(
            first_name=first,
            last_name=last,
            email=f"{slug}{index}@example.com" if index % 6 != 5 else None,
            phone=f"+60 1{index % 9 + 1}-{(3_100_000 + index * 7_919) % 10_000_000:07d}",
            notes=notes,
        )

    def _book_near(
        self,
        rng: random.Random,
        salon: SalonSettings,
        member: User,
        skill: StaffService,
        day: date,
        now: datetime,
        client: Client,
        *,
        exact: bool = False,
    ) -> Appointment | None:
        """Book on ``day`` or, failing that, a day or two later (the stylist may be off)."""
        for shift in (0,) if exact else (0, 1, 2, -1, 3):
            when = day + timedelta(days=shift)
            # Past days and today are generated as if booked in advance.
            as_of = (
                day_bounds(when, salon.tz).start if when <= now.astimezone(salon.tz).date() else now
            )
            slots = find_slots(skill.service, when, now=as_of, staff=member, salon=salon)
            if slots:
                return self._create(
                    rng, salon, member, skill.service, rng.choice(slots).start, now, client
                )
        return None

    def _create(
        self,
        rng: random.Random,
        salon: SalonSettings,
        member: User,
        service: Service,
        start: datetime,
        now: datetime,
        client: Client,
    ) -> Appointment:
        skill = StaffService.objects.get(staff=member, service=service)
        end = start + timedelta(minutes=skill.duration)
        blocked = end + timedelta(minutes=service.buffer_minutes)
        roll = rng.random()
        late = False
        if end <= now:
            if roll < 0.05:
                status = AppointmentStatus.NO_SHOW
            elif roll < 0.12:
                status = AppointmentStatus.CANCELLED
                late = roll < 0.07
            else:
                status = AppointmentStatus.COMPLETED
        elif start <= now:
            status = AppointmentStatus.IN_SERVICE
        elif roll < 0.06:
            status = AppointmentStatus.CANCELLED
        elif start - now < timedelta(days=2) or roll < 0.5:
            status = AppointmentStatus.CONFIRMED
        else:
            status = AppointmentStatus.BOOKED
        source = Source.ONLINE if rng.random() < 0.35 else Source.DESK
        booked_at = min(start - timedelta(days=rng.randint(1, 20)), now)
        appointment = Appointment.objects.create(
            client=client,
            staff=member,
            service=service,
            starts_at=start,
            ends_at=end,
            blocked_until=blocked,
            status=status,
            source=source,
            price=service.price,
            late_cancellation=late,
            cancel_reason="Feeling unwell" if status == AppointmentStatus.CANCELLED else "",
            status_changed_at=min(start, now),
        )
        Appointment.objects.filter(pk=appointment.pk).update(created_at=booked_at)
        label = "Client (online)" if source == Source.ONLINE else "Nora Aziz"
        AppointmentEvent.objects.create(
            appointment=appointment,
            kind="booked",
            to_status=AppointmentStatus.BOOKED,
            actor_label=label,
            detail=f"{service} with {member}",
            at=booked_at,
        )
        if status != AppointmentStatus.BOOKED:
            AppointmentEvent.objects.create(
                appointment=appointment,
                kind=status,
                from_status=AppointmentStatus.BOOKED,
                to_status=status,
                actor_label=str(member),
                at=min(start, now),
            )
        return appointment

    def _force_no_show(
        self,
        salon: SalonSettings,
        client: Client,
        member: User,
        today: date,
        weeks_ago: int,
        now: datetime,
    ) -> None:
        day = today - timedelta(weeks=weeks_ago)
        service = Service.objects.get(name="Men's cut")
        slots = find_slots(service, day, now=day_bounds(day, salon.tz).start, staff=member)
        if not slots:
            return
        start = slots[0].start
        end = start + timedelta(minutes=service.duration_minutes)
        appointment = Appointment.objects.create(
            client=client,
            staff=member,
            service=service,
            starts_at=start,
            ends_at=end,
            blocked_until=end + timedelta(minutes=service.buffer_minutes),
            status=AppointmentStatus.NO_SHOW,
            source=Source.ONLINE,
            price=service.price,
            status_changed_at=start,
        )
        AppointmentEvent.objects.create(
            appointment=appointment,
            kind="no_show",
            from_status=AppointmentStatus.CONFIRMED,
            to_status=AppointmentStatus.NO_SHOW,
            actor_label=str(member),
            at=min(end, now),
        )
