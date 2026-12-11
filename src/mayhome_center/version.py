"""Single application version authority, readable without Git or installed metadata."""
import re

__version__ = "0.6.0"
SEMVER = re.compile(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?")


def validate_version(value):
    if not isinstance(value, str) or not SEMVER.fullmatch(value):
        raise ValueError("Invalid application semantic version")
    core = value.split("+", 1)[0]
    if "-" in core:
        prerelease = core.split("-", 1)[1]
        if any(part.isdigit() and len(part) > 1 and part.startswith("0") for part in prerelease.split(".")):
            raise ValueError("Invalid application semantic version")
    return value


def application_version():
    return validate_version(__version__)
