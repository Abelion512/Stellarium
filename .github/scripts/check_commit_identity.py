"""Reject commits that carry a GitHub identity we cannot verify.

GitHub links a commit to an account by its email, and a noreply address encodes
the account id: <id>+<login>@users.noreply.github.com. The id is what decides the
link, so a right-looking login with someone else's id still credits the wrong
account. Commit 4dc5719 reads "Abelion512 <212958100+Abelion512@...>", and
212958100 is SaulRamos07, which is why that account showed up as an author of
this repo. Check the pair, never the id or the login alone.

Every author, committer and Co-authored-by trailer in the range must be either a
non-noreply address or a (id, login) pair from ALLOWED. An unknown pair fails on
purpose: it means an identity nobody has verified yet.

Trailers are read on single-parent commits only. A merge commit's message is
written by whoever merged, and when GitHub merges a branch it copies the
Co-authored-by trailers of the merged commits into it, so a merge can quote an
address its own author never chose. The commit that trailer belongs to is
checked where it lives.
"""
import os
import re
import subprocess
import sys

NOREPLY = re.compile(
    r'^(?:(?P<id>\d+)\+)?(?P<login>[^@+]+)@users\.noreply\.github\.com$', re.IGNORECASE)
CO_AUTHOR = re.compile(
    r'^[ \t]*co-authored-by:[^<]*<(?P<email>[^>]+)>[ \t]*$', re.IGNORECASE | re.MULTILINE)

# Each id and login read from https://api.github.com/users/<login> on 2026-12-13.
ALLOWED = {
    (206803862, 'abelion512'): 'Abelion512',
    (357614755, 'belbelion'): 'belbelion',
    (353707643, 'stronsium[bot]'): 'stronsium[bot]',
    (240665456, 'kilo-code-bot[bot]'): 'kilo-code-bot[bot]',
    (280893899, 'kiloconnect[bot]'): 'kiloconnect[bot]',
    (49699333, 'dependabot[bot]'): 'dependabot[bot]',
    (41898282, 'github-actions[bot]'): 'github-actions[bot]',
}
FIX = ("fix: use the identity of a verified account (git config user.email "
       "'<id>+<login>@users.noreply.github.com' with both values from `gh api user`), "
       "or drop the hand-written Co-authored-by trailer")


def identity_problem(email):
    """Return why this address is not a verified identity, or None when it is fine."""
    match = NOREPLY.fullmatch(email.strip())
    if match is None:
        return None  # not a GitHub noreply address, so not this check's business
    shown = match.group('login')
    login = shown.casefold()
    account_id = match.group('id')
    if account_id is None:
        if any(allowed_login == login for _, allowed_login in ALLOWED):
            return None
        return 'noreply login {0!r} is not a verified identity'.format(shown)
    if (int(account_id), login) in ALLOWED:
        return None
    known = {allowed_login: str(allowed_id) for allowed_id, allowed_login in ALLOWED}
    if login in known:
        return ('address pairs account id {0} with login {1!r}, but {1!r} is account id {2}'
                .format(account_id, shown, known[login]))
    return 'account id {0} with login {1!r} is not a verified identity'.format(account_id, shown)


REVISION = re.compile(r'^(?:[0-9a-f]{4,40}|HEAD)(?:\^\d?|~\d{1,3})?$', re.IGNORECASE)


def checked_spec(spec):
    """The range, or a refusal: a revision is a sha or HEAD, never an option.

    The spec reaches git as an argument, so a value that starts with a dash could
    be read as one of git's own flags. Accepting only shas and HEAD, and closing
    the revision list with ``--``, keeps it a revision.
    """
    parts = spec.split('..')
    if len(parts) > 2 or not all(REVISION.fullmatch(part) for part in parts):
        raise SystemExit('not a commit or a range of commits: {0!r}'.format(spec))
    return spec


def commits(spec):
    """Yield (sha, parents, author email, committer email, message) for a range."""
    # The range goes in on stdin, so it is never one of git's arguments and cannot be
    # read as a flag whatever it contains.
    result = subprocess.run(['git', 'log', '--format=%H%x1f%P%x1f%ae%x1f%ce%x1f%B%x1e',
                             '--stdin', '--'],
                            input=checked_spec(spec), capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise SystemExit('cannot read commits for {0!r}: {1}'
                         .format(spec, result.stderr.strip()))
    for record in result.stdout.split('\x1e'):
        if not record.strip():
            continue
        sha, parents, author, committer, message = record.split('\x1f', 4)
        yield (sha.strip(), parents.split(), author.strip(), committer.strip(), message)


def violations(history):
    for sha, parents, author, committer, message in history:
        for role, email in (('author', author), ('committer', committer)):
            problem = identity_problem(email)
            if problem:
                yield sha, role, email, problem
        if len(parents) > 1:
            continue
        for trailer in CO_AUTHOR.finditer(message):
            email = trailer.group('email')
            problem = identity_problem(email)
            if problem:
                yield sha, 'Co-authored-by', email, problem


def main(argv):
    spec = argv[1] if len(argv) > 1 else None
    if spec is None:
        base = os.environ.get('PR_BASE_SHA', '').strip()
        head = os.environ.get('PR_HEAD_SHA', '').strip() or 'HEAD'
        spec = '{0}..{1}'.format(base, head) if base else head
    found = list(violations(commits(spec)))
    for sha, role, email, problem in found:
        print('{0} {1} {2}: {3}. {4}'.format(sha[:12], role, email, problem, FIX))
    if found:
        print('{0} unverified commit identit{1} in {2}.'
              .format(len(found), 'y' if len(found) == 1 else 'ies', spec))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
