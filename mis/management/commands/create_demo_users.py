"""Create hosted demonstration roles without changing existing accounts."""

import os

from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.core.exceptions import ValidationError
from django.contrib.auth.password_validation import validate_password

from mis.roles import provision_roles


ROLE_USERS = {
    "manager": "Manager",
    "cashier": "Cashier",
    "storekeeper": "Storekeeper",
}


class Command(BaseCommand):
    help = "Create missing demonstration accounts using NSOS_*_PASSWORD environment values."

    @transaction.atomic
    def handle(self, *args, **options):
        provision_roles()
        missing = [username for username in ROLE_USERS if not User.objects.filter(username=username).exists()]
        passwords = {username: os.environ.get(f"NSOS_{username.upper()}_PASSWORD") for username in missing}
        if any(not value for value in passwords.values()):
            required = ", ".join(f"NSOS_{username.upper()}_PASSWORD" for username in missing)
            raise CommandError(f"Set environment-supplied passwords for accounts that do not exist: {required}.")
        for username, password in passwords.items():
            try:
                validate_password(password, user=User(username=username))
            except ValidationError as exc:
                raise CommandError(f"The supplied password for '{username}' does not meet Django's password rules.") from exc

        created = []
        for username, role in ROLE_USERS.items():
            user = User.objects.filter(username=username).first()
            group = Group.objects.get(name=role)
            if user:
                if not user.groups.filter(pk=group.pk).exists():
                    raise CommandError(f"Existing account '{username}' is not assigned to the expected role. No account was changed.")
                continue
            user = User.objects.create_user(username=username, password=passwords[username], first_name=role)
            user.groups.add(group)
            created.append(username)
        self.stdout.write(self.style.SUCCESS(
            f"Created {', '.join(created)}." if created else "All demonstration accounts already exist; no accounts or passwords were changed."
        ))
