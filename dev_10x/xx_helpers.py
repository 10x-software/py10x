from __future__ import annotations

import functools
import subprocess
import sys
from pathlib import Path

import tomlkit
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.version import InvalidVersion, Version


class VersionHelpers:
    # A no-op lower bound (every version satisfies it) whose only job is to name a pre-release in an
    # *inclusive* operator, which flips on uv's per-package pre-release admission
    # (`SpecifierSet.prereleases`) without `--prerelease=allow`.
    PRERELEASE_ENABLE   = '>=0.0.0.dev0'

    #--------------------------------------------------------------------------------------------
    # Pure helpers (no I/O) - exercised directly by the unit tests.
    #--------------------------------------------------------------------------------------------
    YANKED_SUFFIX       = '_yanked'
    PUBLISH_PRE_PREFIX  = 'pre/'
    PUBLISH_PROD_PREFIX = 'prod/'

    @classmethod
    def publish_trigger_prefix(cls, flavor: str) -> str:
        if flavor not in ('pre', 'prod'):
            raise ValueError(f'unknown publish flavor {flavor!r}')
        return cls.PUBLISH_PRE_PREFIX if flavor == 'pre' else cls.PUBLISH_PROD_PREFIX

    @classmethod
    def publish_trigger_tag(cls, release_tag: str, flavor: str) -> str:
        """CI-only tag on the release commit — workflows listen here, not on the release tag."""
        return f'{cls.publish_trigger_prefix(flavor)}{release_tag}'

    @classmethod
    def publish_trigger_globs(cls, tag_prefix: str) -> tuple[str, str]:
        return (f'{cls.PUBLISH_PRE_PREFIX}{tag_prefix}*', f'{cls.PUBLISH_PROD_PREFIX}{tag_prefix}*')

    @classmethod
    def existing_publish_trigger_tags(cls, raw_tags: list[str], release_prefix: str) -> list[str]:
        """Prior publish triggers for one package (one canonical trigger; pre or prod)."""
        return [t for t in raw_tags if cls.is_publish_trigger_tag(t) and t.split('/', 1)[1].startswith(release_prefix)]

    @classmethod
    def publish_trigger_flavor(cls, version: Version) -> str:
        return 'prod' if cls.is_final(version) else 'pre'

    @classmethod
    def is_publish_trigger_tag(cls, tag: str) -> bool:
        return tag.startswith((cls.PUBLISH_PRE_PREFIX, cls.PUBLISH_PROD_PREFIX))

    @classmethod
    def is_main_dev_marker(cls, v: Version) -> bool:
        """A `.dev` tag on `main` for setuptools-scm — not a publishable release.

        Two shapes: `{T}rc{N}.dev` (next-rc-line marker set by `pre`) and `{T}rc0.dev` (post-final
        marker set by `prod`, where `T` is `next_micro` of the released final).
        """
        if not v.is_devrelease:
            return False
        if v.pre is not None and v.pre[0] == 'rc':
            return True
        return not v.is_postrelease

    @classmethod
    def main_dev_marker_tag(cls, release_tag: str, prefix: str) -> str:
        """Companion marker on `main` when cutting rcN: `{prefix}{T}rc(N+1).dev`.

        Placed on `main` HEAD at the fork so setuptools-scm on `main` reads as the *next* rc line
        while the publishable rcN tag lives on `pre`.
        """
        if not release_tag.startswith(prefix):
            raise ValueError(f'{release_tag!r} does not start with {prefix!r}')
        ver = Version(release_tag[len(prefix) :])
        if ver.pre is None or ver.pre[0] != 'rc':
            raise ValueError(f'{release_tag!r} is not an rc release tag')
        target = cls.base_version(ver)
        return f'{prefix}{target}rc{ver.pre[1] + 1}.dev'

    @classmethod
    def main_post_final_dev_marker_tag(cls, final_tag: str, prefix: str) -> str:
        """Companion marker on `main` after `prod`: `{prefix}{next_micro(T)}rc0.dev`.

        Keeps setuptools-scm on `main` strictly above the just-published final `{T}` while anchoring
        the *next* micro's rc line (a stale `{T}rc(N+1).dev` rc-line marker would rank below `{T}`).
        """
        if not final_tag.startswith(prefix):
            raise ValueError(f'{final_tag!r} does not start with {prefix!r}')
        ver = Version(final_tag[len(prefix) :])
        if not cls.is_final(ver):
            raise ValueError(f'{final_tag!r} is not a final release tag')
        return f'{prefix}{cls.next_micro(cls.base_version(ver))}rc0.dev'

    @classmethod
    def existing_main_dev_marker_tags(cls, raw_tags: list[str], prefix: str) -> list[str]:
        """All `{prefix}*.dev` main markers currently present (rc-line or post-final)."""
        return [t for t, v in cls.parse_pkg_tags(raw_tags, prefix, include_dev_markers = True) if cls.is_main_dev_marker(v)]

    @classmethod
    def parse_pkg_tags(
        cls,
        raw_tags: list[str],
        prefix: str,
        include_yanked: bool = False,
        include_dev_markers: bool = False,
    ) -> list[tuple[str, Version]]:
        """Strip `prefix` from each tag and parse the remainder as a PEP 440 version.

        Tags that don't start with `prefix` or don't parse are dropped. For *selection* (the default),
        yanked `..._yanked` tags and `{T}*.dev` main scm markers are dropped; yanked tags are included
        — with their `_yanked` stripped before parsing — when `include_yanked` is set, for
        *generation*: a yanked version number is consumed (PyPI forbids re-upload), so the next-version
        floor must count it even though selection won't. Main markers are included only when
        `include_dev_markers` is set.
        """
        out: list[tuple[str, Version]] = []
        for tag in raw_tags:
            if not tag.startswith(prefix):
                continue
            rest = tag[len(prefix) :]
            if rest.endswith(cls.YANKED_SUFFIX):
                if not include_yanked:
                    continue
                rest = rest[: -len(cls.YANKED_SUFFIX)]
            try:
                ver = Version(rest)
            except InvalidVersion:
                continue
            if not include_dev_markers and cls.is_main_dev_marker(ver):
                continue
            out.append((tag, ver))
        return out

    @staticmethod
    def is_final(v: Version) -> bool:
        return not v.is_prerelease and not v.is_devrelease

    @classmethod
    def is_final_version_string(cls, version_string: str) -> bool:
        return cls.is_final(Version(version_string))

    @classmethod
    def validate_next_version_override(cls, version_string: str) -> str:
        """Normalize a `--next-version` override to `X.Y.Z`; raises `ValueError` on anything else.

        Used to let a caller pin the target `pre` cuts (e.g. a manual minor/major bump) instead of
        the automatic `target_version`; must be a plain released version, not an rc/dev/post.
        """
        try:
            v = Version(version_string)
        except InvalidVersion:
            raise ValueError(f'--next-version must be a released X.Y.Z version, got {version_string!r}') from None
        if not cls.is_final(v):
            raise ValueError(f'--next-version must be a released X.Y.Z version (no rc/dev/post), got {version_string!r}')
        return cls.base_version(v)

    @classmethod
    def parse_next_version_overrides(cls, spec: str, default_names: list[str]) -> dict[str, str]:
        """Parse a `--next-version` spec into `{pkg name: X.Y.Z}`.

        Comma-separated entries mix. A bare `X.Y.Z` sets every name in `default_names` (core +
        siblings, the coordinated group). `name=X.Y.Z` sets that one package (a sibling, or a
        downstream outside the group). A later entry replaces an earlier one for the same name, and
        a bare token rewrites the whole group, so an exception for a group member comes after it
        (`0.4.0,py10x-kernel=0.5.0`). `0.4.0,py10x-fin-base=0.2.0` sets the group to 0.4.0 and that
        downstream to 0.2.0. Raises `ValueError` on a malformed entry or a non-final version; does
        not check `name` against the real package registry - the caller does.
        """
        overrides: dict[str, str] = {}
        for raw in spec.split(','):
            part = raw.strip()
            if '=' not in part:
                version = cls.validate_next_version_override(part)
                overrides.update(dict.fromkeys(default_names, version))
                continue
            name, sep, version = part.partition('=')
            if not sep or not name:
                raise ValueError(f'--next-version: malformed entry {part!r}; expected name=X.Y.Z')
            overrides[name] = cls.validate_next_version_override(version.strip())
        return overrides

    @classmethod
    def latest_final(cls, parsed: list[tuple[str, Version]]) -> Version | None:
        """Highest released (non pre/dev) version, by PEP 440 ordering.

        `max()` over `Version` is used deliberately: `git --sort=-v:refname` / `sort -V` misorder
        pre-releases (they rank `0.2.3` below `0.2.3rc1`).
        """
        finals = [v for _, v in parsed if cls.is_final(v)]
        return max(finals) if finals else None

    @staticmethod
    def latest_matching_tag(parsed: list[tuple[str, Version]], spec: str) -> str | None:
        """The highest tag whose version satisfies `spec` (a PEP 440 specifier string), or None.

        `SpecifierSet.filter` honours the set's own pre-release flag, so a prerelease-admitting dev pin selects
        the latest rc while a final-only pin selects the latest final - i.e. exactly what a consumer
        of the about-to-be-published pin would resolve to.
        """
        by_ver      = {v: t for t, v in parsed}
        eligible    = list(SpecifierSet(spec).filter(by_ver))
        return by_ver[max(eligible)] if eligible else None

    @staticmethod
    def base_version(v: Version | str) -> str:
        """The `X.Y.Z` release of a version, zero-padded to three components."""
        v   = Version(str(v))
        rel = [*list(v.release), 0, 0, 0]
        return f'{rel[0]}.{rel[1]}.{rel[2]}'

    @classmethod
    def next_micro(cls, base: str) -> str:
        """`0.2.0` -> `0.2.1` (the setuptools-scm guess-next-dev bump)."""
        major, minor, micro = (int(p) for p in cls.base_version(base).split('.'))
        return f'{major}.{minor}.{micro + 1}'

    @classmethod
    def target_version(cls, parsed: list[tuple[str, Version]]) -> str:
        """The in-development target `T` for the next `pre` cut, keyed off the **highest** tag so versions only go up.

        - Highest tag is a **final** `F` → `next_micro(F)` (start the next micro's rc train).
        - Highest tag is an **rc** → keep its base so that rc line continues (`0.3.0rc1` → `T=0.3.0`
          → next `0.3.0rc2`) - even above `next_micro(latest_final)`, e.g. after `--next-version 0.3.0`.
        - Never tagged → `0.0.1`.
        """
        latest = cls.latest_tag(parsed)
        if latest is None:
            return '0.0.1'
        base = cls.base_version(latest[1])
        return cls.next_micro(base) if cls.is_final(latest[1]) else base

    @classmethod
    def next_rc(cls, parsed: list[tuple[str, Version]], target: str) -> int:
        """Next rc number for `target`: max existing rc for that base + 1, else 1."""
        rcs = [v.pre[1] for _, v in parsed if cls.base_version(v) == target and v.pre is not None and v.pre[0] == 'rc']
        return (max(rcs) + 1) if rcs else 1

    @classmethod
    def latest_rc_tag(cls, parsed: list[tuple[str, Version]], target: str) -> str | None:
        """The highest-numbered rc tag for `target`, or None - used to skip minting a duplicate."""
        rcs = [(t, v) for t, v in parsed if cls.base_version(v) == target and v.pre is not None and v.pre[0] == 'rc']
        return max(rcs, key = lambda tv: tv[1])[0] if rcs else None

    @classmethod
    def latest_tag(cls, parsed: list[tuple[str, Version]]) -> tuple[str, Version] | None:
        """Highest-version tag (rc or final), or None when the package has never been tagged."""
        return max(parsed, key = lambda tv: tv[1]) if parsed else None

    @staticmethod
    def latest_rc_tag_overall(parsed: list[tuple[str, Version]]) -> str | None:
        """Highest-version rc tag across all targets, or None - the commit `pre` derives to."""
        rcs = [(t, v) for t, v in parsed if v.pre is not None and v.pre[0] == 'rc']
        return max(rcs, key = lambda tv: tv[1])[0] if rcs else None

    @classmethod
    def latest_final_tag(cls, parsed: list[tuple[str, Version]]) -> str | None:
        """Highest-version final tag, or None - the commit `prod` derives to."""
        finals = [(t, v) for t, v in parsed if cls.is_final(v)]
        return max(finals, key = lambda tv: tv[1])[0] if finals else None

    @classmethod
    def publish_release_tag(cls, parsed: list[tuple[str, Version]], flavor: str) -> str | None:
        """Latest existing release tag to attach a publish trigger to (`pre` -> rc, `prod` -> final)."""
        if flavor == 'pre':
            return cls.latest_rc_tag_overall(parsed)
        if flavor == 'prod':
            return cls.latest_final_tag(parsed)
        raise ValueError(f'unknown publish flavor {flavor!r}')

    @classmethod
    def pending_promotions(
        cls,
        parsed: list[tuple[str, Version]],
        published: set[Version],
    ) -> list[tuple[str, Version]]:
        """Tags pushed since the latest PyPI release that are not on PyPI yet, oldest first.

        The floor is `max(published)` — in this project's CI, publish is atomic (the workflow uploads
        to PyPI), so a version on the index is a successful publish. Only tags strictly newer than
        that floor and still absent from PyPI are reported; abandoned pre-PyPI history and superseded
        rc attempts before the last publish stay hidden. When nothing is published yet, just the
        single latest tag is returned (the in-flight first release).
        """
        if not parsed:
            return []
        if not published:
            latest = cls.latest_tag(parsed)
            return [latest] if latest else []
        floor = max(published)
        return sorted(
            [(t, v) for t, v in parsed if v > floor and v not in published],
            key = lambda tv: tv[1],
        )

    @classmethod
    def rc_window_exclusive_upper(cls, rc_version: str) -> str:
        """Exclusive upper bound for an rc-window pin: `rc(N+1)` after coordinated `rcN`.

        Must stay in lockstep with `main_dev_marker_tag` (marker `{T}rc(N+1).dev` ↔ upper `<rc(N+1)`).
        """
        ver = Version(rc_version)
        if ver.pre is None or ver.pre[0] != 'rc':
            raise ValueError(f'{rc_version!r} is not an rc version')
        return f'{cls.base_version(ver)}rc{ver.pre[1] + 1}'

    @classmethod
    def rc_window_pin(cls, rc_version: str) -> str:
        """`main` forward pin after coordinated rcN: `>=rcN,<rc(N+1)`.

        The inclusive rc floor auto-enables prereleases (no `>=0.0.0.dev0` sentinel). The exclusive
        upper blocks the next publishable rc on the index while a fresh cxx10x `main` (marker
        `rc(N+1).dev`) stays inside the window.
        """
        upper = cls.rc_window_exclusive_upper(rc_version)
        return f'>={rc_version},<{upper}'

    @classmethod
    def post_final_window_exclusive_upper(cls, final_version: str) -> str:
        """Exclusive upper bound for a post-prod window: `{next_micro(T)}rc1`.

        Must stay in lockstep with `main_post_final_dev_marker_tag` (`{next_micro}rc0.dev` ↔ upper
        `<{next_micro}rc1`).
        """
        return f'{cls.next_micro(final_version)}rc1'

    @classmethod
    def post_final_window_pin(cls, final_version: str) -> str:
        """`main` forward pin after prod final T: `>=T,<{next_micro(T)}rc1`.

        Admits the post-final marker editable (`{next_micro}rc0.dev`) and blocks the next publishable
        rc (`{next_micro}rc1`) and the `{next_micro}` final — unlike `>=T,<next_micro>`.
        """
        upper = cls.post_final_window_exclusive_upper(final_version)
        return f'>={final_version},<{upper}'

    @classmethod
    def main_forward_window_pin(cls, coordinated_version: str) -> str:
        """`main` epilogue forward pin from a batch coordinated version (rc or final)."""
        if cls.is_final_version_string(coordinated_version):
            return cls.post_final_window_pin(coordinated_version)
        return cls.rc_window_pin(coordinated_version)

    @classmethod
    def main_forward_pin_from_selection(cls, parsed: list[tuple[str, Version]]) -> str:
        """`main` forward pin implied by a package's remaining (non-yanked) release tags."""
        latest = cls.latest_tag(parsed)
        if latest is None:
            return cls.post_final_window_pin('0.0.0')
        return cls.main_forward_window_pin(str(latest[1]))

    @classmethod
    def dev_pin(cls, floor: str, target: str) -> str:
        """Legacy prerelease-admitting dev pin (retired on `main`; kept for tests).

        `<=target,!=target` includes every pre-release of `target` (unlike `<target`, which the PEP 440
        rules strip pre-releases from) while dropping the final; `PRERELEASE_ENABLE` makes uv consider
        those pre-releases without `--prerelease=allow`.
        """
        return f'>={floor},<={target},!={target},{cls.PRERELEASE_ENABLE}'

    @classmethod
    def final_pin(cls, target: str) -> str:
        """Final-only pin for a release branch: admits `target` + its post releases, no pre/dev.

        Legacy `main`-floor / pre-rc-coordination form. The published-wheel forward pin on
        `pre`/`prod` is now `exact_pin` (exact `==`); see `dev_10x/README.md` (Pin model).
        """
        return f'>={target},<{cls.next_micro(target)}'

    @staticmethod
    def exact_pin(version: str) -> str:
        """Exact coordinated forward pin for a published wheel (rc or final): `==X.YrcN` / `==X.Y`.

        The external coordination guarantee (core -> siblings on `pre`/`prod`): `==<pre>` auto-enables
        prereleases on its own (no token needed) and `==<final>` admits only that final - not its rc,
        not its `.postN`. Guarded in `test_xx_utils.py` (coordination pin forms).
        """
        return f'=={version}'

    @staticmethod
    def test_group_dep_pin(name: str, version: str) -> str:
        """Unpublished `dependency-groups.test` pin (core -> downstream): `{name}>={version}`.

        `>=` not `==`: the prerelease token falls out for free - `>=Trc` admits prereleases, `>=T`
        admits only finals. Uncapped but self-correcting via the downstream's forward `==` on core.
        """
        return f'{name}>={version}'


