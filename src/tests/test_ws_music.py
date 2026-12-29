import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from run_server import app

WS_PATH = "/ws/music"
VALID_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

client = TestClient(app)


def test_connect_and_close():
    with client.websocket_connect(WS_PATH):
        pass


def test_wrong_path_rejected():
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/does-not-exist"):
            pass


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"url": "https://youtu.be/x"},  # thiếu index
        {"url": 123, "start_index": 0, "end_index": 1},  # sai kiểu
        {"url": "not-a-url", "start_index": "a", "end_index": "b"},
    ],
)
def test_invalid_payload_does_not_crash(payload):
    # Server phải trả lỗi hoặc đóng kết nối, không được treo
    with client.websocket_connect(WS_PATH) as ws:
        ws.send_json(payload)
        try:
            ws.receive_json()
        except WebSocketDisconnect:
            pass


def test_non_json_message():
    with client.websocket_connect(WS_PATH) as ws:
        ws.send_text("not json")
        try:
            ws.receive_json()
        except WebSocketDisconnect:
            pass


PLAYLIST = "https://music.youtube.com/playlist?list=PLKXe1HzhulvNHCI_v3aYjFNOdA947qru9"
MAX_MESSAGES = 50  # chặn treo vô hạn nếu server không gửi complete


def collect(ws):
    """Nhận message tới khi có {"status": "complete"}."""
    segments = []
    for _ in range(MAX_MESSAGES):
        msg = ws.receive_json()
        if msg.get("status") == "complete":
            return segments, msg
        segments.append(msg)
    pytest.fail("server không gửi status=complete")


@pytest.fixture(scope="module")
def result():
    with client.websocket_connect(WS_PATH) as ws:
        ws.send_json({"url": PLAYLIST, "start_index": 0, "end_index": 5})
        return collect(ws)


@pytest.mark.network
def test_ends_with_complete(result):
    _, final = result
    assert final == {"status": "complete"}


@pytest.mark.network
def test_segment_shape(result):
    segments, _ = result
    assert segments
    for seg in segments:
        assert seg["success"] is True
        assert seg["error"] is None
        assert isinstance(seg["segment"], str)
        assert isinstance(seg["tracks"], list)


@pytest.mark.network
def test_total_tracks_matches_range(result):
    segments, _ = result
    total = sum(len(s["tracks"]) for s in segments)
    assert total == 5


@pytest.mark.network
def test_segment_range_label(result):
    segments, _ = result
    assert segments[0]["segment"].split("-")[0] == "1"
    assert segments[-1]["segment"].split("-")[1] == "5"


@pytest.mark.network
def test_track_fields(result):
    segments, _ = result
    for seg in segments:
        for title, url, duration, stream_url, thumb in seg["tracks"]:
            assert isinstance(title, str) and title
            assert url.startswith("https://www.youtube.com/watch?v=")
            assert isinstance(duration, int) and duration > 0
            assert stream_url.startswith("https://") and "googlevideo.com" in stream_url
            assert thumb.startswith("https://i.ytimg.com/")


@pytest.mark.network
def test_no_duplicate_tracks(result):
    segments, _ = result
    urls = [t[1] for s in segments for t in s["tracks"]]
    assert len(urls) == len(set(urls))


@pytest.mark.network
def test_single_track_range():
    with client.websocket_connect(WS_PATH) as ws:
        ws.send_json({"url": PLAYLIST, "start_index": 0, "end_index": 1})
        segments, final = collect(ws)
    assert sum(len(s["tracks"]) for s in segments) == 1
    assert final["status"] == "complete"
