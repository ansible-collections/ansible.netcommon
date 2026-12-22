#!/usr/bin/env python3
# Copyright: Ansible Project
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with a Python environment containing ansible-core and paramiko.

Uses installed cisco.ios, arista.eos and vyos.vyos collections and loopback only.
No external devices or credentials are used. Run from the collection root.
"""

import json
import os
import socket
import subprocess
import tempfile
import threading

from pathlib import Path

import paramiko


class Device(paramiko.ServerInterface):
    def __init__(self):
        self.ready = threading.Event()

    def check_auth_password(self, username, password):
        return (
            paramiko.AUTH_SUCCESSFUL
            if (username, password) == ("test", "test")
            else paramiko.AUTH_FAILED
        )

    def get_allowed_auths(self, username):
        return "password"

    def check_channel_request(self, kind, chanid):
        return (
            paramiko.OPEN_SUCCEEDED
            if kind == "session"
            else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED
        )

    def check_channel_pty_request(self, *args):
        return True

    def check_channel_shell_request(self, channel):
        self.ready.set()
        return True


def verify(platform, version, expected=None, explicit=False, enabled=True):
    prompt = "vyos@device:~$ " if platform == "vyos.vyos.vyos" else "device# "
    commands = []
    sessions = []
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    listener.settimeout(1)
    port = listener.getsockname()[1]
    stopped = threading.Event()
    key = paramiko.RSAKey.generate(2048)

    def serve():
        while not stopped.is_set():
            try:
                client, _ = listener.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            sessions.append(client)
            transport = paramiko.Transport(client)
            try:
                transport.add_server_key(key)
                server = Device()
                transport.start_server(server=server)
                channel = transport.accept(10)
                if channel is None or not server.ready.wait(10):
                    continue
                channel.sendall(prompt.encode())
                pending = b""
                while not stopped.is_set():
                    data = channel.recv(4096)
                    if not data:
                        break
                    pending += data
                    while b"\r" in pending:
                        raw, pending = pending.split(b"\r", 1)
                        command = raw.decode().strip()
                        commands.append(command)
                        response = version if command == "show version" else ""
                        if command == "show version | json":
                            response = json.dumps({"version": "4.32.0F", "modelName": "vEOS"})
                        elif command == "show hostname | json":
                            response = json.dumps({"hostname": "device"})
                        elif command == "show privilege":
                            response = "Current privilege level is 15"
                        channel.sendall((command + "\r\n" + response + "\r\n" + prompt).encode())
            except (EOFError, OSError, paramiko.SSHException):
                pass
            finally:
                transport.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory(prefix="network-os-discovery-") as directory:
            root = Path(directory)
            variables = {
                "ansible_host": "127.0.0.1",
                "ansible_port": port,
                "ansible_connection": "ansible.netcommon.network_cli",
                "ansible_network_os_auto_discover": enabled,
                "ansible_user": "test",
                "ansible_password": "test",
                "ansible_network_cli_ssh_type": "paramiko",
                "ansible_host_key_checking": False,
                "ansible_command_timeout": 5,
            }
            if explicit:
                variables["ansible_network_os"] = platform
            (root / "inventory.json").write_text(
                json.dumps({"all": {"hosts": {"device": variables}}})
            )
            # Two commands exercise persistence after the platform plugin swap.
            play = [
                {
                    "hosts": "all",
                    "gather_facts": False,
                    "tasks": [
                        {
                            "ansible.netcommon.cli_command": {"command": "show version"},
                            "register": "version",
                        },
                        {
                            "ansible.builtin.assert": {
                                "that": ["'" + version.splitlines()[0] + "' in version.stdout"]
                            }
                        },
                        {"ansible.netcommon.cli_command": {"command": "show version"}},
                        {"ansible.builtin.meta": "reset_connection"},
                    ],
                }
            ]
            (root / "play.json").write_text(json.dumps(play))
            env = dict(
                os.environ,
                ANSIBLE_HOST_KEY_CHECKING="False",
                ANSIBLE_PERSISTENT_CONTROL_PATH_DIR=str(root / "pc"),
            )
            result = subprocess.run(
                [
                    "ansible-playbook",
                    "-i",
                    str(root / "inventory.json"),
                    str(root / "play.json"),
                    "-vvv",
                ],
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            output = result.stdout + result.stderr
            if expected:
                assert result.returncode != 0 and expected in output, output
            else:
                assert result.returncode == 0, output
                if not explicit:
                    assert "Auto-discovered network_os: " + platform in output, output
                assert len(sessions) == 1, (sessions, commands)
                assert commands.count("show version") >= 2, commands
            print(
                "PASS",
                platform,
                "explicit=" + str(explicit),
                "enabled=" + str(enabled),
                "sessions=" + str(len(sessions)),
                "commands=" + repr(commands),
            )
    except subprocess.TimeoutExpired as exc:
        raise AssertionError("Timed out: %r\n%r\n%r" % (commands, exc.stdout, exc.stderr)) from exc
    finally:
        stopped.set()
        for client in sessions:
            client.close()
        listener.close()
        thread.join(timeout=3)


if __name__ == "__main__":
    verify("cisco.ios.ios", "Cisco IOS Software, Version 15.2")
    verify("arista.eos.eos", "Arista vEOS\nSoftware image version: 4.32.0F")
    verify("vyos.vyos.vyos", "Version: VyOS 1.4.0")
    verify(
        "cisco.ios.ios",
        "Cisco IOS Software, Version 15.2",
        explicit=True,
        enabled=False,
    )
    verify("unknown", "Unknown network OS", expected="auto-discovery failed")
    verify("ambiguous", "Cisco IOS Software\nArista vEOS", expected="Ambiguous")
    verify(
        "disabled",
        "Unknown network OS",
        expected="enable network_os_auto_discover",
        enabled=False,
    )
