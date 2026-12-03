# (c) 2025 Ansible Project
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function


__metaclass__ = type

import os

from unittest.mock import MagicMock, patch

import pytest

from ansible.errors import AnsibleError
from ansible.module_utils.connection import ConnectionError
from ansible.plugins.action import ActionBase

from ansible_collections.ansible.netcommon.plugins.action.net_put import ActionModule


@pytest.fixture(name="net_put_action")
def net_put_action_fixture(tmp_path):
    action = object.__new__(ActionModule)
    action._loader = MagicMock()
    action._loader.get_basedir.return_value = str(tmp_path)
    return action, tmp_path


def test_handle_existing_file_calls_get_file_same_checksum(net_put_action):
    """Idempotent path: get_file pulls remote copy; matching checksums -> False."""
    action, tmp_path = net_put_action
    src = tmp_path / "local.txt"
    src.write_text("identical-bytes\n")

    conn = MagicMock()

    def _get_file(source=None, destination=None, **kwargs):
        with open(destination, "w") as fp:
            fp.write("identical-bytes\n")

    conn.get_file.side_effect = _get_file

    result = ActionModule._handle_existing_file(
        action, conn, str(src), "/remote/running.cfg", "sftp", 99
    )
    assert result is False
    conn.get_file.assert_called_once()
    call_kw = conn.get_file.call_args[1]
    assert call_kw["source"] == "/remote/running.cfg"
    assert call_kw["proto"] == "sftp"
    assert call_kw["timeout"] == 99


def test_handle_existing_file_missing_remote_returns_true(net_put_action):
    """Remote dest missing -> get_file fails with expected message -> True (must copy)."""
    action, tmp_path = net_put_action
    src = tmp_path / "local.txt"
    src.write_text("new")

    conn = MagicMock()
    conn.get_file.side_effect = AnsibleError("No such file or directory on device")

    result = ActionModule._handle_existing_file(
        action, conn, str(src), "/remote/missing", "scp", 10
    )
    assert result is True


def test_handle_existing_file_connection_error_missing_remote(net_put_action):
    """ConnectionError with File doesn't exist substring -> True."""
    action, tmp_path = net_put_action
    src = tmp_path / "local.txt"
    src.write_text("x")
    conn = MagicMock()
    conn.get_file.side_effect = ConnectionError("File doesn't exist")

    result = ActionModule._handle_existing_file(action, conn, str(src), "/r/x", "sftp", 5)
    assert result is True


def test_net_put_run_iosxr_no_response_from_server_warns(tmp_path):
    """IOSXR copy_file can raise 'No response from server'; emit specific warning."""
    src = tmp_path / "payload.bin"
    src.write_bytes(b"x")

    mock_conn = MagicMock()
    mock_conn.get_option.return_value = 30
    mock_conn.copy_file.side_effect = Exception("No response from server")

    action = object.__new__(ActionModule)
    action._play_context = MagicMock()
    action._play_context.connection = "ansible.netcommon.network_cli"
    action._task = MagicMock()
    action._task.args = {"src": str(src)}
    action._connection = MagicMock()
    action._connection.socket_path = "/fake/socket"
    action._loader = MagicMock()
    action._loader.get_basedir.return_value = str(tmp_path)

    with patch(
        "ansible_collections.ansible.netcommon.plugins.action.net_put.Connection",
        return_value=mock_conn,
    ):
        with patch.object(ActionBase, "run", return_value={}):
            with patch.object(ActionModule, "_handle_existing_file", return_value=True):
                with patch.object(ActionModule, "_get_network_os", return_value="cisco.iosxr"):
                    result = ActionModule.run(action, task_vars={})

    assert "iosxr scp server pre close" in result.get("msg", "")
    mock_conn.copy_file.assert_called_once()


