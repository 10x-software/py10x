## `py10x-core` – Guide for AI Agents

This file is a **meta-guide** for tools and AI agents working in this repo.  
It points to canonical docs and records only the minimal, project-specific rules that agents must obey.

---

## 1. Where canonical knowledge lives

- **High-level overview**: see [`README.md`](README.md).
- **Installation / environment details**: see [`INSTALLATION.md`](INSTALLATION.md).
- **Concepts, traitables, getters/setters, storage, execution modes**: see [`GETTING_STARTED.md`](GETTING_STARTED.md).
- **Contribution workflow, code style, test layout**: see [`CONTRIBUTING.md`](CONTRIBUTING.md).
- **Security, changelog, community**: see `SECURITY.md`, `CHANGELOG.md`, `CODE_OF_CONDUCT.md`.
- **Release engineering & dev tooling** (`xx-build`, `xx-promote`, `constraints.txt`, CI gates): see [`dev_10x/README.md`](dev_10x/README.md). Agent guardrails: §7 below.
- **Low-level traitable implementation details**: see `core_10x/traitable.py` and existing tests in `core_10x/unit_tests/`.
- **Finance domain package** (`xx_fin/`, published as `py10x-fin-base`): see [`xx_fin/README.md`](xx_fin/README.md) and its own [`xx_fin/CHANGELOG.md`](xx_fin/CHANGELOG.md); its optional C++/AADC acceleration layer (`py10x-fin-base-cxx`): see [`xx_fin/cxxfin/README.md`](xx_fin/cxxfin/README.md).
- **Shared utilities** (`xxcommon/`): see [`xxcommon/README.md`](xxcommon/README.md).
- **C++ backend source**: lives in-tree under [`cxx10x/`](cxx10x/README.md) — `py10x-kernel` in `cxx10x/core_10x/` (e.g. `btraitable.{h,cpp}`, `py10x_kernel.cpp` for pybind11 bindings) and `py10x-infra` in `cxx10x/infra_10x/`. When a Python method's body is just a thin wrapper or its docstring/comment says it is provided "from c++" (e.g. the comment block in `core_10x/traitable.py` around `get_value` / `set_value` / `set_values`), consult these files to confirm the actual signature and surface area exposed to Python.

Agents should **link to and rely on those files**, not duplicate them here.

---

## 2. Environment & tooling rules for agents