class GitHelpers:
    #--------------------------------------------------------------------------------------------
    # git I/O (thin wrappers)
    #--------------------------------------------------------------------------------------------
    @staticmethod
    def git(repo: Path, *args: str, check: bool = True) -> str:
        res = subprocess.run(['git', *args], cwd = repo, text = True, capture_output = True, check = False)
        if check and res.returncode != 0:
            raise RuntimeError(f'git {" ".join(args)} (in {repo}) failed:\n{res.stderr.strip()}')
        return res.stdout.strip()

    @classmethod
    def list_tags(cls, repo: Path, pattern: str) -> list[str]:
        out = cls.git(repo, 'tag', '--list', pattern)
        return [t for t in out.splitlines() if t]

    @classmethod
    def require_clean(cls, repo: Path) -> None:
        if cls.git(repo, 'status', '--porcelain', '--untracked-files=no'):
            raise RuntimeError(f'uncommitted tracked changes in {repo} - commit or stash first')

    @classmethod
    def has_origin(cls, repo: Path) -> bool:
        return 'origin' in cls.git(repo, 'remote').split()

    @classmethod
    def ls_remote_ref(cls, repo: Path, ref: str) -> str | None:
        """The commit `origin` has for `ref` (e.g. 'refs/heads/main'), live; None when absent."""
        out = cls.git(repo, 'ls-remote', 'origin', ref)
        return out.split('\t', 1)[0] if out else None

    @classmethod
    def _tags_matching_glob(cls, tags: set[str], pattern: str) -> set[str]:
        """`git tag -l` / `ls-remote` pattern matching differs; compare by prefix instead."""
        if pattern.endswith('*'):
            prefix = pattern[:-1]
            return {t for t in tags if t.startswith(prefix)}
        return tags & {pattern}

    @classmethod
    def tag_ids(cls, repo: Path, pattern: str) -> dict[str, str]:
        """Local tags matching `pattern`: name -> the object its ref holds (the tag object, if annotated)."""
        out = cls.git(repo, 'for-each-ref', '--format=%(objectname) %(refname:strip=2)', 'refs/tags')
        ids = {name: sha for sha, name in (line.split(' ', 1) for line in out.splitlines())}
        return {t: ids[t] for t in cls._tags_matching_glob(set(ids), pattern)}

    @classmethod
    def ls_remote_tag_ids(cls, repo: Path, pattern: str) -> dict[str, str]:
        """Tags on `origin` matching `pattern`: name -> the object its ref holds, as in `tag_ids` (peeled `^{}` lines skipped)."""
        out = cls.git(repo, 'ls-remote', '--tags', 'origin', pattern)
        ids = {}
        for line in out.splitlines():
            sha, _, ref = line.partition('\t')
            if ref and not ref.endswith('^{}'):
                ids[ref.removeprefix('refs/tags/')] = sha

        return {t: ids[t] for t in cls._tags_matching_glob(set(ids), pattern)}

    @classmethod
    def ls_remote_tags(cls, repo: Path, pattern: str) -> set[str]:
        """Tag names on `origin` matching `pattern`."""
        return set(cls.ls_remote_tag_ids(repo, pattern))

    @classmethod
    def tag_on_origin(cls, repo: Path, tag: str) -> bool:
        """True when `tag` exists on `origin` (always True when there is no `origin`)."""
        if not cls.has_origin(repo):
            return True
        return tag in cls.ls_remote_tags(repo, tag)

    @classmethod
    def require_synced(cls, repo: Path, tag_globs: list[str]) -> None:
        """Ensure we can safely start a promote from a state consistent with origin.

        - Tree must be clean (no uncommitted tracked changes).
        - local main must match origin/main (hard error — user must push/pull first).
        - Managed tags (release tags, dev markers, publish triggers) are *reconciled* to origin:
            * anything remote has but we don't is fetched,
            * anything we have locally that remote no longer has is deleted
              (this cleans up stale dev markers that were retired by a previous promote/yank
              on another machine, deleted triggers, etc.).

        This means pure tag-only differences (including "stale dev tags" that were deleted
        on the remote) are handled automatically. Local-only tags created by an unpushed
        `xx-promote` run are discarded to reach the remote view — consistent with the
        documented recovery model of "resync and start again".

        After this call, managed tags match origin (when origin exists). Untracked files are OK.
        The remote half is skipped for pure-local dev (no origin).
        """
        cls.require_clean(repo)
        if not cls.has_origin(repo):
            return
        cls.git(repo, 'fetch', '--quiet', '--prune', '--prune-tags', 'origin')
        remote_main = cls.ls_remote_ref(repo, 'refs/heads/main')
        if remote_main is not None and cls.git(repo, 'rev-parse', 'main') != remote_main:
            raise RuntimeError(f'{repo}: local main != origin/main - push/pull main before promoting')

        # Reconcile managed tags to exactly what origin currently has.
        # We deliberately delete only-local managed tags here (they are coordination state
        # owned by xx-promote). This is safe and desirable for dev markers and matches the
        # "remote is authoritative for these tags" model.
        for glob in tag_globs:
            local   = cls._tags_matching_glob(set(cls.list_tags(repo, glob)), glob)
            remote  = cls.ls_remote_tags(repo, glob)

            only_local  = sorted(local - remote)
            only_remote = sorted(remote - local)

            for t in only_local:
                cls.git(repo, 'tag', '-d', t, check = False)
            for t in only_remote:
                cls.git(repo, 'fetch', '-q', 'origin', 'tag', t)

            if only_local:
                # We only notify on deletions (stale dev markers etc. that were removed on remote).
                # Fetches of new remote tags are silent.
                print(f'  cleaned stale managed tags not present on origin: {only_local}')

    @classmethod
    def tag_commit(cls, repo: Path, tag: str) -> str:
        return cls.git(repo, 'rev-list', '-n', '1', tag)

    @staticmethod
    def repo_relative_subtree(repo: Path, path: Path) -> str:
        """Repo-relative path for `path` (`.` when `path` is the repo root)."""
        rel = path.resolve().relative_to(repo.resolve())
        return rel.as_posix() if rel.parts else '.'

    # The dependency freeze, generated from pyproject files by `xx-constraints compile`: never a source
    # change, so a freeze refresh alone must not re-cut a package.
    DERIVED_FILES = ('uv.lock', 'constraints.txt')

    @staticmethod
    def diff_pathspecs(*sibling_subdirs: str) -> tuple[str, ...]:
        """`git diff` pathspecs for a package's default release footprint: the **whole repo minus
        the other packages' paths** (their subtrees and explicit `footprint` entries).

        Rule: a change inside a package's own dir affects that package only; anything *outside* every
        package (shared CI, root build config, …) affects all default-footprint packages. Packages
        with an explicit `footprint` (the C++ siblings) opt out of shared files entirely.
        """
        return ('.', *(f':(exclude){s}' for s in (*sibling_subdirs, *GitHelpers.DERIVED_FILES)))

    @classmethod
    def changed_files(cls, repo: Path, base: str, rev: str = 'HEAD', *pathspecs: str) -> list[str]:
        out = cls.git(repo, 'diff', '--name-only', base, rev, '--', *pathspecs)
        return [line for line in out.splitlines() if line]

    @classmethod
    def tree_changed_since_tag(cls, repo: Path, tag: str, *pathspecs: str, rev: str = 'HEAD') -> bool:
        """True when any of `pathspecs` (repo-relative, `.` = whole repo) differs `tag`..`rev`.

        `rev` is the cut base (`main` HEAD for `pre --from=main`); defaults to `HEAD`.
        """
        res = subprocess.run(
            ['git', 'diff', '--quiet', tag, rev, '--', *pathspecs],
            cwd             = repo,
            capture_output  = True,
            text            = True,
            check           = False,
        )
        if res.returncode == 0:
            return False
        if res.returncode == 1:
            return True
        raise RuntimeError(f'git diff --quiet {tag} {rev} -- {" ".join(pathspecs)} (in {repo}) failed:\n{res.stderr.strip()}')

    @classmethod
    def is_ancestor(cls, repo: Path, ancestor: str, descendant: str) -> bool:
        """True iff `ancestor` is an ancestor of `descendant` (`git merge-base --is-ancestor`).

        The `--from=main` reachability gate: `is_ancestor(repo, "main", "HEAD")` must hold so a cut
        is never taken from a stale `main`.
        """
        res = subprocess.run(
            ['git', 'merge-base', '--is-ancestor', ancestor, descendant],
            cwd             = repo,
            capture_output  = True,
            text            = True,
            check           = False,
        )
        if res.returncode in (0, 1):
            return res.returncode == 0
        raise RuntimeError(f'git merge-base --is-ancestor {ancestor} {descendant} (in {repo}) failed:\n{res.stderr.strip()}')

    @classmethod
    def file_at_ref(cls, repo: Path, ref: str, rel_path: str) -> str | None:
        """Contents of `rel_path` at `ref` (`git show ref:path`), or None when absent at that ref."""
        res = subprocess.run(
            ['git', 'show', f'{ref}:{rel_path}'],
            cwd             = repo,
            capture_output  = True,
            text            = True,
            check           = False,
        )
        return res.stdout if res.returncode == 0 else None

    @classmethod
    def git_root(cls, path: Path) -> Path:
        return Path(cls.git(path, 'rev-parse', '--show-toplevel'))

    @staticmethod
    def release_branch(flavor: str, name: str, is_core: bool) -> str:
        """Tool-owned release-line branch name for a package (`flavor` in {"pre", "prod"}): bare
        ``pre`` / ``prod`` for core, ``pre-{name}`` for every other package - not ``pre/{name}``, git
        forbids ``refs/heads/pre`` and ``refs/heads/pre/...`` together.

        Publish-trigger *tags* stay ``pre/{release}`` / ``prod/{release}`` (``refs/tags/``).
        """
        return flavor if is_core else f'{flavor}-{name}'


