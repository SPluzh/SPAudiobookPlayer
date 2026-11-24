"""Characterization tests for ListeningTracker (Section 3.0 Safety Net)."""

from unittest.mock import MagicMock

import pytest

from listening_tracker import ListeningTracker


def test_start_and_end_session():
    db = MagicMock()
    db.create_listening_session.return_value = 42
    tracker = ListeningTracker(db)

    tracker.start_session(1, speed=1.2)
    assert tracker.current_session_id == 42
    assert tracker.current_audiobook_id == 1

    tracker.end_session()
    db.close_listening_session.assert_called_once()
    assert tracker.current_session_id is None


def test_update_session_accumulates_and_flushes():
    db = MagicMock()
    db.create_listening_session.return_value = 7
    tracker = ListeningTracker(db)
    tracker.FLUSH_INTERVAL = 5.0
    tracker.start_session(1, speed=1.0)

    # Simulate elapsed 6s via last_update_time
    from datetime import datetime, timedelta
    tracker.last_update_time = datetime.now() - timedelta(seconds=6)
    tracker.update_session(True, 1.0)

    # Flush happens when accumulated_seconds >= FLUSH_INTERVAL on subsequent tick
    tracker.last_update_time = datetime.now() - timedelta(seconds=6)
    tracker.update_session(True, 1.0)
    db.update_listening_session.assert_called()
    assert tracker.accumulated_seconds == 0.0


def test_switch_audiobook_closes_old_and_starts_new():
    db = MagicMock()
    db.create_listening_session.side_effect = [10, 11]
    tracker = ListeningTracker(db)

    tracker.start_session(1, speed=1.0)
    tracker.switch_audiobook(2, speed=1.5)

    db.close_listening_session.assert_called_once()
    assert tracker.current_session_id == 11
    assert tracker.current_audiobook_id == 2
