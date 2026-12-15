"""Tests for the HTTP API, through FastAPI's TestClient.

The app is created with `run_inline=True`, so uploads are processed before
the upload request returns. Tests see a finished job without threads or
waiting.
"""

import pytest
from conftest import midi_length, midi_note_count
from fastapi.testclient import TestClient

from simplysheet.api.main import create_app


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(data_dir=tmp_path / "data", run_inline=True))


def upload(client, path, name=None):
    with open(path, "rb") as f:
        return client.post("/api/scores", files={"file": (name or path.name, f)})


def test_health(client):
    body = client.get("/api/health").json()
    assert body["ok"] is True
    assert "available" in body["omr"]
    assert ".png" in body["accepted_suffixes"]


def test_upload_musicxml_then_play(client, piano_path):
    response = upload(client, piano_path)
    assert response.status_code == 202
    job = response.json()
    assert job["status"] == "ready", job["error"]
    assert job["used_omr"] is False
    assert job["summary"]["hands"] == ["right", "left", "both"]
    assert job["summary"]["title"] == "piano"  # falls back to the file name

    # Polling the job returns the same state.
    assert client.get(f"/api/scores/{job['id']}").json()["status"] == "ready"

    both = client.get(f"/api/scores/{job['id']}/midi")
    assert both.status_code == 200
    assert both.headers["content-type"] == "audio/midi"
    assert midi_note_count(both.content) == 32

    right = client.get(f"/api/scores/{job['id']}/midi", params={"hand": "right"})
    assert midi_note_count(right.content) == 16

    half = client.get(f"/api/scores/{job['id']}/midi", params={"hand": "left", "speed": 0.5})
    assert midi_length(half.content) == pytest.approx(2 * midi_length(both.content), abs=0.05)

    part = client.get(f"/api/scores/{job['id']}/midi", params={"start": 2, "end": 3})
    assert midi_note_count(part.content) == 16


def test_upload_image_uses_omr(client, fake_audiveris, voice_piano_path, blank_png):
    fake_audiveris(voice_piano_path)
    job = upload(client, blank_png).json()
    assert job["status"] == "ready", job["error"]
    assert job["used_omr"] is True
    assert job["summary"]["hands"] == ["right", "left", "both", "all"]

    xml = client.get(f"/api/scores/{job['id']}/musicxml")
    assert xml.status_code == 200
    assert b"score-partwise" in xml.content


def test_failed_omr_is_reported(client, fake_audiveris, blank_png):
    fake_audiveris(None)  # exports nothing
    job = upload(client, blank_png).json()
    assert job["status"] == "failed"
    assert "exported no MusicXML" in job["error"]
    assert client.get(f"/api/scores/{job['id']}/midi").status_code == 409


@pytest.mark.parametrize(
    "params, message",
    [
        ({"hand": "feet"}, "hand must be one of"),
        ({"speed": 5}, "speed must be between"),
        ({"start": 1}, "both start and end"),
        ({"start": 2, "end": 99}, "outside this piece"),
    ],
)
def test_bad_playback_requests(client, piano_path, params, message):
    job = upload(client, piano_path).json()
    response = client.get(f"/api/scores/{job['id']}/midi", params=params)
    assert response.status_code == 400
    assert message in response.json()["detail"]


def test_left_hand_of_melody_is_400(client, melody_path):
    job = upload(client, melody_path).json()
    response = client.get(f"/api/scores/{job['id']}/midi", params={"hand": "left"})
    assert response.status_code == 400


def test_unknown_job_is_404(client):
    assert client.get("/api/scores/doesnotexist").status_code == 404


def test_unsupported_upload_is_400(client, tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("not music")
    response = upload(client, path)
    assert response.status_code == 400
    assert ".txt" in response.json()["detail"]
