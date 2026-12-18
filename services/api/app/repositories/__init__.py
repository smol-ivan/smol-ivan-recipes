"""Database access for the API routers. Routers map the errors raised here to HTTP responses."""


class ConflictError(Exception):
    """A unique value (recipe slug, ingredient name) is already taken."""


class InvalidReferenceError(Exception):
    """The request points to rows that do not exist, such as an unknown ingredient id."""
