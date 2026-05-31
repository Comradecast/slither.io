from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path


@dataclass
class RecordingSession:
    path: Path
    records: int = 0


class BridgeControlState:
    def __init__(self, recordings_dir: Path | str = "reports/session_recordings"):
        self.active_client_id: int | None = None
        self.behavior_mode = "normal"
        self.recording = False
        self.recording_session: RecordingSession | None = None
        self.recordings_dir = Path(recordings_dir)
        self._next_recording_index = 0

    def activate_client(self, client_id: int) -> None:
        self.active_client_id = client_id

    def is_active_client(self, client_id: int) -> bool:
        return client_id == self.active_client_id

    def apply_control_packet(self, client_id: int, packet: dict) -> None:
        if not self.is_active_client(client_id):
            return

        behavior_mode = packet.get("behavior_mode")
        if behavior_mode in {"normal", "shadow"}:
            self.behavior_mode = behavior_mode

        if "recording" in packet:
            self.set_recording(bool(packet["recording"]), reason="manual_stop")

    def set_recording(self, recording: bool, reason: str = "manual_stop") -> None:
        if recording == self.recording:
            return
        self.recording = recording
        if recording:
            self.start_recording_session()
        else:
            self.finish_recording_session(reason=reason)

    def start_recording_session(self) -> None:
        if self.recording_session is not None:
            return
        self.recordings_dir.mkdir(parents=True, exist_ok=True)
        self._next_recording_index += 1
        path = self.recordings_dir / f"session_{self._next_recording_index:04d}.jsonl"
        self.recording_session = RecordingSession(path=path)

    def finish_recording_session(self, reason: str = "manual_stop") -> None:
        if self.recording_session is None:
            return
        session = self.recording_session
        session.path.parent.mkdir(parents=True, exist_ok=True)
        with session.path.open("a", encoding="utf-8") as handle:
            handle.write(f'{{"type":"finish","reason":"{reason}","records":{session.records}}}\n')
        self.recording_session = None

    def death_event(self) -> None:
        if self.recording:
            self.recording = False
            self.finish_recording_session(reason="death_event")


class ActiveClientRegistry:
    def __init__(self):
        self._next_client_id = 0
        self.active_client_id: int | None = None

    def connect(self) -> int:
        self._next_client_id += 1
        self.active_client_id = self._next_client_id
        return self.active_client_id

    def is_active(self, client_id: int) -> bool:
        return client_id == self.active_client_id


async def close_stale_client(websocket) -> None:
    try:
        await websocket.close()
    except (asyncio.CancelledError, Exception):
        return