class PyProjectHelpers:
    #--------------------------------------------------------------------------------------------
    # pyproject rewrites (tomlkit, format-preserving)
    #--------------------------------------------------------------------------------------------
    @staticmethod
    def _load(path: Path):
        return tomlkit.parse(path.read_text(encoding = 'utf-8'))

    @staticmethod
    def _dump(path: Path, doc) -> None:
        path.write_text(tomlkit.dumps(doc), encoding = 'utf-8', newline = '\n')

    @classmethod
    def project_name(cls, path: Path) -> str:
        """`[project.name]` - the package this pyproject.toml declares itself to be."""
        return str(cls._load(path)['project']['name'])

    @classmethod
    def dependency_spec(cls, path: Path, name: str) -> str:
        """The version specifier currently pinned for dependency `name` in [project.dependencies]."""
        doc = cls._load(path)
        for entry in doc['project']['dependencies']:
            req = Requirement(str(entry))
            if req.name == name:
                return str(req.specifier)
        raise KeyError(f'{name} not in {path} [project.dependencies]')

    @staticmethod
    def exact_pins_from_text(text: str, names: set[str]) -> dict[str, str]:
        """{name: pinned version} for each `name` carrying an exact `==` in a pyproject's deps `text`.

        Reads the forward `==` pins already published on a `pre`/`prod` tag (via `git show`), so the
        planner can decide whether core's current pin lags a sibling's latest tag. Names without an
        `==` specifier (e.g. a `main` dev pin) are omitted.
        """
        doc                 = tomlkit.parse(text)
        out: dict[str, str] = {}
        for entry in doc.get('project', {}).get('dependencies', []):
            req = Requirement(str(entry))
            if req.name in names:
                exact = [s.version for s in req.specifier if s.operator == '==']
                if exact:
                    out[req.name] = exact[0]
        return out

    @staticmethod
    def forward_pin_edits(deps: list[str], pins: dict[str, str]) -> list[str]:
        """Return a new dependency list with `pins` ({name: specifier}) applied, format `name (spec)`."""
        out: list[str] = []
        for entry in deps:
            try:
                name = Requirement(entry).name
            except Exception:  # noqa: BLE001 - captured
                out.append(entry)
                continue
            out.append(f'{name} ({pins[name]})' if name in pins else entry)
        return out

    @staticmethod
    def diff_is_only_forward_pin_edits(old_text: str, new_text: str, names: set[str]) -> bool:
        """True when `new_text` differs from `old_text` only in the pin specifiers of `names` and the
        unpublished `dependency-groups.test` (both rewritten by xx-promote epilogues)."""
        if old_text == new_text:
            return True

        def _dep_specs(text: str) -> dict[str, str]:
            doc = tomlkit.parse(text)
            return {Requirement(str(e)).name: str(Requirement(str(e)).specifier) for e in doc.get('project', {}).get('dependencies', [])}

        def _without_deps(text: str):
            doc     = tomlkit.parse(text)
            proj    = doc.get('project')
            if proj is not None and 'dependencies' in proj:
                del proj['dependencies']
            groups = doc.get('dependency-groups')
            if groups is not None and 'test' in groups:
                del groups['test']
                if not groups:
                    del doc['dependency-groups']
            return doc

        old_specs, new_specs = _dep_specs(old_text), _dep_specs(new_text)
        if any(old_specs.get(n) != new_specs.get(n) for n in old_specs.keys() | new_specs.keys() if n not in names):
            return False
        return _without_deps(old_text) == _without_deps(new_text)

    @classmethod
    def write_forward_pins(cls, path: Path, pins: dict[str, str]) -> dict[str, str]:
        """Apply forward sibling pins to a [project.dependencies] array. Returns {name: old->new}."""
        doc     = cls._load(path)
        deps    = doc['project']['dependencies']
        before  = list(deps)
        after   = cls.forward_pin_edits(before, pins)
        changes = {Requirement(o).name: f'{o!r} -> {n!r}' for o, n in zip(before, after, strict = False) if o != n}
        for i, entry in enumerate(after):
            deps[i] = entry
        cls._dump(path, doc)
        return changes

    @classmethod
    def write_test_group(cls, path: Path, pins: str | list[str]) -> str:
        """Merge `pins` into `[dependency-groups] test` by requirement name; rewrite the group.

        Accepts a single pin string (sibling → core) or a list (core → downstreams). Existing test
        entries for other distribution names are preserved. Returns `old -> new`, or '' when the
        group already holds these pins (the file is left untouched).
        """
        from packaging.requirements import Requirement

        pin_list    = [pins] if isinstance(pins, str) else list(pins)
        doc         = cls._load(path)
        groups      = doc.get('dependency-groups')
        if groups is None:
            groups                      = tomlkit.table()
            doc['dependency-groups']    = groups
        old     = list(groups.get('test', []))
        by_name = {Requirement(p).name: p for p in old}
        for p in pin_list:
            by_name[Requirement(p).name] = p
        new = list(by_name.values())
        if new == old:
            return ''
        arr = tomlkit.array()
        for p in new:
            arr.append(p)
        groups['test'] = arr
        cls._dump(path, doc)
        return f'{old} -> {new!r}'