def test_handle_existing_file_checksum_mismatch_returns_true(net_put_action):
    """Remote file differs from local -> return True (upload needed)."""
    action, tmp_path = net_put_action
    src = tmp_path / "local.txt"
    src.write_text("new-content\n", encoding="utf-8")
    conn = MagicMock()

    def _get_file(source=None, destination=None, **kwargs):
        with open(destination, "w", encoding="utf-8") as fp:
            fp.write("old-content\n")

    conn.get_file.side_effect = _get_file
    assert (
        ActionModule._handle_existing_file(action, conn, str(src), "/remote/cfg", "sftp", 30)
        is True
    )


def test_handle_existing_file_binary_files_same_checksum(net_put_action):
    """Binary files with non-UTF-8 bytes are handled gracefully."""
    action, tmp_path = net_put_action
    binary_data = b"\x88\x89\x8a\x8b"
    src = tmp_path / "local.bin"
    src.write_bytes(binary_data)

    conn = MagicMock()

    def _get_file(source=None, destination=None, **kwargs):
        with open(destination, "wb") as fp:
            fp.write(binary_data)

    conn.get_file.side_effect = _get_file
    result = ActionModule._handle_existing_file(
        action, conn, str(src), "/remote/binary.bin", "sftp", 30
    )
    assert result is False


def test_handle_existing_file_binary_files_different_checksum(net_put_action):
    """Binary files with different content trigger upload."""
    action, tmp_path = net_put_action
    src = tmp_path / "local.bin"
    src.write_bytes(b"\x88\x89\x8a\x8b")

    conn = MagicMock()

    def _get_file(source=None, destination=None, **kwargs):
        with open(destination, "wb") as fp:
            fp.write(b"\x77\x78\x79\x7a")

    conn.get_file.side_effect = _get_file
    result = ActionModule._handle_existing_file(
        action, conn, str(src), "/remote/binary.bin", "sftp", 30
    )
    assert result is True


def test_handle_existing_file_mixed_text_and_binary_returns_true(net_put_action):
    """Local side is valid UTF-8, remote side is not -> True (upload needed)."""
    action, tmp_path = net_put_action
    src = tmp_path / "local.bin"
    src.write_bytes(b"plain-ascii\n")

    conn = MagicMock()

    def _get_file(source=None, destination=None, **kwargs):
        with open(destination, "wb") as fp:
            fp.write(b"plain-ascii\n\x88")

    conn.get_file.side_effect = _get_file
    result = ActionModule._handle_existing_file(
        action, conn, str(src), "/remote/binary.bin", "sftp", 30
    )
    assert result is True


def test_handle_existing_file_crlf_difference_is_a_change(net_put_action):
    """Line endings are compared byte for byte, regardless of file encoding."""
    action, tmp_path = net_put_action
    src = tmp_path / "local.cfg"
    src.write_bytes(b"line1\nline2\n")

    conn = MagicMock()

    def _get_file(source=None, destination=None, **kwargs):
        with open(destination, "wb") as fp:
            fp.write(b"line1\r\nline2\r\n")

    conn.get_file.side_effect = _get_file
    result = ActionModule._handle_existing_file(action, conn, str(src), "/remote/cfg", "sftp", 30)
    assert result is True


