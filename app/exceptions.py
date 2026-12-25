"""The two kinds of refusal every module uses, so routes can handle them in one way."""


class RuleError(ValueError):
    """A request breaks a business rule. The message is written for the user and shown as-is."""


class NotAllowed(Exception):
    """The user has no right to do this at all. Answered with a 403 page."""