class InstalledSourceHelpers:
    """Query install source metadata for packages in a project `.venv` via `uv pip show`."""

    def __init__(self, project_root: Path) -> None:
        self.project_root = project_root

    @staticmethod
    def parse_uv_pip_show(stdout: str) -> dict[str, str]:
        """Key/value fields from `uv pip show` stdout (one package block)."""
        info: dict[str, str] = {}
        for line in stdout.splitlines():
            if ': ' in line:
                key, value          = line.split(': ', 1)
                info[key.strip()]   = value.strip()
        return info

    @staticmethod
    def dist_info_direct_url(show: dict[str, str]) -> str:
        """PEP 610 `direct_url.json` body from `{Location}/{Name}-{Version}.dist-info`, or ''."""
        location, name, version = show.get('Location'), show.get('Name'), show.get('Version')
        if not location or not name or not version:
            return ''
        dist_info   = Path(location) / f'{name.replace("-", "_")}-{version}.dist-info'
        direct_url  = dist_info / 'direct_url.json'
        return direct_url.read_text(encoding = 'utf-8') if direct_url.is_file() else ''

    @staticmethod
    def classify_install(
        editable_path: Path | None,
        direct_url_raw: str,
    ) -> tuple[str, Path | None]:
        """Map `uv pip show` + PEP 610 metadata to (kind, path)."""
        if editable_path is not None:
            return 'local', editable_path
        if not direct_url_raw:
            return 'index', None
        return 'other', None

    def venv_python(self) -> Path | None:
        ex = Path(sys.executable)
        py = self.project_root / '.venv' / ('Scripts' if ex.suffix else 'bin') / ex.name
        if not py.is_file():
            raise RuntimeError(f'Cannot find python in .venv: {py}')
        return py

    def pip_show(self, name: str) -> dict[str, str] | None:
        """`uv pip show` for `name` in the project `.venv`; None when not installed."""
        py = self.venv_python()
        if py is None:
            return None
        proc = subprocess.run(
            ['uv', 'pip', 'show', '--python', str(py), name],
            cwd             = self.project_root,
            capture_output  = True,
            text            = True,
            check           = False,
        )
        if proc.returncode != 0 or 'Package(s) not found' in proc.stdout + proc.stderr:
            return None
        return self.parse_uv_pip_show(proc.stdout)

    def installed_source(self, name: str) -> tuple[str | None, Path | None]:
        """(kind, path) of the install in the project `.venv`.

        None=not installed, 'index', 'local'(editable), 'other'(git/direct URL wheel).
        """
        info = self.pip_show(name)
        if info is None:
            return None, None
        editable        = info.get('Editable project location')
        editable_path   = Path(editable) if editable else None
        return self.classify_install(editable_path, self.dist_info_direct_url(info))

    def installed_version(self, name: str) -> str:
        """Installed version of `name` in the project `.venv` (from `uv pip show`)."""
        info = self.pip_show(name)
        if info is None or 'Version' not in info:
            raise RuntimeError(f'{name} is not installed in {self.project_root / ".venv"}')
        return info['Version']


