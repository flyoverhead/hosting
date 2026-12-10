# Plan: molecule tests for every role, against a fake provider API

Tier: feature. Spec: `spec.md` in this folder.

## Tasks

1. HOME-redirect spike:
   - **Files:**
     - `extensions/molecule/config.yml`;
     - `extensions/molecule/requirements.{txt,yml}`;
     - `extensions/molecule/inventory/hosts.yml`;
     - a throwaway `extensions/molecule/timeweb/` with a converge that only prints
       `lookup('env', 'HOME')` and resolves `flyoverhead.hosting.timeweb`.
   - **Test:** `molecule converge -s timeweb` in a venv with the pinned requirements, run
     from the repository root.
   - **Done when:**
     - `HOME` points under the scenario's ephemeral directory;
     - the role resolves to the working tree's copy and community.docker loads;
     - nothing in the real `~/.ssh` changes (compare `ls -la ~/.ssh` before and after).
   - **If the paths can't be pinned:** switch to the keenetic controller container and record
     the switch in Deviations.
2. Fake API:
   - **Files:** `extensions/molecule/utils/fakeapi/{fakeapi.py,Dockerfile}`.
   - **Test:** start the image and run `curl` against every endpoint in the spec's table:
     with and without credentials, a seed, a create → list → get → delete round trip per
     provider, and `/_fake/state`.
   - **Done when:**
     - every endpoint returns the spec's status codes and response shapes;
     - a request without credentials gets 401;
     - the request log records method, path, query, body and the matched auth.
3. create and destroy:
   - **Files:** `extensions/molecule/utils/playbooks/{create,destroy}.yml`.
   - **Test:** `molecule create -s timeweb`, then `molecule destroy -s timeweb`.
   - **Done when:**
     - create generates the key under the redirected HOME, starts the container on loopback,
       waits for it and posts `seed.json`;
     - destroy removes the container;
     - running destroy twice still passes.
4. timeweb scenarios:
   - **Files:** `extensions/molecule/{timeweb,timeweb-absent}/{molecule.yml,converge.yml,verify.yml,seed.json}`
     and the inventory hosts.
   - **Test:** `molecule test -s timeweb` and `molecule test -s timeweb-absent`.
   - **Done when:**
     - both pass the full sequence, idempotence included;
     - the verify assertions in the spec's table hold.
     - **Negative check:** a seed with only a higher-priced matching preset changes the
       asserted preset, so verify fails. Revert after the check.
5. vdsina scenarios:
   - **Files:** `extensions/molecule/{vdsina,vdsina-absent}/...`.
   - **Test:** `molecule test -s vdsina` and `molecule test -s vdsina-absent`.
   - **Done when:** both pass; the backup-schedule and server deletes are asserted for the
     matching ID only.
6. inferno scenarios:
   - **Files:** `extensions/molecule/{inferno,inferno-reinstall}/...`;
     `inferno-reinstall/molecule.yml` overrides `test_sequence` to drop idempotence.
   - **Test:** `molecule test -s inferno` and `molecule test -s inferno-reinstall`.
   - **Done when:**
     - both pass;
     - verify proves the `X-Key` header and key content (`inferno`);
     - verify proves the reinstall arguments plus a later `getinfo` (`inferno-reinstall`).
7. Selection script:
   - **Files:** `.github/scripts/molecule-scenarios.sh` (the macos version with
     `runners=(ubuntu-24.04)`).
   - **Test:** a dry run in a scratch clone with commits that touch:
     - `roles/vdsina/tasks/detect.yml`;
     - `extensions/molecule/inferno/verify.yml`;
     - `extensions/molecule/utils/fakeapi/fakeapi.py`;
     - `README.md` only.

     Also run it with an empty base and with a bad base.
   - **Done when:** the four commits select, in order:
     - `vdsina` and `vdsina-absent`;
     - `inferno` only;
     - all six;
     - `[]`.

     The empty base exits 1 and the bad base exits non-zero.
