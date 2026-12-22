# Copyright: Ansible Project
# SPDX-License-Identifier: GPL-3.0-or-later
"""Bootstrap terminal used only until network OS discovery completes."""

import re

from ansible_collections.ansible.netcommon.plugins.plugin_utils.terminal_base import (
    TerminalBase,
)


class TerminalModule(TerminalBase):
    terminal_stdout_re = [
        re.compile(rb"[\r\n]?[\w+@\-.:/\[\]~ ]+(?:\([^\r\n)]+\)){0,3}[>#\$%] ?$"),
    ]
    terminal_stderr_re = []
    ansi_re = TerminalBase.ansi_re + [re.compile(rb"\x1b\[[0-9;]*m")]
