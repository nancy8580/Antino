"""One-time messages ("Leave request sent") carried across a redirect in the session."""

from fastapi import Request


def flash(request: Request, text: str, kind: str = "success") -> None:
    """Remember a message to show on the next page the user sees.

    Needed because after a successful form post the app redirects (so a refresh
    does not resubmit), and the message must survive that redirect.
    """
    request.session["flash"] = {"text": text, "kind": kind}


def pop_flash(request: Request) -> dict[str, str] | None:
    """Take the waiting message, if any, so it is shown exactly once."""
    return request.session.pop("flash", None)