8. CI workflow:
   - **Files:** `.github/workflows/ci.yml`.
     - Add `schedule` (weekly), `workflow_dispatch`, and concurrency
       `ci-${{ github.event_name }}-${{ github.ref }}`.
     - The lint job installs `extensions/molecule/requirements.yml`.
     - Add a `changes` job and a `molecule` matrix job, as in macos.
   - **Test:** `yamllint .github`, then `actionlint` if it's installed.
   - **Done when:** the workflow lints clean, and the molecule job has
     `needs: [lint, changes]` and skips on an empty pairs list.
9. Lint, build and docs:
   - **Files:**
     - `Taskfile.yml`: add a `molecule` task;
     - `CHANGELOG.md`: a `## 2026-12-10` section;
     - `README.md`: the Testing section, after CI is green.
   - **Test:** see Verification.
   - **Done when:**
     - yamllint and ansible-lint are clean;
     - the built tarball holds no `extensions/` or `.github/` files;
     - the README describes the scenarios, the fake API's limits and the local run command.

## Verification

```sh
python3 -m venv /tmp/hosting-venv && . /tmp/hosting-venv/bin/activate
pip install -r requirements.txt -r extensions/molecule/requirements.txt ansible-lint==26.9.0 yamllint==1.38.0
ansible-galaxy collection install -r extensions/molecule/requirements.yml
yamllint -c .config/yamllint.yml $(git ls-files -co --exclude-standard '*.yml' '*.yaml')
ansible-lint -c .config/ansible-lint.yml
ansible-galaxy collection build --force --output-path /tmp/hosting-build && tar -tzf /tmp/hosting-build/flyoverhead-hosting-*.tar.gz | grep -E '^(extensions|\.github)/' && echo LEAK || echo clean
for s in timeweb timeweb-absent vdsina vdsina-absent inferno inferno-reinstall; do molecule test -s "$s" || break; done
pre-commit run --all-files
```

CI on the pull request must then pass all six molecule scenarios and the lint job.

## Deviations
- 2026-12-10, task 1: the repository's gitignored `.ansible/collections` holds a stale
  installed `flyoverhead.hosting`. create.yml therefore links the working tree into
  `$MOLECULE_EPHEMERAL_DIRECTORY/collections`, which comes first in `ANSIBLE_COLLECTIONS_PATH`.
  The CI molecule job no longer runs `ansible-galaxy collection install .`.
- 2026-12-10, task 3: the HOME redirect also hid the Docker CLI plugins (buildx) in
  `~/.docker/cli-plugins`. `config.yml` pins `DOCKER_CONFIG` to the real `~/.docker`.
- 2026-12-10, task 8: the molecule job timeout is 20 minutes, not macos's 60 (a scenario runs
  in under a minute).
- 2026-12-10, task 9: `galaxy.yml` build_ignore gains `.github` and `extensions`; it had
  neither, unlike macos.
- 2026-12-10, verification: the venv lives in the session scratchpad instead of `/tmp`.
  `pre-commit run` reports the local gitleaks hook's `gitleaks-run` as missing from `PATH`;
  `gitleaks dir` on every changed path found no leaks.
- 2026-12-10, review: vdsina seed IDs made distinct across datacenters, groups and plans,
  and verify asserts the plan lookup path. The fake answers 500 instead of dropping the
  connection on an unexpected error. Selection also runs every scenario on `meta/` or
  `plugins/` changes; the Taskfile uses `molecule test --all`. The spec was synced with the
  code: inventory group names, inferno auth, the vdsina-absent row, the inferno offline poll.
- 2026-12-10, CI: the first lint run failed on line-length in `config.yml` and `vdsina/verify.yml`.
  The local check had read the gitignored root `.yamllint` (yamllint prefers it over
  `YAMLLINT_CONFIG_FILE`); the Verification command now passes `-c .config/yamllint.yml`.
