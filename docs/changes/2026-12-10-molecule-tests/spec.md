# Spec: molecule tests for every role, against a fake provider API

Intent: `intent.md` in this folder.

## Approach

Each role runs on the controller (`localhost`), as `examples/playbook.yml` runs it. Instead of the
real provider, it talks to a fake HTTP API in a Docker container published on the runner's
loopback.

- **Fake API:** one Python program that uses only the standard library
  (`extensions/molecule/utils/fakeapi/`). It serves the three providers under separate path
  prefixes: `/timeweb`, `/vdsina`, `/inferno`.
  - It keeps state in memory for the life of the container.
  - Each scenario seeds it at create time: what already exists and which address the next
    created server gets.
  - It logs every provider request, with method, path, query, body, the auth headers it
    received, and the status it returned.
- **Test values:** each scenario points the role's account variables (`*_account.url` and
  credentials) at the fake API on the loopback address, with made-up credentials.
- **Server identity:** the roles identify a server by `ansible_host`, so the test inventory
  sets each host's `ansible_host` to the address the seed assigns to the next created server.
  After a create, the second run finds that server and changes nothing.
- **Selection and CI:** the collection selection script and `ci.yml` jobs from
  flyoverhead/macos, with `runners=(ubuntu-24.04)`.

Rejected:

- **WireMock / Prism / mockserver:** a JVM or Node runtime to install, and stateful
  create → find → delete needs scripting in their own formats anyway.
- **Patching the roles to skip API calls:** that tests nothing the roles actually do.
- **One scenario per role:** deleting a server and reinstalling would go untested.

## Interfaces

No role variable, default or task changes. New files:

| Path | What |
|---|---|
| `extensions/molecule/config.yml` | Shared molecule config: inventory, `HOME` redirect, playbooks, default test sequence. |
| `extensions/molecule/requirements.{txt,yml}` | Pinned molecule, ansible-core and community.docker. |
| `extensions/molecule/inventory/hosts.yml` | One host per scenario, named after it, in groups `hosting_timeweb`, `hosting_vdsina`, `hosting_inferno`; holds `ansible_host` and the role variables. |
| `extensions/molecule/utils/fakeapi/{Dockerfile,fakeapi.py}` | The fake provider API. |
| `extensions/molecule/utils/playbooks/{create,destroy}.yml` | Generate the test SSH key; build, start and seed the fake API; remove the container. |
| `extensions/molecule/<scenario>/{molecule.yml,converge.yml,verify.yml,seed.json}` | Six scenarios: `timeweb`, `timeweb-absent`, `vdsina`, `vdsina-absent`, `inferno`, `inferno-reinstall`. |
| `.github/scripts/molecule-scenarios.sh` | Scenario selection: the macos collection version, with Linux runners. |

The fake API's endpoints:

| Prefix | Auth required | Endpoints |
|---|---|---|
| `/timeweb/api/v1` | `Authorization: Bearer <token>` | `GET /presets/servers`, `GET /servers`, `GET /servers/{id}`, `POST /servers`, `DELETE /servers/{id}`, `GET /ssh-keys`, `POST /ssh-keys`, `GET /os/servers` |
| `/vdsina/v1` | `Authorization: <token>` | `GET /datacenter`, `GET /server`, `GET /server/{id}`, `POST /server`, `DELETE /server/{id}`, `GET /server-group`, `GET /server-plan/{group}`, `GET /ssh-key`, `POST /ssh-key`, `GET /template`, `DELETE /backup.schedule/{id}` |
| `/inferno/api_client.php?action=` | `cid` and `key` query parameters; `sshkey.add`: `X-Key` header plus `cid` in the body; `list`: none, as in the role | `list`, `orders`, `getinfo`, `sshkey.list`, `sshkey.add`, `reinstall` |
| `/_fake` | none | `POST /seed`, `GET /state` (state plus request log), `GET /health`; test harness only |

Status codes match what the roles expect: `201` for timeweb creates, `202` for vdsina server
create, `200`/`204` for deletes. A request without valid credentials gets `401`.

## Behaviour

**Sequence:**
- Default for every scenario except `inferno-reinstall`: `destroy → create → converge →
  idempotence → verify → destroy`. Idempotence fails on any `changed`.
