import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / '.github/scripts/check_commit_identity.py'
WORKFLOW = ROOT / '.github/workflows/pr-body-check.yml'

sys.path.insert(0, str(SCRIPT.parent))
from check_commit_identity import checked_spec  # noqa: E402  (needs the path above)

# 4dc5719 on main, the commit that credited SaulRamos07: author is our own
# address, and only the hand-written trailer carries the foreign account id.
FIXTURE_MESSAGE = """docs(aero): fix pre-rename wording in aero source header (keep Intelligent UI name) (#75)

* docs(aero): drop legacy Intelligence UI name from source header

check_change_coverage requires a test change in the same diff for any
plugins/aero/**.js change; the no-doc-needed label waives only docs.

---------

Co-authored-by: Abelion512 <212958100+Abelion512@users.noreply.github.com>
"""


def git(repo, *args, env=None):
    merged = dict(os.environ)
    merged.update(env or {})
    return subprocess.run(['git', '-C', str(repo)] + list(args),
                          capture_output=True, text=True, env=merged, check=True)


def make_repo(tmp):
    repo = Path(tmp)
    git(repo, 'init', '-q', '-b', 'main')
    git(repo, 'config', 'user.name', 'fixture')
    git(repo, 'config', 'user.email', 'fixture@example.invalid')
    return repo


def commit(repo, message, author, committer=('GitHub', 'noreply@github.com'), path='file.txt'):
    (repo / path).write_text(message)
    git(repo, 'add', path)
    git(repo, 'commit', '-q', '-m', message,
        env={'GIT_AUTHOR_NAME': author[0], 'GIT_AUTHOR_EMAIL': author[1],
             'GIT_COMMITTER_NAME': committer[0], 'GIT_COMMITTER_EMAIL': committer[1]})


def run(repo, spec='HEAD'):
    return subprocess.run([sys.executable, str(SCRIPT), spec],
                          capture_output=True, text=True, cwd=str(repo), check=False)


def one_commit(message, author, committer=('GitHub', 'noreply@github.com')):
    tmp = tempfile.TemporaryDirectory()
    repo = make_repo(tmp.name)
    commit(repo, message, author, committer)
    return tmp, repo, run(repo)


