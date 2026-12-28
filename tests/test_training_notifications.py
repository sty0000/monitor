from monitor.training_notifications import NotificationEvent, TrainingNotificationTemplate


def test_training_notification_template_includes_training_context() -> None:
    subject, body = TrainingNotificationTemplate().render(
        NotificationEvent("TRAINING_STALLED_ALERT", "alert", {
            "status": "SUSPECTED_STALLED", "source": "filesystem",
            "heartbeat_age_seconds": 198.0, "details": {"latest_path": "/private/job"},
        }, "stalled")
    )

    assert "TRAINING_STALLED_ALERT" in subject
    assert "SUSPECTED_STALLED" in body
    assert "filesystem" in body
    assert "heartbeat_age_seconds: 198.0" in body
    assert "/private/job" not in body