- `inferno-reinstall`: `destroy → create → converge → verify → destroy`. A reinstall acts on
  every run by design, so a second converge would always report `changed`. This is a deliberate
  exception to the rule that a re-run must not change anything, recorded here.

**create:**
- Generates an ed25519 key pair under the redirected `$HOME/.ssh/`. All three roles read
  `$HOME/.ssh/<ssh_key>.pub` through an `env` lookup on the controller.
- Builds and starts the fake API container, published on loopback only.
- Waits for it to answer, then posts the scenario's `seed.json` to `/_fake/seed`.

**HOME redirect:**
- `config.yml` sets `HOME` to a directory under the scenario's ephemeral directory, so a
  local run never reads or writes the user's `~/.ssh`.
- Because ansible's defaults derive from `HOME`, the collection and role paths are pinned to
  where the collection under test and its test requirements are installed.

**converge:** one play on the scenario's host, `gather_facts: false`. It runs the role with
`include_role` and `apply: {delegate_to: localhost}`, as in `examples/`.
- No `ignore_unreachable`: there is no remote connection, and any failure fails the
  scenario.
- The fake API reports a new timeweb or vdsina server as up (`on`, `active`) on the first poll,
  so the roles' poll delays don't slow the run. After an inferno reinstall it reports the server
  offline for one poll, so `inferno-reinstall` proves the handler waits (one 10 s retry).

**verify:** reads `/_fake/state` and asserts on it:

| Scenario | Seed | Assertions |
|---|---|---|
| `timeweb` | Two presets for the location (different prices), a preset for another location, two OS entries, no keys, one unrelated server | The key was uploaded with the generated public key's content. One server was created with the cheapest matching preset, the right OS ID and the new key ID. Every request carried the Bearer token. |
| `timeweb-absent` | A server at the host's address, and another server | `DELETE` for the matching server ID only. The other server still exists. Nothing was created. |
| `vdsina` | Two datacenters, two server groups, a plan whose CPU matches and one that doesn't, all with distinct IDs, templates | Key uploaded. Server created with the right datacenter, plan, template and key IDs. Plans read for the group's ID. Backup schedule removed. |
| `vdsina-absent` | A server at the host's address, and another server | Server `DELETE` for the matching ID only. The other server is intact. The role removes the backup schedule only after a create. |
| `inferno` | Template list (a non-matching entry first), two orders (one at the host's address), another key under a different name | `sshkey.add` with the `X-Key` header and the generated key's content. No `reinstall` call. |
| `inferno-reinstall` | Same orders; the key already present; `reinstall: true` | `reinstall` with the matching order ID, the first matching template ID and the key ID. At least one `getinfo` after it (the handler polled). No `sshkey.add`. |

**Failure modes the tests catch:**
- a missing or wrong auth header (401);
- a changed response path, such as a renamed key (the role's filter fails or picks nothing);
- a wrong selection (asserted IDs);
- a lost idempotence (the second run creates or uploads again).

**Check mode:** not exercised. The roles force `check_mode: false` on detect calls and skip
mutating calls in check mode, but a check-mode create can't populate `ansible_host`, so there
is nothing meaningful to verify.

## Rollback

Revert the merge commit. The change adds test files, CI jobs and documentation only; no role
behaviour or release artifact content changes (`extensions/molecule` and `.github` are added to
`build_ignore`).

## Testing

- **Locally:** `molecule test -s <scenario>` from the repository root on a machine with Docker,
  for all six scenarios. No provider account is needed.
- **Also locally:** `yamllint .`, `ansible-lint`, and `ansible-galaxy collection build`. The
  built tarball contains no `extensions/molecule` files.
- **Selection script:** a dry run against hand-made diffs: a role change selects that role's
  scenarios, including `-absent` and `-reinstall`. A `utils/` change selects all.
- **CI:** all six scenarios pass on the pull request; the README's Testing section is updated
  after that.

## Out of scope

- Contract tests against the real provider APIs or their published schemas.
- inferno server deletion: the role has no delete path.
- Check-mode scenarios.
- Changing role behaviour. A bug a test exposes is fixed in this change only if it's small;
  otherwise it's recorded in `plan.md` and split out.