- **Use UV and the project venv**
  - Assume development happens via `uv` and a local `.venv`.
  - When suggesting or running commands, prefer (from repo root — no `source .venv` needed):
    - `./xx-build init` for setup on a fresh clone (builds `cxx10x/` locally in the `dev` build mode: Debug, C++ edits rebuild on the next import), then plain `uv sync` to keep it current — see [`CONTRIBUTING.md`](CONTRIBUTING.md#development-setup).
    - `uv run pytest …` / `uv run ruff …` after the venv is prepared.

- **Respect C++ / cxx10x backend**
  - Treat the C++ backends (`cxx10x/`) as **opaque** from Python — do not reimplement or bypass them in Python; use the public Python APIs.
  - Read the C++ source when you need to verify what is actually exposed to Python — in particular `cxx10x/core_10x/btraitable.h` for the `BTraitable` API surface and `cxx10x/core_10x/py10x_kernel.cpp` for the pybind11 bindings that determine which methods are visible from Python. C++ changes are separate PyPI packages with their own release tags (`py10x-kernel-v*`, `py10x-infra-v*`); change them deliberately, not as a side effect of Python work.

- **Traitable Store & UI assumptions**
  - Mongo- and Postgres-backed tests skip when the server is unreachable locally; see [CONTRIBUTING.md § Testing](CONTRIBUTING.md#testing) and `INSTALLATION.md` § Optional Database Dependencies.
  - UI work should assume Rio/Qt backends as configured in `INSTALLATION.md` / `pyproject.toml`.

For any environment ambiguity, favor the patterns and instructions in `INSTALLATION.md` and `CONTRIBUTING.md`.

---

## 3. Traitable invariants agents must preserve

Most important invariants are around `core_10x.traitable.Traitable` and are documented in `GETTING_STARTED.md` and `core_10x/traitable.py`.  
Agents must **not** violate the following:

- **Construction & initialization**
  - **Never override `__init__`** on subclasses of `Traitable`; use `__post_init__` instead.
  - Only use `_replace=True` in constructors when you intentionally want to update non-ID traits of an existing entity with the same ID.

- **Trait definitions**
  - Always provide a **type annotation** for each trait, and use `T(...)` / `RT(...)` / `M(...)` as in the existing code.
  - Do not change the meaning of ID vs ID_LIKE vs regular vs runtime traits; follow `GETTING_STARTED.md` ([Core Concepts](GETTING_STARTED.md#core-concepts), [Object Identification System](GETTING_STARTED.md#object-identification-system)).

- **Getters / setters / converters**
  - Follow the existing naming contracts (`*_get`, `*_set`, `*_from_str`, `*_from_any_xstr`).
  - Keep getters side-effect free; put validation / cross-field updates into setters.

- **Storage & identity**
  - Maintain the shared-by-ID semantics: instances with the same ID share trait values.
  - Respect storage contexts (`CACHE_ONLY`, `MongoStore.instance(...)`, `PostgresStore.instance(...)`, `TsStore.instance_from_uri(...)`) and do not introduce ad-hoc persistence mechanisms.

Before changing anything under `core_10x/traitable.py` or traitable-heavy code, agents should:
- Read the relevant sections of `GETTING_STARTED.md`.
- Scan the corresponding tests in `core_10x/unit_tests/` to mirror existing patterns.

---

## 4. Testing & layout expectations

- **Test placement**
  - Core logic tests belong in `core_10x/unit_tests/`.
  - UI tests belong in `ui_10x/unit_tests/` or backend-specific test folders.
  - Infra/storage tests belong in `infra_10x/unit_tests/`.
  - **`manual_tests/` are not a pytest suite** — run them as scripts / `python -m …`. See
    [CONTRIBUTING.md § Manual Tests](CONTRIBUTING.md#manual-tests). Do not invoke them under
    `pytest` (the py10x plugin strips ambient vault env for unit isolation).

- **How to run tests / lints**
  - Prefer:
    - `uv run pytest` (or narrower paths) for **unit** tests.
    - `uv run ruff check .` for linting, then `uv run xx-style <changed files>` to space and align `=`
      (`kw = value`, aligned assignments and trait definitions) and write `#--` / `#==` comment leaders
      (not `# --`). There is no other formatter: match the
      hand formatting of nearby code (e.g. hand-ordered imports); `ruff format` is a no-op.

When adding new functionality, agents should **add or update tests** in the appropriate suite following nearby examples, rather than inventing new test patterns.

---

## 5. Language & style

- **Use American English spelling** throughout all code, comments, docstrings, and documentation.
  - ✓ `serializable`, `behavior`, `color`, `initialize`, `recognize`, `analyze`
  - ✗ `serialisable`, `behaviour`, `colour`, `initialise`, `recognise`, `analyse`

- **Comment only what is not obvious from the code.** A comment restating what the next line
  plainly does is noise. Explain *why*, a non-obvious constraint, or a trap — not *what*.
  - A comment should not be longer than the code it explains unless it carries a real insight
    (a dialect quirk, a footgun, why the obvious approach fails).
  - Prefer one dense line over three explanatory ones. The same applies to docstrings: state
    the contract and anything surprising about it, then stop.

---

## 6. Default agent behavior in this repo

- **Prefer existing patterns over new abstractions**
  - When in doubt, copy the style and structure from nearby code and tests instead of inventing a new mini-framework.

- **Minimize duplication**
  - If some behavior is already described in `README.md`, `GETTING_STARTED.md`, or tests, link or reference it rather than restating it.

- **Be conservative with Traitable changes**
  - Any changes in this package are potentially high impact.
  - Such changes should:
    - Be as small/local as possible.
    - Include focused tests.
    - Keep public semantics consistent with existing docs unless the change is explicitly a breaking redesign.

---

## 7. Release engineering — agent guardrails

**Canonical documentation:** [`dev_10x/README.md`](dev_10x/README.md). Read it before changing anything under `dev_10x/` or release workflows.

Rules agents must **not** violate:

- **Third-party deps:** never `==`-pin `[project.dependencies]` in published metadata — use ranges + [`constraints.txt`](dev_10x/README.md#constraintstxt--reproducibility). First-party siblings are `==`-pinned on `pre`/`prod` only — see [Pin model](dev_10x/README.md#pin-model-three-places).
- **Downstream ≠ sibling:** packages in `[tool.dev_10x.downstream]` depend on core; core does **not** publish a pin to them (unpublished `dependency-groups.test` only). Do not treat `not is_core` as sibling — see [dev_10x/README.md](dev_10x/README.md#the-packages-siblings-core-downstreams).
- **`xx_ci.py` kernel-free** — no `core_10x` imports before siblings install.
- **Dev env = `./xx-build` + plain `uv sync`** — `[tool.uv.sources]` in `pyproject.toml` is permanent (siblings and downstreams editable from this tree); build modes come from `[tool.dev_10x.modes]` via `./xx-build set-mode`, never hand-edited `uv.toml`. Never `uv sync --upgrade` / `uv lock --upgrade`.
- **`uv.lock` is the freeze; `constraints.txt` is generated from it** — run `xx-constraints compile` after dep changes and commit `pyproject.toml`, `uv.lock` and `constraints.txt` together; `-c constraints.txt` on every `uv pip install` (release workflows).
- **Sibling / downstream paths** in `[tool.dev_10x.siblings]` / `[tool.dev_10x.downstream]` only — keep `xx_promote.py`, `constraints.py`, `env_check.py` in sync.
- **Version ordering:** `packaging.version.Version` (`max`), never `git --sort=-v:refname` / `sort -V`.
- **`xx-promote` sync + recovery:** start/finish with local == `origin`; one atomic `git push --atomic` for all packages; isolated publish-trigger pushes — see [xx-promote](dev_10x/README.md#xx-promote--release-promotion). Recovery: `resync` + idempotent re-run, not in-place reconcile. `pre` / `prod` / `yank` **push by default** (and so publish): run them only with `--dry-run` unless the user asks for the release; never `git push` the result of a `--no-push` run.
- **Publish triggers only** on `pre/`/`prod/` tags — not version tags or `.dev` markers on `main` — see [CI release gates](dev_10x/README.md#ci-release-gates).
- **setuptools-scm:** dirty `pyproject.toml` or shallow checkout breaks versions; CI needs `fetch-depth: 0` and `fetch-tags: true`.
- **CI install:** test jobs use `./xx-build init --mode ci-release --locked`; release workflows `uv pip install -e . --all-extras --requirements pyproject.toml`; tag triggers exclude `*_yanked`.
- **Promotion tests:** `test_xx_utils.py`, `test_xx_plan.py`, `test_xx_promote.py`, `test_xx_promote_e2e.py`, `test_xx_tooling_guards.py`.

---

## 8. Contributors who are not code owners

These rules apply only when the user is not a code owner in [`.github/CODEOWNERS`](.github/CODEOWNERS)
(`gh api user -q .login`); owners are exempt.

- **Simplicity and correctness first:** make the simplest change that is correct, and report framework issues rather
  than fixing them.
- **Framework is owner-only:** don't change `core_10x/`, `cxx10x/`, `infra_10x/`, `dev_10x/`, `ui_10x/` or test
  isolation/fixtures, and don't work around them in domain code: for a framework bug or design problem, stop and write
  a minimal repro and an issue draft for the owners. An unavoidable workaround stays a few lines in domain code, marked
  `TODO` with the issue link.
- **No performance work unless asked**, anywhere — `xx_fin/` and `xxcommon/` included: no caches, memoization, batch
  loading or narrowed ranges. If something is slow, measure it and report the numbers.
- **Run the whole suite before committing** (`uv run pytest` from the root) and never leave a test failing.

## Claude Code cloud specific instructions

When `as-dev` is on `PATH`, the environment was set up by [`scripts/cloud_setup.sh`](scripts/cloud_setup.sh): the
checkout and venv belong to the non-root `ubuntu` user while the session runs as root. Run `uv` / `pytest` / `xx-build`
through it (`as-dev uv run pytest …`); running them as root leaves root-owned files in `.venv` and `build/`.
The SessionStart hook [`scripts/cloud_services.sh`](scripts/cloud_services.sh) starts Postgres (5432 trust, 5433
password-auth) and the Mongo replica set (27017), so `infra_10x` and store tests run instead of skipping; do not run
`xx-test-postgres-auth start` there (5433 is already taken by a native cluster). If the setup script ran out of time,
an async SessionStart hook ([`scripts/cloud_dev_env_hook.sh`](scripts/cloud_dev_env_hook.sh)) finishes the venv in
the background: the session is told at start, and again when it is done; run nothing through `as-dev` until then.

## Cursor Cloud specific instructions

### Services overview

| Service | Purpose | How to start |
|---------|---------|-------------|
| MongoDB 8 (replica set) | Optional — mongo-backed `infra_10x` tests skip when absent | `docker start mongo-rs` (container pre-exists in snapshot) |
| PostgreSQL | Optional — postgres-backed `infra_10x` tests skip when absent | Homebrew Postgres or Docker trust + OS-user role; each pytest session creates/drops its own `py10x_test_*` database — see [INSTALLATION.md](INSTALLATION.md#optional-database-dependencies) |
| Docker daemon | Hosts MongoDB container | `sudo dockerd &>/tmp/dockerd.log &` |
| Playwright/Chromium | Required for `ui_10x/rio` browser-based tests | Pre-installed; no startup needed |

### Starting services before running tests

MongoDB and PostgreSQL are **optional** for local runs — Postgres-backed tests soft-skip via
`need()` when unreachable; the Mongo matrix entry hard-fails if Mongo is down. Start them only
when you want full `infra_10x` coverage. The Docker daemon and MongoDB container are
pre-configured but **not auto-started** in this environment:

```bash
sudo dockerd &>/tmp/dockerd.log &
sleep 3
docker start mongo-rs
```

Wait for MongoDB to be writable (the replica set is already initiated):

```bash
docker exec mongo-rs mongosh --quiet --eval "db.hello().isWritablePrimary"
# Should print: true
```

Local Postgres should accept passwordless OS-user login on port 5432
(each pytest session creates and drops its own `py10x_test_*` database). For with-auth smoke tests on 5433:
`uv run xx-test-postgres-auth start` (prefers Docker, falls back to Homebrew — see
[`dev_10x/README.md`](dev_10x/README.md)).
CI uses `.github/actions/setup-postgres` for both.

### Running tests, lint, and build

See [CONTRIBUTING.md](CONTRIBUTING.md#development-workflow) (`uv run pytest`, `uv run ruff`, `uv build`).

### Non-obvious caveats

- MongoDB must run as a **replica set** (`--replSet rs0`), not standalone, for transaction tests — see [INSTALLATION.md](INSTALLATION.md#optional-database-dependencies).
- PostgreSQL for infra tests expects OS-user trust auth on port 5432 (same as CI) — see INSTALLATION.md.
- The Docker socket permissions may need fixing after daemon restart: `sudo chmod 666 /var/run/docker.sock`.
- The Docker storage driver is set to `fuse-overlayfs` and iptables uses `iptables-legacy` — these are required for nested container environments.
- `uv` is installed at `~/.local/bin/uv`; ensure `$HOME/.local/bin` is on `PATH`.