def test_handle_existing_file_removes_tmp_file(net_put_action):
    """The uuid-named temp copy is cleaned up once the comparison is done."""
    action, tmp_path = net_put_action
    src = tmp_path / "local.bin"
    src.write_bytes(b"\x88\x89\x8a\x8b")
    before = set(os.listdir(str(tmp_path)))

    conn = MagicMock()

    def _get_file(source=None, destination=None, **kwargs):
        with open(destination, "wb") as fp:
            fp.write(b"\x88\x89\x8a\x8b")

    conn.get_file.side_effect = _get_file
    result = ActionModule._handle_existing_file(
        action, conn, str(src), "/remote/binary.bin", "sftp", 30
    )
    assert result is False
    assert set(os.listdir(str(tmp_path))) == before


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0,
    reason="root bypasses file permission checks",
)
def test_handle_existing_file_removes_tmp_file_on_read_error(net_put_action):
    """A read failure propagates but still cleans up the uuid-named temp copy."""
    action, tmp_path = net_put_action
    src = tmp_path / "unreadable.bin"
    src.write_bytes(b"\x88\x89")
    src.chmod(0o000)
    before = set(os.listdir(str(tmp_path)))

    conn = MagicMock()

    def _get_file(source=None, destination=None, **kwargs):
        with open(destination, "wb") as fp:
            fp.write(b"\x88\x89")

    conn.get_file.side_effect = _get_file
    try:
        with pytest.raises((IOError, OSError)):
            ActionModule._handle_existing_file(
                action, conn, str(src), "/remote/binary.bin", "sftp", 30
            )
        assert set(os.listdir(str(tmp_path))) == before
    finally:
        src.chmod(0o644)


def _net_put_action(tmp_path, src):
    """Build an ActionModule wired up for a run() call."""
    action = object.__new__(ActionModule)
    action._play_context = MagicMock()
    action._play_context.connection = "ansible.netcommon.network_cli"
    action._task = MagicMock()
    action._task.args = {"src": str(src)}
    action._connection = MagicMock()
    action._connection.socket_path = "/fake/socket"
    action._loader = MagicMock()
    action._loader.get_basedir.return_value = str(tmp_path)
    return action


def _run_net_put(action, mock_conn, existing_file):
    with patch(
        "ansible_collections.ansible.netcommon.plugins.action.net_put.Connection",
        return_value=mock_conn,
    ):
        with patch.object(ActionBase, "run", return_value={}):
            with patch.object(ActionModule, "_handle_existing_file", **existing_file):
                with patch.object(ActionModule, "_get_network_os", return_value="cisco.nxos"):
                    return ActionModule.run(action, task_vars={})


def test_net_put_run_changed_when_idempotency_check_raises(tmp_path):
    """A failed check cannot prove the files match, so the copy that follows is a change."""
    src = tmp_path / "payload.bin"
    src.write_bytes(b"\x88\x89")

    mock_conn = MagicMock()
    mock_conn.get_option.return_value = 30

    result = _run_net_put(
        _net_put_action(tmp_path, src),
        mock_conn,
        {"side_effect": AnsibleError("scp get blew up")},
    )

    mock_conn.copy_file.assert_called_once()
    assert result["changed"] is True
    assert not result.get("failed")
    assert "idempotency check failed" in result["msg"]


def test_net_put_run_not_changed_when_copy_fails(tmp_path):
    """The copy failed, so nothing on the device changed."""
    src = tmp_path / "payload.bin"
    src.write_bytes(b"\x88\x89")

    mock_conn = MagicMock()
    mock_conn.get_option.return_value = 30
    mock_conn.copy_file.side_effect = Exception("SCP: invalid status code 83 received")

    result = _run_net_put(_net_put_action(tmp_path, src), mock_conn, {"return_value": True})

    assert result["failed"] is True
    assert result["changed"] is False
    assert "invalid status code 83" in result["msg"]


def test_net_put_run_copy_failure_keeps_idempotency_warning(tmp_path):
    """Both steps failed; the first error is the better clue and must survive."""
    src = tmp_path / "payload.bin"
    src.write_bytes(b"\x88\x89")

    mock_conn = MagicMock()
    mock_conn.get_option.return_value = 30
    mock_conn.copy_file.side_effect = Exception("SCP: invalid status code 83 received")

    result = _run_net_put(
        _net_put_action(tmp_path, src),
        mock_conn,
        {"side_effect": AnsibleError("Syntax error while parsing 'scp -t x'")},
    )

    assert result["failed"] is True
    assert result["changed"] is False
    assert "invalid status code 83" in result["msg"]
    assert "Syntax error while parsing" in result["msg"]
