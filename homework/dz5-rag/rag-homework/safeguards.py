"""Small safeguards for the classroom RAG application."""

import re
from pathlib import Path

EMAIL = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")
REDACTION = "[email removed]"


def redact_question(question):
    """Return the cleaned question and the number of replacements."""
    # TODO: replace matches of EMAIL with REDACTION and return both values.
    return question, 0


def verified_source(results, expected_source, excerpt):
    """Return the expected source name only if a retrieved passage contains the excerpt."""
    if not expected_source or not excerpt:
        return None
    # Each result has result["content"]["text"] and
    # result["location"]["s3Location"]["uri"]. Path(uri).name gives the file name.
    # TODO: confirm the file name and excerpt in the same result; normalize whitespace.
    return None
