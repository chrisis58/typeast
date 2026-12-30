"""Independent wire formats and the version of the installed distribution."""
from functools import cache


CLI_SCHEMA_VERSION = 2
BUILD_REPORT_SCHEMA_VERSION = 1
PARSED_DOCUMENT_SCHEMA_VERSION = 3


@cache
def typeast_version() -> str:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version('typeast')
    except PackageNotFoundError:
        return 'unknown'
