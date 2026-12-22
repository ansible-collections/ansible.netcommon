# Copyright: Ansible Project
# SPDX-License-Identifier: GPL-3.0-or-later
from unittest.mock import Mock

import pytest

from ansible.errors import AnsibleConnectionFailure

from ansible_collections.ansible.netcommon.plugins.plugin_utils.os_discovery import (
    build_discovery_rules,
    discover_network_os,
)


@pytest.mark.parametrize(
    "output,expected",
    [
        ("Cisco IOS Software, Version 15.2", "cisco.ios.ios"),
        ("Cisco IOS XE Software, Version 17.9", "cisco.ios.ios"),
        ("Arista vEOS\nSoftware image version: 4.32.0F", "arista.eos.eos"),
        ("Version: VyOS 1.4.0", "vyos.vyos.vyos"),
    ],
)
def test_fingerprints_share_one_probe(output, expected):
    send = Mock(return_value=output.encode())
    assert discover_network_os(send, build_discovery_rules()) == expected
    send.assert_called_once_with("show version")


@pytest.mark.parametrize(
    "output,error",
    [
        ("Cisco Nexus Operating System (NX-OS)", "failed"),
        ("unknown", "failed"),
        ("Cisco IOS Software\nArista vEOS", "Ambiguous"),
    ],
)
def test_fail_closed(output, error):
    with pytest.raises(AnsibleConnectionFailure, match=error):
        discover_network_os(Mock(return_value=output), build_discovery_rules())


def test_custom_rule_and_disable():
    rules = build_discovery_rules(
        [
            {"network_os": "cisco.ios.ios", "search_patterns": []},
            {
                "network_os": "example.dummy.dummy",
                "cmd": "show identity",
                "search_patterns": ["DummyOS"],
            },
        ]
    )
    send = Mock(side_effect=["Cisco IOS Software", "DummyOS"])
    assert discover_network_os(send, rules) == "example.dummy.dummy"
    assert send.call_count == 2


@pytest.mark.parametrize(
    "rule",
    [
        {},
        {"network_os": "ios", "search_patterns": []},
        {
            "network_os": "test.os.os",
            "cmd": "show\nconfigure",
            "search_patterns": ["test"],
        },
        {"network_os": "test.os.os", "cmd": "show version", "search_patterns": ["["]},
        {"network_os": "test.os.os", "cmd": "show version", "search_patterns": "test"},
    ],
)
def test_invalid_rules(rule):
    with pytest.raises(AnsibleConnectionFailure):
        build_discovery_rules([rule])


def test_transport_failure_propagates():
    send = Mock(side_effect=AnsibleConnectionFailure("timeout"))
    with pytest.raises(AnsibleConnectionFailure, match="timeout"):
        discover_network_os(send, build_discovery_rules())
    assert send.call_count == 1
