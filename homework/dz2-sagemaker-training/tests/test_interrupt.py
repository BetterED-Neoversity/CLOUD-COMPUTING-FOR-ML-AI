"""launch/interrupt.py finds the resume line even when the first page of filter_log_events is empty."""
from launch.interrupt import resume_lines

RESUME = "resumed from checkpoint at iteration 50"


class Logs:
    """CloudWatch Logs with an empty first page that still has a nextToken, as the real API returns."""

    PAGES = [{"events": [], "nextToken": "t1"}, {"events": [{"message": RESUME}]}]

    def filter_log_events(self, **kwargs):
        return self.PAGES[1] if kwargs.get("nextToken") else self.PAGES[0]

    def get_paginator(self, operation):
        assert operation == "filter_log_events"
        logs = self

        class Paginator:
            def paginate(self, **kwargs):
                token = None
                while True:
                    page = logs.filter_log_events(**kwargs, **({"nextToken": token} if token else {}))
                    yield page
                    token = page.get("nextToken")
                    if not token:
                        return

        return Paginator()


def test_resume_line_on_a_later_page():
    assert resume_lines(Logs(), "tlc-x-train-1", tries=1) == [RESUME]


def test_no_line_after_the_last_try(monkeypatch):
    monkeypatch.setattr("launch.interrupt.time.sleep", lambda s: None)
    logs = Logs()
    logs.PAGES = [{"events": []}]
    assert resume_lines(logs, "tlc-x-train-1", tries=3) == []
