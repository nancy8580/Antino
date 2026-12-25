"""Check that a quote from the AI really appears in a document.

Shared by the policy assistant and resume screening: in both, the AI must back
every claim with a line copied from the real text, and plain Python decides
whether that line is really there.
"""

QUOTE_MARKS = "\"'“”‘’ "


def normalise_spacing(text: str) -> str:
    """Collapse every run of spaces, tabs and line breaks into one space.

    PDF and Word text break lines in the middle of sentences, so a correct quote
    can differ from the stored text only in where the spaces and line breaks are.
    """
    return " ".join(text.split())


def clean_quote(quote: object) -> str:
    """Return the quote with spacing normalised and surrounding quotation marks removed.

    Models often wrap a quote in quotation marks. Anything that is not text
    becomes "", which never matches.
    """
    if not isinstance(quote, str):
        return ""
    return normalise_spacing(quote).strip(QUOTE_MARKS)


def quote_found(quote: str, text: str, min_chars: int) -> bool:
    """Tell whether a cleaned quote is long enough and appears word for word in the text."""
    return len(quote) >= min_chars and quote in normalise_spacing(text)
