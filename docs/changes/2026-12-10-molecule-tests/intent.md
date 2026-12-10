# Intent: molecule tests for every role, against a fake provider API

## Problem

The collection has lint in CI (yamllint, ansible-lint, a collection build), but no role ever
runs in CI. The README says there's nothing to test locally: these roles create and destroy
real, billed servers at Timeweb Cloud, VDSina and inferno.name, so changes are checked by
lint and review only.

So a regression in how a role reads the API's answers is found against a live account:
choosing a preset, OS, template or datacenter; matching an existing server by its address;
reusing or uploading the SSH key; or deleting the right server. That costs money, or deletes
the wrong machine. The other collections now run molecule in GitHub Actions; this one should
too.

## Outcome

- Every role runs under molecule in GitHub Actions on a free Linux runner. It talks to a fake
  provider API, never to a real provider.
  - The fake API answers the endpoints each role calls, in the response shapes the roles
    read. It keeps state, so a created server is found on the next run.
  - It rejects requests without the configured credentials, so the tests also prove that each
    role sends its token or key.
- **Scenarios:**
  - **timeweb** and **vdsina:**
    - create a server: upload the SSH key, pick the right preset or plan, OS or template,
      and location or datacenter, create the server, and wait until it's up. On a second run,
      find it by address and change nothing.
    - delete a server: delete the one that matches the address, and leave other servers
      alone.
  - **inferno:**
    - add the SSH key when it's missing, and change nothing on a second run;
    - reinstall: send the reinstall request with the right order, template and key, then wait
      until the server is back online. A reinstall acts on every run by design, so this
      scenario has no idempotence pass.
- Verify checks what the fake API received and holds, not only that the tasks ran. For
  example: the created server's preset, OS and key IDs, the uploaded key's content, the
  deleted server's ID, and that VDSina's backup schedule was removed.
- GitHub Actions runs only the changed scenarios on a pull request, and all of them on push
  to `main`, weekly and on manual dispatch. It uses the hardened selection script from the
  other collections.
- After CI passes, the README's Testing section describes the tests and their limits; it
  currently says there are none.

## Affected

- Repository `flyoverhead/hosting`:
  - new `extensions/molecule/`;
  - `ci.yml` and the selection script;
  - README, CHANGELOG and `galaxy.yml` build_ignore.
- No local harness to remove: `examples/` is documentation and stays.
- Role behaviour and variables don't change. A bug a test exposes is fixed here only if it's
  small; otherwise it's recorded and split out.

## Constraints

- Free plans and open-source tools only.
- No real provider is ever called, and no real credential is used. The tests use made-up
  tokens that only the fake API accepts.
- The fake API encodes our reading of each provider's API: the responses the roles parse,
  checked against the public API docs where they exist (inferno has none). It can't catch a
  provider changing its API; the README says so.

## Open questions

- None blocking. Polling delays (up to 90 s between tries) don't slow the tests down: the fake
  API reports a server as up on the first poll.

## Links

- flyoverhead/keenetic `docs/changes/2026-12-10-molecule-tests/`
- flyoverhead/macos `docs/changes/2026-12-10-molecule-tests/`
