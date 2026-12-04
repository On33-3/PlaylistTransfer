"""Sessions are saved encrypted with Windows (DPAPI), tied to the Windows user: another user, or a copy of
the file on another PC, can't read them (the user's request, 2026-12-04: fix every security gap)."""
from __future__ import annotations

import logging

from app.storage import secret


def test_a_secret_is_never_written_in_plain_text(tmp_path):
    f = tmp_path / "session.json"
    secret.write_secret(f, '{"access_token": "tok-12345"}')
    raw = f.read_bytes()
    assert raw.startswith(secret.MAGIC) and b"tok-12345" not in raw
    assert secret.read_secret(f) == '{"access_token": "tok-12345"}'


def test_a_missing_file_is_no_secret(tmp_path):
    assert secret.read_secret(tmp_path / "nothing.json") is None


def test_a_session_saved_by_an_older_version_is_encrypted_the_first_time_it_is_read(tmp_path):
    f = tmp_path / "session.json"
    f.write_text('{"access_token": "old-plain"}', encoding="utf-8")
    assert secret.read_secret(f) == '{"access_token": "old-plain"}'
    assert f.read_bytes().startswith(secret.MAGIC) and b"old-plain" not in f.read_bytes()
    assert secret.read_secret(f) == '{"access_token": "old-plain"}'


def test_a_session_that_cant_be_decrypted_is_no_session_and_is_left_alone(tmp_path, caplog):
    """Copied from another PC or another Windows user: the service asks to reconnect, nothing crashes."""
    f = tmp_path / "session.json"
    f.write_bytes(secret.MAGIC + b"not something Windows encrypted")
    with caplog.at_level(logging.INFO):
        assert secret.read_secret(f) is None
    assert f.read_bytes() == secret.MAGIC + b"not something Windows encrypted"
    assert "decrypt" in caplog.text.lower()


def test_writing_replaces_the_whole_file(tmp_path):
    f = tmp_path / "session.json"
    secret.write_secret(f, "first, a long text " * 50)
    secret.write_secret(f, "second")
    assert secret.read_secret(f) == "second"
    assert [p.name for p in tmp_path.iterdir()] == ["session.json"]          # no temporary file left behind
