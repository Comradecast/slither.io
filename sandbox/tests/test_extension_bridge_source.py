from pathlib import Path

from sandbox.extension_bridge.bot_bridge import BridgeControlState


SOURCE = Path("sandbox/extension_bridge/bot_bridge.py")


def _source() -> str:
    return SOURCE.read_text(encoding="utf-8")


def test_duplicate_client_source_ignores_stale_control_state():
    source = _source()

    assert "active_client_id" in source
    assert "def is_active_client" in source
    assert "if not self.is_active_client(client_id):" in source
    assert "return" in source[source.index("if not self.is_active_client(client_id):"):]


def test_new_client_state_overrides_stale_client_packets(tmp_path):
    bridge = BridgeControlState(recordings_dir=tmp_path)
    bridge.activate_client(1)
    bridge.apply_control_packet(1, {"behavior_mode": "shadow"})
    bridge.activate_client(2)
    bridge.apply_control_packet(1, {"behavior_mode": "normal", "recording": True})

    assert bridge.behavior_mode == "shadow"
    assert bridge.recording is False

    bridge.apply_control_packet(2, {"behavior_mode": "normal"})

    assert bridge.behavior_mode == "normal"


def test_repeated_recording_true_packets_do_not_create_multiple_sessions(tmp_path):
    bridge = BridgeControlState(recordings_dir=tmp_path)
    bridge.activate_client(1)

    bridge.apply_control_packet(1, {"recording": True})
    first_session = bridge.recording_session
    bridge.apply_control_packet(1, {"recording": True})

    assert bridge.recording is True
    assert bridge.recording_session is first_session
    assert len(list(tmp_path.glob("session_*.jsonl"))) == 0


def test_repeated_recording_false_packets_do_not_finalize_repeatedly(tmp_path):
    bridge = BridgeControlState(recordings_dir=tmp_path)
    bridge.activate_client(1)

    bridge.apply_control_packet(1, {"recording": True})
    bridge.apply_control_packet(1, {"recording": False})
    bridge.apply_control_packet(1, {"recording": False})

    recordings = list(tmp_path.glob("session_*.jsonl"))
    assert bridge.recording is False
    assert bridge.recording_session is None
    assert len(recordings) == 1
    assert recordings[0].read_text(encoding="utf-8").count('"type":"finish"') == 1


def test_death_event_finalizes_once(tmp_path):
    bridge = BridgeControlState(recordings_dir=tmp_path)
    bridge.activate_client(1)

    bridge.apply_control_packet(1, {"recording": True})
    bridge.death_event()
    bridge.death_event()

    recordings = list(tmp_path.glob("session_*.jsonl"))
    assert len(recordings) == 1
    assert recordings[0].read_text(encoding="utf-8").count('"reason":"death_event"') == 1