class CommitIdentityTest(unittest.TestCase):
    def test_the_saulramos_commit_fails(self):
        tmp, _, result = one_commit(
            FIXTURE_MESSAGE, ('Abelion512', 'agen.salva@gmail.com'))
        with tmp:
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn('Co-authored-by', result.stdout)
            self.assertIn('212958100+Abelion512@users.noreply.github.com', result.stdout)
            self.assertIn("pairs account id 212958100 with login 'Abelion512'", result.stdout)
            self.assertIn("'Abelion512' is account id 206803862", result.stdout)
            self.assertIn('fix:', result.stdout)
            self.assertIn('unverified commit identity', result.stdout)

    def test_verified_trailer_passes(self):
        message = FIXTURE_MESSAGE.replace('212958100', '206803862')
        tmp, _, result = one_commit(message, ('Abelion512', 'agen.salva@gmail.com'))
        with tmp:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_unknown_noreply_account_fails(self):
        tmp, _, result = one_commit(
            'feat: something\n', ('someone', '999999999+someone@users.noreply.github.com'))
        with tmp:
            self.assertEqual(result.returncode, 1)
            self.assertIn('not a verified identity', result.stdout)

    def test_id_and_login_must_match(self):
        tmp, _, result = one_commit(
            'feat: something\n', ('belbelion', '212958100+belbelion@users.noreply.github.com'))
        with tmp:
            self.assertEqual(result.returncode, 1)
            self.assertIn("but 'belbelion' is account id 357614755", result.stdout)

    def test_committer_is_checked_too(self):
        tmp, _, result = one_commit(
            'feat: something\n', ('Abelion512', 'agen.salva@gmail.com'),
            ('Abelion512', '212958100+Abelion512@users.noreply.github.com'))
        with tmp:
            self.assertEqual(result.returncode, 1)
            self.assertIn('committer', result.stdout)

    def test_verified_bots_and_login_only_form_pass(self):
        for author, committer in (
                (('dependabot[bot]', '49699333+dependabot[bot]@users.noreply.github.com'),
                 ('GitHub', 'noreply@github.com')),
                (('Abelion512', 'Abelion512@users.noreply.github.com'),
                 ('Abelion512', 'abelion512@users.noreply.github.com')),
                (('stronsium[bot]', '353707643+stronsium[bot]@users.noreply.github.com'),
                 ('github-actions[bot]', '41898282+github-actions[bot]@users.noreply.github.com')),
                (('kiloconnect[bot]', '280893899+kiloconnect[bot]@users.noreply.github.com'),
                 ('GitHub', 'noreply@github.com'))):
            with self.subTest(author=author):
                tmp, _, result = one_commit('chore: bump\n', author, committer)
                with tmp:
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_merge_commit_quoting_a_bad_trailer_passes(self):
        tmp = tempfile.TemporaryDirectory()
        with tmp:
            repo = make_repo(tmp.name)
            commit(repo, 'feat: base\n', ('Abelion512', 'agen.salva@gmail.com'))
            git(repo, 'checkout', '-q', '-b', 'side')
            commit(repo, 'feat: side\n', ('Abelion512', 'agen.salva@gmail.com'), path='side.txt')
            git(repo, 'checkout', '-q', 'main')
            commit(repo, 'feat: main\n', ('Abelion512', 'agen.salva@gmail.com'), path='main.txt')
            # What GitHub writes when it merges a branch: the merged commits'
            # co-author trailers are copied into the merge message.
            git(repo, 'merge', '-q', '--no-ff', 'side', '-m',
                'Merge branch side\n\n' + FIXTURE_MESSAGE.strip().splitlines()[-1])
            result = run(repo, 'HEAD^..HEAD')
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            # The same trailer on a single-parent commit still fails.
            commit(repo, FIXTURE_MESSAGE, ('Abelion512', 'agen.salva@gmail.com'), path='bad.txt')
            bad = run(repo, 'HEAD^..HEAD')
            self.assertEqual(bad.returncode, 1)
            self.assertIn('Co-authored-by', bad.stdout)

    def test_plain_addresses_are_out_of_scope(self):
        tmp, _, result = one_commit(
            'feat: initial release\n', ('Abelion (via Abelink)', 'abelion@example.com'),
            ('Abelion (via Abelink)', 'abelion@example.com'))
        with tmp:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_workflow_wires_the_check(self):
        workflow = WORKFLOW.read_text()
        self.assertIn('fetch-depth: 0', workflow)
        self.assertIn('PR_BASE_SHA: ${{ github.event.pull_request.base.sha }}', workflow)
        self.assertIn('PR_HEAD_SHA: ${{ github.event.pull_request.head.sha }}', workflow)
        self.assertIn('run: python .github/scripts/check_commit_identity.py', workflow)
        self.assertIn('-p test_commit_identity.py', workflow)


def has_commit(sha):
    probe = subprocess.run(['git', '-C', str(ROOT), 'cat-file', '-e', sha + '^{commit}'],
                           capture_output=True, check=False)
    return probe.returncode == 0


class RealHistoryTest(unittest.TestCase):
    """The same fixtures, read from this repository's own history when it is present."""

    @unittest.skipUnless(has_commit('4dc5719'),
                         'history not fetched (needs fetch-depth: 0)')
    def test_4dc5719_is_red(self):
        result = run(ROOT, '4dc5719^..4dc5719')
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('212958100+Abelion512@users.noreply.github.com', result.stdout)

    @unittest.skipUnless(has_commit('8706d93'),
                         'history not fetched (needs fetch-depth: 0)')
    def test_a_clean_commit_is_green(self):
        result = run(ROOT, '8706d93^..8706d93')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()


class SpecRefusalTest(unittest.TestCase):
    """A revision is a sha or HEAD; anything else is refused, never handed to git."""

    def test_option_shaped_spec_is_refused(self):
        repo = tempfile.TemporaryDirectory()
        try:
            result = run(repo.name, '--output=/tmp/x')
        finally:
            repo.cleanup()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('not a commit or a range of commits', result.stdout + result.stderr)

    def test_path_shaped_spec_is_refused(self):
        repo = tempfile.TemporaryDirectory()
        try:
            result = run(repo.name, 'HEAD:../../etc')
        finally:
            repo.cleanup()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('not a commit or a range of commits', result.stdout + result.stderr)

    def test_head_and_a_short_sha_are_accepted(self):
        self.assertEqual(checked_spec('HEAD'), 'HEAD')
        self.assertEqual(checked_spec('4dc5719..4dc5719'), '4dc5719..4dc5719')