class PyPIHelpers:
    """Query which versions of a distribution are published on PyPI (the JSON simple API)."""

    @staticmethod
    def parse_released_versions(json_text: str) -> set[Version]:
        """Parsed (PEP 440) versions from a PyPI `/pypi/{name}/json` body's `releases` map.

        Unparseable release keys are dropped so a malformed upload never breaks the comparison.
        """
        import json

        data                = json.loads(json_text)
        out: set[Version]   = set()
        for raw in data.get('releases', {}):
            try:
                out.add(Version(raw))
            except InvalidVersion:
                continue
        return out

    @classmethod
    def published_versions(cls, name: str, timeout: float = 10.0) -> set[Version]:
        """Every version of `name` published on PyPI; empty set when the project has none yet.

        A 404 means the project itself is not on the index (nothing published), which is a normal
        first-release state - not an error.
        """
        from urllib import error, request

        url = f'https://pypi.org/pypi/{name}/json'
        try:
            with request.urlopen(url, timeout = timeout) as resp:
                return cls.parse_released_versions(resp.read().decode('utf-8'))
        except error.HTTPError as e:
            if e.code == 404:
                return set()
            raise

    @staticmethod
    def _normalize_project(name: str) -> str:
        import re

        return re.sub(r'[-_.]+', '-', name).lower()

    @staticmethod
    @functools.cache
    def _release_json(name: str, version: str, timeout: float) -> dict:
        """PyPI JSON for `name==version`, cached once it lists files: right after a publish, CDN
        edges disagree, so a later re-fetch can 404 after an earlier one succeeded. Failures
        (`HTTPError`, `LookupError` when no files yet) are not cached, so polling keeps working."""
        import json
        from urllib import request

        with request.urlopen(f'https://pypi.org/pypi/{name}/{version}/json', timeout = timeout) as resp:
            if resp.status != 200:
                raise LookupError(f'{name}=={version}: HTTP {resp.status}')
            data = json.loads(resp.read().decode('utf-8'))
        if not (data.get('urls') or []):
            raise LookupError(f'{name}=={version}: no files listed yet')
        return data

    @classmethod
    def release_exists(cls, name: str, version: str, timeout: float = 10.0) -> bool:
        """True when the exact `name==version` is pip-installable: the JSON API lists files
        **and** the simple index lists the version (pip's resolver uses the simple API; the JSON
        API can briefly lead the CDN after a fresh publish)."""
        import json
        from urllib import error, request

        try:
            cls._release_json(name, version, timeout)
        except LookupError:
            return False
        except error.HTTPError as e:
            if e.code == 404:
                return False
            raise

        simple_name = cls._normalize_project(name)
        # Request the simple page as pip does: the CDN caches its JSON and HTML forms separately, so
        # checking only the HTML one can pass while pip still gets a JSON copy without the new release.
        simple = request.Request(
            f'https://pypi.org/simple/{simple_name}/',
            headers = {
                'Accept': 'application/vnd.pypi.simple.v1+json, application/vnd.pypi.simple.v1+html; q=0.1, text/html; q=0.01',
                'Cache-Control': 'max-age=0',
            },
        )
        try:
            with request.urlopen(simple, timeout = timeout) as resp:
                listing = resp.read().decode('utf-8', errors = 'replace')
                if resp.headers.get_content_type() == 'application/vnd.pypi.simple.v1+json':
                    listing = '\n'.join(f['filename'] for f in json.loads(listing)['files'])
        except error.HTTPError as e:
            if e.code == 404:
                return False
            raise
        # Filenames use underscores; accept either spelling in the listing.
        needle  = f'{simple_name.replace("-", "_")}-{version}'
        alt     = f'{simple_name}-{version}'
        return needle in listing or alt in listing

    @staticmethod
    def pip_finds_release(name: str, version: str, timeout: float = 60.0) -> bool:
        """True when this interpreter's pip lists `name==version`. The simple page also varies on
        `Accept-Encoding`, so `release_exists` (urllib: identity) can read a fresh CDN copy while pip
        (gzip) still gets a stale one, for up to its 10-minute max-age."""
        cmd = [sys.executable, '-m', 'pip', 'index', 'versions', name]
        cmd += ['--pre', '--ignore-requires-python', '--no-cache-dir', '--disable-pip-version-check']
        try:
            out = subprocess.run(cmd, capture_output = True, text = True, timeout = timeout, check = False).stdout
        except subprocess.TimeoutExpired:
            return False
        #-- `--json` is pip>=25.1; this line's format is stable since pip 21.2
        for line in out.splitlines():
            if line.startswith('Available versions:'):
                return Version(version) in {Version(v.strip()) for v in line.split(':', 1)[1].split(',')}
        return False

    @classmethod
    def release_requires_dist(cls, name: str, version: str, timeout: float = 10.0) -> list[str]:
        """`Requires-Dist` entries for an already-published `name==version`."""
        data = cls._release_json(name, version, timeout)
        return list(data.get('info', {}).get('requires_dist') or [])

    @classmethod
    def exact_pins(cls, name: str, version: str, candidates: set[str], timeout: float = 10.0) -> dict[str, str]:
        """{candidate: pinned version} for each of `candidates` carrying an exact `==` in the
        published `name==version`'s `Requires-Dist` - the PyPI-side counterpart of
        `PyProjectHelpers.exact_pins_from_text`, which reads the same shape of pin from a local
        pyproject.toml instead of an already-published release's metadata."""
        out: dict[str, str] = {}
        for req_str in cls.release_requires_dist(name, version, timeout = timeout):
            try:
                req = Requirement(req_str.split(';', 1)[0].strip())
            except Exception:  # noqa: BLE001, S112 - a malformed Requires-Dist entry is skipped, not fatal
                continue
            if req.name in candidates:
                exact = [s.version for s in req.specifier if s.operator == '==']
                if exact:
                    out[req.name] = exact[0]
        return out

    @classmethod
    def wait_for_release(
        cls,
        name: str,
        version: str,
        deadline: float,
        poll: float,
        *,
        quick_poll: float = 10.0,
        quick_poll_window: float = 60.0,
        pip: bool = False,
    ) -> bool:
        """Poll until `name==version` is pip-installable, or `deadline` (a `time.monotonic()`
        value) passes. With `pip`, also until this interpreter's pip lists it (`pip_finds_release`).

        Checks quickly at first (every `quick_poll` seconds, for `quick_poll_window` seconds)
        rather than immediately settling into the full `poll` interval: a release that's *about*
        to appear (e.g. right after `uv publish`/a wheel-build workflow's own upload step, which
        is exactly when this is called) typically finishes propagating to the simple index within
        seconds, not a full 90s-scale interval - only backs off to `poll` once that quick window
        has passed, to avoid hammering PyPI over what can be a much longer remaining wait (a
        compiled sibling's multi-platform wheel build can run tens of minutes behind a pure-Python
        package's near-instant publish).
        """
        import time

        start = time.monotonic()
        while True:
            status = 'not yet available'
            if cls.release_exists(name, version):
                if not pip or cls.pip_finds_release(name, version):
                    print(f'{name}=={version} available on PyPI', flush = True)
                    return True
                status = 'on PyPI but not yet listed to pip'
            if time.monotonic() >= deadline:
                print(f'timed out waiting for {name}=={version} on PyPI ({status})', file = sys.stderr)
                return False
            interval = quick_poll if time.monotonic() - start < quick_poll_window else poll
            print(f'{name}=={version} {status}; retrying in {interval:g}s...', file = sys.stderr)
            time.sleep(interval)


