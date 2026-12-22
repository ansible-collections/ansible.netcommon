# Copyright: Ansible Project
# SPDX-License-Identifier: GPL-3.0-or-later
"""Dependency-free CLI fingerprints; each probe must return to a prompt."""

import re

from ansible.errors import AnsibleConnectionFailure
from ansible.module_utils.common.text.converters import to_text


DEFAULT_DISCOVERY_RULES = [
    {
        "network_os": "cisco.ios.ios",
        "cmd": "show version",
        "search_patterns": [
            r"Cisco IOS(?: XE)? Software",
            r"Cisco Internetwork Operating System Software",
        ],
    },
    {
        "network_os": "arista.eos.eos",
        "cmd": "show version",
        "search_patterns": [
            r"(?m)^Arista\s+",
        ],
    },
    {
        "network_os": "vyos.vyos.vyos",
        "cmd": "show version",
        "search_patterns": [
            r"(?m)^\s*Version:\s+VyOS\b",
        ],
    },
]


def build_discovery_rules(user_rules=None):
    """Validate before any I/O. A custom rule replaces the matching default."""
    rules = {rule["network_os"]: rule for rule in DEFAULT_DISCOVERY_RULES}
    for rule in user_rules or []:
        if not isinstance(rule, dict) or not isinstance(rule.get("network_os"), str):
            raise AnsibleConnectionFailure("Discovery rules require a network_os FQCN")
        rules[rule["network_os"]] = rule
    compiled = []
    for name, rule in rules.items():
        patterns = rule.get("search_patterns")
        if not isinstance(patterns, list) or not all(isinstance(p, str) and p for p in patterns):
            raise AnsibleConnectionFailure(
                "Discovery search_patterns must be a list of nonempty strings"
            )
        if not re.fullmatch(r"\w+\.\w+\.\w+", name):
            raise AnsibleConnectionFailure("Discovery network_os must be a plugin FQCN")
        if not patterns:
            continue
        command = rule.get("cmd")
        if not isinstance(command, str) or not command.strip() or any(c in command for c in "\r\n"):
            raise AnsibleConnectionFailure("Discovery cmd must be a single nonempty CLI command")
        try:
            compiled.append((name, command, [re.compile(p, re.I) for p in patterns]))
        except re.error as exc:
            raise AnsibleConnectionFailure("Invalid discovery pattern for %s: %s" % (name, exc))
    return compiled


def discover_network_os(send_command, rules):
    """Send each distinct command once and reject conflicting fingerprints."""
    matches = set()
    for command in dict.fromkeys(rule[1] for rule in rules):
        output = to_text(send_command(command))
        for name, probe, patterns in rules:
            if probe == command and any(pattern.search(output) for pattern in patterns):
                matches.add(name)
    if len(matches) > 1:
        raise AnsibleConnectionFailure(
            "Ambiguous network OS discovery: %s" % ", ".join(sorted(matches))
        )
    if not matches:
        raise AnsibleConnectionFailure(
            "Network OS auto-discovery failed; set ansible_network_os explicitly"
        )
    return matches.pop()
