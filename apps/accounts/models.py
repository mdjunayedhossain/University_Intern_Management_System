from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """
    Custom user model for UIMS.

    It is defined at the very start of the project because Django does not
    allow switching to a custom user model after the first migration.
    Roles and approval status are added in the authentication step.
    """

    pass