class GhUnavailableError(RuntimeError):
    """`gh` (GitHub CLI) is missing or its API call failed - workflow state can't be resolved."""


class GitHubHelpers:
    """Resolve the GitHub Actions run that a pushed tag triggered, via the `gh` CLI.

    `gh` is used (rather than raw HTTP) so the caller's existing auth covers private repos; its
    absence degrades to `GhUnavailable` rather than failing the whole status report.
    """

    @staticmethod
    def parse_remote_slug(url: str) -> str:
        """`owner/repo` from a git remote URL (scp-like `git@host:o/r.git`, https, or ssh://)."""
        url = url.strip().removesuffix('.git')
        if url.startswith('git@') or (':' in url and '://' not in url):
            # scp-like syntax: git@github.com:owner/repo
            url = url.split(':', 1)[1]
        else:
            # https://github.com/owner/repo or ssh://git@github.com/owner/repo
            url = url.split('://', 1)[-1]
            url = url.split('/', 1)[1] if '/' in url else url
        return '/'.join(url.strip('/').split('/')[-2:])

    @classmethod
    def remote_slug(cls, repo: Path) -> str:
        return cls.parse_remote_slug(GitHelpers.git(repo, 'remote', 'get-url', 'origin'))

    @staticmethod
    def select_run_for_tag(runs: list[dict], tag: str) -> dict | None:
        """The most recent push-triggered run whose ref is `tag` (tags surface as `head_branch`)."""
        matching = [r for r in runs if r.get('head_branch') == tag]
        return max(matching, key = lambda r: r.get('created_at', '')) if matching else None

    @staticmethod
    def run_state(run: dict | None) -> str:
        """Human-readable state: a completed run's conclusion, else its in-flight status."""
        if run is None:
            return 'no workflow run found'
        if run.get('status') == 'completed':
            return run.get('conclusion') or 'completed'
        return run.get('status') or 'unknown'

    @classmethod
    def publish_workflow_state(
        cls,
        runs: list[dict],
        trigger: str,
        *,
        release_on_origin: bool,
        trigger_on_origin: bool,
    ) -> tuple[str, str]:
        """Workflow state for a pending release, or why CI was never triggered.

        Publish CI listens on `origin` for the `pre/` / `prod/` trigger tag — a local-only promote
        (`--no-push`) never fires it.
        """
        if not release_on_origin:
            return 'not pushed to origin', ''
        if not trigger_on_origin:
            return 'publish trigger not on origin (re-run with --publish-only)', ''
        run = cls.select_run_for_tag(runs, trigger)
        return cls.run_state(run), run.get('html_url', '') if run else ''

    @classmethod
    def push_runs(cls, slug: str) -> list[dict]:
        """The 100 most recent push-event workflow runs for `slug` (newest first).

        Raises `GhUnavailableError` when `gh` is not installed or the API call fails.
        """
        import json

        try:
            proc = subprocess.run(
                ['gh', 'api', f'repos/{slug}/actions/runs?event=push&per_page=100', '--jq', '.workflow_runs'],
                capture_output  = True,
                text            = True,
                check           = False,
            )
        except FileNotFoundError as e:
            raise GhUnavailableError('gh (GitHub CLI) is not installed') from e
        if proc.returncode != 0:
            raise GhUnavailableError(proc.stderr.strip() or f'gh api failed for {slug}')
        return json.loads(proc.stdout or '[]')
