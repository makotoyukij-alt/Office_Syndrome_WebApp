from backend.services.detection_service import _risk_episode_summary


def test_risk_summary_counts_episodes_without_summing_cumulative_samples():
    records = [
        {"posture_status": "WARNING", "risk_duration": 2},
        {"posture_status": "WARNING", "risk_duration": 8},
        {"posture_status": "WARNING", "risk_duration": 14},
        {"posture_status": "GOOD", "risk_duration": 0},
        {"posture_status": "WARNING", "risk_duration": 3},
    ]

    assert _risk_episode_summary(records) == (2, 17)


def test_risk_summary_starts_new_episode_when_camera_timer_resets():
    records = [
        {"posture_status": "WARNING", "risk_duration": 18},
        {"posture_status": "WARNING", "risk_duration": 2},
    ]

    assert _risk_episode_summary(records) == (2, 20)
