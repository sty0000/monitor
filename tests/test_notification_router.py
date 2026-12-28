from monitor.notification_router import NotificationRouter


class FailingNotifier:
    def send(self, subject: str, body: str) -> None:
        raise RuntimeError("failed")


class RecordingNotifier:
    def __init__(self) -> None:
        self.messages = []

    def send(self, subject: str, body: str) -> None:
        self.messages.append((subject, body))


def test_notification_router_fails_over_without_runtime_side_effects() -> None:
    recording = RecordingNotifier()
    report = NotificationRouter({"primary": FailingNotifier(), "backup": recording}).deliver("subject", "body", ["primary", "backup"])

    assert report.attempted == ("primary", "backup")
    assert report.delivered == ("backup",)
    assert report.failures == ("primary",)
    assert recording.messages == [("subject", "body")]
