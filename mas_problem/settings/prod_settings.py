from .extra_settings import load_extra_settings
from .test_settings import *  # pylint: disable=unused-wildcard-import, wildcard-import

DEBUG = False

ALLOWED_HOSTS = [
    "masproblem.strom.sk",
]

INSTALLED_APPS = [*INSTALLED_APPS, "dockerflow.django"]

globals().update(load_extra_settings())
