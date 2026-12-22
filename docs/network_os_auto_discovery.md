# Network OS auto-discovery

Enable discovery on `ansible.netcommon.network_cli` when the platform is unknown:

```yaml
- hosts: network
  gather_facts: false
  vars:
    ansible_connection: ansible.netcommon.network_cli
    ansible_network_os_auto_discover: true
  tasks:
    - ansible.netcommon.cli_command:
        command: show version
```

Leave `ansible_network_os` unset. Install the vendor collection on the controller.
Built-in fingerprints cover `cisco.ios.ios` (IOS and IOS-XE), `arista.eos.eos`
and `vyos.vyos.vyos`. Explicit `ansible_network_os` takes precedence.
The existing SSH transport requirements still apply; discovery adds no library dependencies.

You can also enable discovery using `ANSIBLE_NETWORK_OS_AUTO_DISCOVER=true` or
`network_os_auto_discover = true` in the `persistent_connection` section of ansible.cfg.
It defaults to false. With discovery disabled, an unset platform fails before SSH connects.

Discovery reads the initial prompt with a bootstrap terminal and sends `show version`
once for all built-in fingerprints. It then loads the selected terminal and cliconf
plugins in the same session, applies their options, escalates privilege if requested,
and initializes the terminal. Unknown or conflicting matches fail and close the session.
A missing vendor terminal plugin also fails; it does not silently keep the bootstrap terminal.

Discovery sets the connection's platform and play context. It does not publish a host
fact named `ansible_network_os`; controller inventory variables remain unset.
Do not rely on that variable in subsequent Jinja expressions without setting it yourself.
Use explicit inventory platforms when running roles that require that variable.

## Custom fingerprints

```yaml
ansible_network_os_discovery_rules:
  - network_os: example.platform.cli
    cmd: show identity
    search_patterns:
      - '^ExampleOS version:'
  - network_os: vyos.vyos.vyos
    search_patterns: []
```

Each rule replaces the built-in rule for its FQCN. An empty pattern list disables
that OS. Patterns are case-insensitive Python regular expressions; any pattern
matches the rule. Each distinct command runs once; multiple matching platforms
are rejected. All rules are validated before SSH connection. Commands are trusted
controller configuration and run before privilege escalation; configure read-only
commands that the login user may execute.

Terminal prompt patterns alone cannot distinguish IOS and EOS. Discovery therefore
does not load and initialize every installed terminal plugin. Add fingerprints
for additional installed platforms with the option above.

The bootstrap prompt supports common `>`, `#`, `$` and `%` prompts. A probe must
complete and return to a prompt within `ansible_command_timeout`. Paging, unusual
login menus, restricted commands and custom prompts may require explicit platform
configuration or existing terminal prompt overrides. Timeout output is never used
to guess an OS. This initial implementation does not discover NETCONF or HTTPAPI platforms.

## Validation

Unit tests cover fingerprints, custom rules, ambiguity, failures and plugin replacement.
A loopback SSH simulator exercises real `ansible-playbook` calls and the vendor plugins:

```sh
python tests/integration/targets/network_os_discovery/files/verify_discovery.py
```

Run from the collection root with `ansible-playbook` on PATH and the collection root
in `ANSIBLE_COLLECTIONS_PATH`. The test environment needs paramiko, cisco.ios,
arista.eos and vyos.vyos. It generates an ephemeral SSH host key and binds to
127.0.0.1; no network appliances are needed. It checks repeated tasks reuse one SSH
session, explicit platform compatibility, unknown/ambiguous output and disabled discovery.
Simulated version text is not a substitute for hardware validation.
