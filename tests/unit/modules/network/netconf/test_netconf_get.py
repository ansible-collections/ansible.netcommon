# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function


__metaclass__ = type

from unittest.mock import patch

from lxml.etree import fromstring

from ansible_collections.ansible.netcommon.plugins.modules import netconf_get
from ansible_collections.ansible.netcommon.tests.unit.modules.utils import (
    AnsibleExitJson,
    ModuleTestCase,
    set_module_args,
)


MODULE = "ansible_collections.ansible.netcommon.plugins.modules.netconf_get."
NC = "{urn:ietf:params:xml:ns:netconf:base:1.0}"
SR = '<sr xmlns="http://example.com/sr"/>'
ROUTER = '<router xmlns="http://example.com/router"/>'
CHILD_TAGS = ["{http://example.com/sr}sr", "{http://example.com/router}router"]


class TestNetconfGetFilter(ModuleTestCase):
    def _filter_spec(self, value, source="running"):
        """Run the module and return the filter handed to get-config or get."""
        reply = fromstring("<data/>")
        set_module_args({"filter": value, "source": source} if source else {"filter": value})
        with patch(MODULE + "get_capabilities", return_value={"device_operations": {}}), patch(
            MODULE + "get_config", return_value=reply
        ) as mock_get_config, patch(MODULE + "get", return_value=reply) as mock_get:
            with self.assertRaises(AnsibleExitJson):
                netconf_get.main()
        if source:
            return mock_get_config.call_args[0][2]
        return mock_get.call_args[0][1]

    def _assert_not_wrapped(self, spec):
        # a string is sent by ncclient as the <filter> element itself
        self.assertIsInstance(spec, str)
        root = fromstring(spec)
        self.assertEqual(root.tag, NC + "filter")
        self.assertEqual([child.tag for child in root], CHILD_TAGS)

    def test_filter_root_is_not_wrapped_again(self):
        """A <filter> root must not end up inside a second <filter> (GH#790)."""
        for value in (
            "<filter>%s%s</filter>",
            '<filter type="subtree">%s%s</filter>',
            '<nc:filter xmlns:nc="' + NC.strip("{}") + '">%s%s</nc:filter>',
        ):
            value = value % (SR, ROUTER)
            for source in ("running", None):
                with self.subTest(value=value, source=source):
                    spec = self._filter_spec(value, source=source)
                    self._assert_not_wrapped(spec)
                    self.assertEqual(fromstring(spec).attrib, fromstring(value).attrib)

    def test_filter_root_from_dict_is_not_wrapped_again(self):
        spec = self._filter_spec(
            {
                "filter": {
                    "sr": {"@xmlns": "http://example.com/sr"},
                    "router": {"@xmlns": "http://example.com/router"},
                }
            }
        )
        self._assert_not_wrapped(spec)

    def test_other_filters_are_unchanged(self):
        for value in (
            SR,
            # a data node which happens to be called filter
            '<filter xmlns="http://example.com/acl"/>',
            # not well-formed, left for ncclient to reject
            "<filter>" + SR,
            "<filter><sr></filter>",
        ):
            with self.subTest(value=value):
                self.assertEqual(self._filter_spec(value), ("subtree", value))

    def test_no_filter(self):
        self.assertIsNone(self._filter_spec(None))
