# `flyoverhead.hosting`

[![Version](https://img.shields.io/badge/version-1.0.5-blue)](galaxy.yml)
[![ansible-core](https://img.shields.io/badge/ansible--core-%E2%89%A52.16-black?logo=ansible&logoColor=white)](https://docs.ansible.com/ansible-core/devel/index.html)
[![License](https://img.shields.io/badge/license-GPL--3.0--only-green)](https://www.gnu.org/licenses/gpl-3.0)
[![Providers](https://img.shields.io/badge/providers-3-orange)](#-providers)

Ansible roles that drive VPS hosting provider APIs: create, find and destroy
servers at Timeweb Cloud, VDSina and inferno.name.

These roles talk to a provider's control-plane API. They do not configure the
resulting machine — that is `flyoverhead.server` and `flyoverhead.docker`'s
job, once the server exists and is reachable over SSH.

## 🚀 Quick Start

### Requirements

- `ansible-core >=2.16`

### Installation

Installing the collection dependencies:

```bash
ansible-galaxy collection install -r requirements.yml
pip install -r requirements.txt
```

Installing the collection itself:

```bash
ansible-galaxy collection install git+https://github.com/flyoverhead/hosting.git
```

### Roles usage

Full documentation and usage examples of role `<role>` can be found in
`roles/<role>/README.md`.

These roles run against `localhost` and are invoked with `include_role` rather
than `roles:` — see [Shared role shape](#-shared-role-shape) for the snippet and
the reasoning behind it.

## 🌐 Providers

| Name | Provider | API docs |
| :--- | :--- | :--- |
| [`timeweb`](roles/timeweb/README.md) | Timeweb Cloud | <https://timeweb.cloud/api-docs> |
| [`vdsina`](roles/vdsina/README.md) | VDSina | <https://userapi.vdsina.com> |
| [`inferno`](roles/inferno/README.md) | inferno.name | n/a |

## 🏗 Shared role shape

All three roles take the same two variables: `<provider>_account` (the API
endpoint plus credentials) and `<provider>_server` (the desired server —
size, image, SSH key, and whether it should be `present` or `absent`).

`inferno` does not fit that second half: `inferno_server` has no size and no
`state` — it has `reinstall` instead — and the role has no delete path at
all, only detect/create/reinstall.

Because the role talks to the provider's API rather than to the host it
provisions, it is run against `localhost`, not against the target itself.
Invoke it with `include_role`, not `roles:`, so `apply` can pin the
delegation and privilege escalation per-invocation:

```yaml
- name: timeweb vps
  ansible.builtin.include_role:
    name: flyoverhead.hosting.timeweb
    apply:
      become: false
      delegate_to: localhost
```

`delegate_to: localhost` sends the API calls from the controller instead of
the (possibly not-yet-existing, or about-to-be-destroyed) target host.
`become: false` matters because the controller user usually cannot `sudo` to
call out to an HTTPS API, and does not need to.

## 🧪 Testing

Every role has molecule scenarios under `extensions/molecule/`, run in CI on the
GitHub-hosted `ubuntu-24.04` runner. No real provider is ever called: the roles talk
to a fake provider API (`extensions/molecule/utils/fakeapi/`, Python standard
library only) in a local container. It serves the Timeweb Cloud, VDSina and
inferno.name endpoints the roles call, keeps state, and rejects requests without
the scenario's made-up credentials.

| Scenario | Checks |
|---|---|
| `timeweb`, `vdsina` | The SSH key is uploaded; a server is created with the matching preset or plan, OS or template, and location or datacenter; a second run finds it by `ansible_host` and changes nothing |
| `timeweb-absent`, `vdsina-absent` | Only the server at `ansible_host` is deleted; another server is left alone |
| `inferno` | The SSH key is added with the `X-Key` header; a second run changes nothing |
| `inferno-reinstall` | The matching order is reinstalled with the right template and key, and the handler waits until it is back online. No idempotence step: a reinstall acts on every run by design |

Each scenario seeds the fake API with what already exists, including options the
role must not pick. Verify then reads the fake's state and request log back: the IDs
the role chose, the uploaded key, the deleted server, the auth headers.

CI runs the scenarios whose role or files changed in a pull request; push to
`main`, a weekly schedule and manual dispatch run them all.

Run them locally with Docker and the pinned tools:

```sh
pip install -r extensions/molecule/requirements.txt
ansible-galaxy collection install -r extensions/molecule/requirements.yml
molecule test --all            # or: molecule test -s vdsina
```

molecule points `HOME` at the scenario's temporary directory, so a local run
generates its own SSH key there and never touches `~/.ssh`.

**Limits:** the fake encodes the response shapes the roles read, written from the
role code and not checked against the live APIs. inferno has no public API docs,
so its string order and key IDs are inferred from how the role uses them. The
tests can't catch a provider changing its API.

## 🔐 Credentials

Every `<provider>_account.api_key` (and `inferno_account.key`) is a live
secret. It belongs in a vault-encrypted variable, never committed in
cleartext group_vars or host_vars.

## 📄 License

GPL-3.0-only.
