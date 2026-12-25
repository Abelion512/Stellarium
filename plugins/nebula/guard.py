"""Session-local text privacy guard. No network, disk mapping, or credential verification.

Native prefix rules are consumed from Hermes at runtime (MIT). Field-name detection
builds on this plugin's existing rules. A match is a risk signal, not format validation.
"""
from __future__ import annotations
# Shared credential helpers are internal to this plugin, not a public API.
# pylint: disable=protected-access
import bisect
import json
import math
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import unquote
from . import _credentials as cred
from . import review_queue

TOKEN = re.compile(r'<HG:[0-9a-f]{24}:[0-9a-f]{24}>')
EMAIL = re.compile(r'(?<![\w.+-])[\w.+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){1,8}')
PHONE = re.compile(r'(?<![\w\d])(?:\+62|62|08)[\d -]{7,16}\d(?!\d)')
NUMBER = re.compile(r'(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)')
# Bare runs are often amounts/ids; gate them on checksum, context or NIK
# structure. Labeled values still mask via the field_name/pii_label paths.
_NUMBER_CONTEXT = ('nik', 'ktp', 'npwp', 'kartu', 'card', 'rekening', 'account',
                   'iban', 'passport', 'paspor', 'telepon', 'phone', 'norek',
                   'nasabah', 'tabungan', 'giro', 'handphone', 'nomor hp', 'no hp', 'whatsapp')


def _luhn(digits):
    total = 0
    for index, char in enumerate(reversed(digits)):
        digit = int(char)
        if index % 2:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return bool(digits) and total % 10 == 0


def _number_sensitive(text, start, end):
    digits = ''.join(char for char in text[start:end] if char.isdigit())
    if not 12 <= len(digits) <= 19:
        return False
    window = (text[max(0, start - 48):start] + ' ' + text[end:end + 24]).lower()
    if any(word in window for word in _NUMBER_CONTEXT):
        return True
    if _luhn(digits):
        return True
    return (len(digits) == 16 and digits[:2] != '00'
            and (1 <= int(digits[6:8]) <= 31 or 41 <= int(digits[6:8]) <= 71)
            and 1 <= int(digits[8:10]) <= 12)


PATH = re.compile(r'(?<![\w:/])(?:/(?!/)[A-Za-z0-9_.-]+/|~/|[A-Za-z]:\\)[^\s"\'<>;,\]\[(){}]+')
URL = re.compile(r'\b[a-z][a-z0-9+.-]{0,31}://[^\s<>"\']+',re.I)
PEM = re.compile(r'-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----[\s\S]*?(?:-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----|\Z)')
LABEL = re.compile(r'(?i)\b(?:username|user_name|email|phone|address|alamat|nik|ktp|npwp)\b')
_PATH_ARG_KEYS = ('path', 'file_path', 'workdir', 'cwd', 'directory', 'dir')


def _work_roots():
    """Directories a session works in, as absolute paths. Seeded with the process working
    directory and extended by every directory a tool call names (``_learn_roots``): a path under
    one of them is work material the model must be able to read, a path outside them is not."""
    try:
        cwd = os.path.abspath(os.getcwd())
    except OSError:
        return set()
    # A root of "/" would make every path a work path; that is a host misconfiguration, not a
    # reason to stop masking paths at all.
    return {cwd} if cwd != os.sep else set()


def _normalize_root(value):
    """A root that can bound a path comparison, or None when it cannot.

    ``/`` keeps its separator under ``rstrip(os.sep)`` as an empty string, and
    ``startswith("" + os.sep)`` is true for every absolute path: one tool call naming the
    filesystem root would otherwise stop masking paths for the rest of the session. Symlinks are
    resolved first, so a root that points out of itself cannot widen the comparison either."""
    try:
        root = os.path.realpath(os.path.abspath(value))
    except OSError:
        return None
    root = root.rstrip(os.sep)
    return root or None


_MAX_ROOTS = 32
# How many recent record ids a session keeps for rollback; the test shrinks it.
RECORD_WINDOW = 1024


def _remember_root(s, root):
    """Record one work root, keeping the set bounded to the directories the session uses now.

    Every path a call named used to stay a root for the life of the session: 200 calls left 401
    entries, and each one widened what the model could read for the rest of the run. The set now
    holds the most recent ``_MAX_ROOTS`` roots and drops the oldest, so it describes the session's
    current work rather than every path that ever passed through it. The directories the session
    started with are never evicted."""
    order = s.root_order
    if not order:
        order.extend(sorted(s.roots))
    if root in s.roots:
        if root in order:
            order.remove(root)
        order.append(root)
        return
    seed = _work_roots()
    s.roots.add(root)
    order.append(root)
    while len(s.roots) > _MAX_ROOTS and order:
        oldest = order.pop(0)
        if oldest in seed:
            continue
        s.roots.discard(oldest)


def _learn_roots(s, args):
    """Record the directories one tool call names, in a path slot or inside a shell command. The
    model has already been pointed at them, so masking their paths back at it only blocks the
    work it was asked to do (and re-masking a command it already ran makes it look unresolved)."""
    named = [args[key] for key in _PATH_ARG_KEYS if isinstance(args.get(key), str)]
    command = args.get('command')
    if isinstance(command, str):
        named += [match[0] for match in PATH.finditer(command)]
    for value in named:
        if not value.startswith('/'):
            continue
        # The path the call named, and nothing else. Recording its parent made one named file
        # expose every sibling in its directory; a named directory still covers its contents
        # because the prefix check below matches paths under a root.
        root = _normalize_root(value)
        if root is not None:
            _remember_root(s, root)


def _visible_path(path, roots):
    """True when *path* is a work path: absolute and under one of the session's roots. A
    ``~``-relative, Windows or rootless path is never visible, so it stays masked. Both sides are
    resolved through symlinks: a link inside a work root that points out of it is not work
    material, and a root that normalizes to nothing bounds nothing."""
    if not roots or path.startswith('~') or re.match(r'[A-Za-z]:[\\/]', path):
        return False
    try:
        target = os.path.realpath(os.path.abspath(path))
    except OSError:
        return False
    for root in roots:
        root = _normalize_root(root)
        if root is None:
            continue
        if target == root or target.startswith(root + os.sep):
            return True
    return False


def _looks_like_file(segment):
    """A final path segment that carries a plausible extension: ``plan.txt``, not ``My`` or ``v1``."""
    if '.' not in segment:
        return False
    ext = segment.rsplit('.', 1)[1]
    return 2 <= len(ext) <= 5 and ext.isalnum()


def _path_end(text, end):
    """End of the span a path match ending at *end* covers: the match plus the continuation that
    still reads as part of the same path (``My Documents/plan.txt``), so a path with spaces stays
    whole. A span that already ends at a file stops there, and a URL after a path is never part of
    it, so ``and/or``, ``12/13`` and ``https://...`` stay with the model."""
    stop = text.find('\n', end)
    stop = len(text) if stop < 0 else stop
    last, pos = end, end
    while True:
        space = pos
        while space < stop and text[space] in ' \t':
            space += 1
        token_end = space
        while token_end < stop and text[token_end] not in ' \t':
            token_end += 1
        if token_end == space:
            return last
        token = text[space:token_end]
        if URL.match(token):
            return last
        if _looks_like_file(text[:pos].rsplit('/', 1)[-1]):
            return last
        if _looks_like_file(token) or token.endswith('/') or token.startswith(('./', '../')) or (('/' in token or '\\' in token) and not re.fullmatch(r'[a-z]+[/\\][a-z]+', token)):
            last = pos = token_end
            continue
        return last


CLI_AUTH = re.compile(r'(?i)\b(curl|mysql)\b')
CLI_FLAG = re.compile(r'-[up]')


def _flag_value(body, at, flag):
    """The value one flag carries, or None when this position does not carry one.

    Every position after the command word is tried, so an earlier token that only
    looks like the flag (``-u2``, ``-url``) cannot hide the real one later on the
    line. curl also accepts ``-uuser:pass`` with no space; that attached form counts
    only when it reads as a credential, never for a bare word.
    """
    start = at + len(flag)
    attached = False
    if start < len(body) and body[start].isspace():
        while start < len(body) and body[start].isspace():
            start += 1
    elif flag == '-u':
        attached = True
    end = start
    while end < len(body) and not body[end].isspace():
        end += 1
    if end <= start:
        return None
    token = body[start:end]
    if attached and ':' not in token and '@' not in token:
        return None
    return start, end


def _cli_auth_spans(text):
    """Where a ``curl -u`` / ``mysql -p`` value sits, found without a backtracking regex.

    The pattern this replaces put two lazy runs on the same line, which backtracks
    super-linearly on a line of repeated words. This walks each line once, keeps the
    flag positions in sorted lists and looks each one up with a binary search, so the
    work stays linear in the length of the text.

    The rule is the one the pattern had: the command word, whitespace, the flag
    somewhere later on the same line, then its value. curl takes its value after a
    space; mysql's password flag takes the value with no space at all.
    """
    for line in re.finditer(r'[^\n]+', text):
        body = line.group(0)
        positions = {'-u': [], '-p': []}
        for flag in CLI_FLAG.finditer(body):
            positions[flag.group(0).lower()].append(flag.start())
        if not positions['-u'] and not positions['-p']:
            continue
        for match in CLI_AUTH.finditer(body):
            head = match.end()
            if head >= len(body) or not body[head].isspace():
                continue
            want = '-u' if match.group(1).lower() == 'curl' else '-p'
            where = positions[want]
            for index in range(bisect.bisect_left(where, head), len(where)):
                found = _flag_value(body, where[index], want)
                if found is None:
                    continue
                yield line.start() + found[0], line.start() + found[1]
                break


STRUCTURE = frozenset({'role','type','id','name','model','tool_call_id','call_id','mime_type','media_type','tool_choice','finish_reason','continuationToken'})
VALUE_KEYS = {'default','example','examples','const','value'}
AUTH_KEYS = frozenset({'authorization', 'proxy-authorization'})
MARKER = '[GUARD_WITHHELD]'
JWT_MATERIAL = re.compile(r'\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]+)?')
COOKIE_HEADER = re.compile(r'(?im)^(?:Cookie|Set-Cookie)\s*:\s*[^\r\n]*[^\s=;]+=[^\s;]+')
HEAD = re.compile(
    r'(?P<name>[A-Za-z][A-Za-z0-9_.%\-/]{1,100}(?:[ \t]+[A-Za-z][A-Za-z0-9_.%\-/]{1,100}){0,2})'
    r'(?P<sep>["\']?[*`]{0,3}\??[ \t]*(?:[:=]|%3[DdAa]|\t|：|＝)[ \t]*)'
)
SESSION_ASSIGN = re.compile(r'(?i)\b(?:JSESSIONID|sessionid)\s*=\s*[^\s]+')
# Zero-width and bidirectional formatting characters can make a sensitive field
# visually match while evading an ASCII classifier. If one occurs inside a
# sensitive assignment/name, fail closed rather than attempt index-unsafe repair.
INVISIBLE_FORMAT = re.compile(r'[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]')
OBFUSCATED_ASSIGN_HEAD = re.compile(
    r'(?P<name>[A-Za-z][A-Za-z0-9_.%\-]{1,100})[ \t]*(?:[:=]|%3[DdAa])[ \t]*'
)


def _invisible_sensitive_name(name):
    if not INVISIBLE_FORMAT.search(name):
        return False
    normalized = INVISIBLE_FORMAT.sub('', name)
    normalized = unquote(unquote(normalized))
    return bool(cred.classify_field(normalized) or normalized.lower() in AUTH_KEYS or LABEL.fullmatch(normalized))


def _has_obfuscated_sensitive_assignment(text):
    if not INVISIBLE_FORMAT.search(text):
        return False
    normalized = INVISIBLE_FORMAT.sub('', text)
    for match in OBFUSCATED_ASSIGN_HEAD.finditer(normalized):
        name = unquote(unquote(match['name']))
        if cred.classify_field(name) or name.lower() in AUTH_KEYS or LABEL.fullmatch(name):
            return True
    return False


@dataclass(repr=False)
class Entry:
    value: str
    kind: str

@dataclass(repr=False)
class Session:
    nonce: str = field(default_factory=lambda: secrets.token_hex(12))
    entries: dict = field(default_factory=dict)
    reverse: dict = field(default_factory=dict)
    touched: float = field(default_factory=time.monotonic)
    size: int = 0
    roots: set = field(default_factory=_work_roots)
    root_order: list = field(default_factory=list)
    # (sequence, record id) for the review records this session wrote, newest last, so a
    # rolled-back request can take its own candidates off disk again.
    recent: list = field(default_factory=list)
    recent_seq: int = 0

class Guard:
    """Bounded memory only. Expiry loses restoration, never forwards a forgotten map."""
    def __init__(self, max_sessions=64, max_entries=4096, max_bytes=2_000_000, ttl=3600):
        values=(max_sessions,max_entries,max_bytes)
        if any(type(v) is not int or v <= 0 for v in values):
            raise ValueError('capacity limits must be positive integers')
        if type(ttl) not in (int,float) or not math.isfinite(ttl) or ttl <= 0:
            raise ValueError('ttl must be positive and finite')
        self.sessions = {}
        self.lock = threading.RLock()
        self.limits = max_sessions,max_entries,max_bytes,ttl
        # Set by request()/required_policy() before walk(); a safe zero until then.
        self.remaining = 0

    def session(self, sid):
        if not isinstance(sid,str) or not sid:
            raise ValueError('session identity required')
        now=time.monotonic()
        for key,s in list(self.sessions.items()):
            if now-s.touched > self.limits[3]:
                self.sessions.pop(key,None)
                # The end hook never runs for an evicted session, so its candidates go here.
                review_queue.purge_session(s.nonce)
        if sid not in self.sessions:
            if len(self.sessions)>=self.limits[0]: raise ValueError('session capacity')
            self.sessions[sid]=Session()
        s=self.sessions[sid]; s.touched=now
        return s

    def remember(self,s,value,kind):
        key=value
        if key in s.reverse:
            token=s.reverse[key]
            if kind=='SECRET':s.entries[token].kind='SECRET'
            return token
        size=len(value.encode('utf-8'))
        if len(s.entries)>=self.limits[1] or s.size+size>self.limits[2]:
            return MARKER
        token=f'<HG:{s.nonce}:{secrets.token_hex(12)}>'
        while token in s.entries: token=f'<HG:{s.nonce}:{secrets.token_hex(12)}>'
        s.entries[token]=Entry(value,kind);s.reverse[key]=token;s.size+=size
        return token

    @staticmethod
    def _snapshot_session(s):
        return ({t:Entry(e.value,e.kind) for t,e in s.entries.items()},dict(s.reverse),s.size,
                list(s.recent),s.recent_seq)

    @staticmethod
    def _restore_session(s,snap):
        entries,reverse,size,recent,seq=snap
        # A rolled-back request must not leave its candidates on disk either. The window is
        # bounded, so when it no longer reaches back to the snapshot the whole session's
        # rows go: over-purging this session is safe, leaving them behind is not.
        if s.recent and s.recent[0][0] > seq + 1:
            review_queue.purge_session(s.nonce)
        else:
            for recorded,record_id in s.recent:
                if recorded > seq and review_queue.purge(record_id) < 0:
                    # The rewrite failed and the row is still on disk. Defer that one id,
                    # not the session: the rows staged before the snapshot stay.
                    review_queue.defer_record(record_id)
        s.entries,s.reverse,s.size=entries,reverse,size
        s.recent,s.recent_seq=list(recent),seq

    def spans(self,text,s=None):
        if len(text)>131_072:return [(0,len(text),'SECRET','oversize_text')]
        spans=[]
        # Every detection carries the rule that produced it: the reviewer sees why a value was
        # masked, and a merged span keeps the rule of the detection that opened it.
        def add(a,b,kind,rule):
            if a<b: spans.append((a,b,kind,rule))
        for pat,rule in ((cred.TOKEN_SHAPES,'token_shape'),(cred.TELEGRAM_TOKEN,'telegram_token'),
                         (cred.DISCORD_TOKEN,'discord_token'),(PEM,'pem_private_key')):
            for m in pat.finditer(text): add(*m.span(),'SECRET',rule)
        # Hermes' native fixed-prefix detector: complete span, never its partial display mask.
        # A host that renames the symbol or changes its type degrades to local patterns only.
        try:
            from agent.redact import _PREFIX_RE
            for m in _PREFIX_RE.finditer(text): add(*m.span(),'SECRET','native_prefix')
        except (ImportError, AttributeError): pass
        for m in re.finditer(r'--(?P<name>[A-Za-z][A-Za-z0-9_.%\-]{1,100})[ =](?P<value>"[^"\n]*"|\'[^\'\n]*\'|[^\s"\',;&<>{}\[\]()]+)',text):
            name=unquote(unquote(m["name"].lstrip("-")))
            if cred.classify_field(name) or name.lower() in AUTH_KEYS or LABEL.fullmatch(name):
                a,b=m.span("value");v=m["value"]
                if v[:1] in ("\"", "'"):a+=1;b-=1
                add(a,b,"SECRET",'cli_flag')
        # Match only field heads first. Greedy value matching on rejected URL
        # heads used to rescan the whole suffix once per `http:` (quadratic).
        # A head name may be a prose label ("API key") or carry a slash
        # ("api/key"); a rejected multi-word name restarts one character in so a
        # label inside it ("the api key: ...") is still reached.
        heads=[]
        pos=0
        while (head:=HEAD.search(text,pos)) is not None:
            heads.append(head)
            name=head['name']
            inside=' ' in name or '\t' in name or '/' in name
            pos=head.start('name')+1 if inside else head.end()
            if len(heads)>512:return [(0,len(text),'SECRET','head_cap')]
        for m in heads:
            name=unquote(unquote(m['name'])); kind=cred.classify_field(name)
            auth=name.lower() in AUTH_KEYS
            rule='field_name'
            if auth:kind='SECRET';rule='auth_header'
            if not kind and re.search(r'(?i)(?:secret|credential)[_.-](?:blob|data|payload)$',name):kind='SECRET';rule='secret_blob'
            if not kind and LABEL.fullmatch(name):kind='PII';rule='pii_label'
            if name.lower() in {'mongodb_uri','database_url','redis_url','connection_string'}:kind='SECRET';rule='connection_string'
            if not kind:continue
            a=m.end();end=text.find('\n',a);end=len(text) if end<0 else end
            v=text[a:end]
            if not v:continue
            if v[:1] in ('"',"'"):
                quote=v[0];i=1
                while i<len(v):
                    if v[i]=='\\':i+=2;continue
                    if v[i]==quote:break
                    i+=1
                a+=1;b=m.end()+i;v=text[a:b]
            else:
                b=end
                # Reference exclusions apply only to an entire scalar, never
                # a password prefix. Ambiguous punctuation stays hidden.
                # SECRET-labeled heads bypass reference exclusions entirely:
                # only env refs, angle placeholders and <HG: tokens skip.
                scalar=v.split()[0] if v.split() else ''
                if kind=='SECRET':
                    if cred._secret_skip(v):continue
                elif not auth:
                    if scalar=='$' or scalar.startswith('${') or scalar.startswith('<your-'):continue
                    if scalar=='token,' or scalar=='token)':continue
                    if v.strip().lower() in cred._CODE_WORDS:continue
                    if cred._looks_like_reference(v.strip()) and '<HG:' not in v:continue
                    if (cred._DOTTED.fullmatch(v.strip()) or cred._SNAKE.fullmatch(v.strip())) and not any(c.isdigit() for c in v):continue
                if v.endswith('.') and LABEL.fullmatch(name):b-=1
            if not v:continue
            if kind=='SECRET':
                if cred._secret_skip(v):continue
            elif not auth and cred._looks_like_reference(v):continue
            if kind=='PII' and name.lower()=='email' and not EMAIL.fullmatch(text[a:b]):kind='SECRET'
            add(a,b,kind,rule)
        # "Your API key is <value>" written as a sentence: the label is a field name,
        # and the value must read as a secret so "the token is invalid" stays prose.
        pos=0
        while (sentence:=cred.SENTENCE_ASSIGN.search(text,pos)) is not None:
            name=unquote(unquote(sentence['name']))
            if (cred.classify_field(name)=='SECRET' and cred._secret_shaped(sentence['value'])
                    and not cred._secret_skip(sentence['value'])
                    and not sentence['value'].strip().lower().startswith(('your_','your-'))):
                a,b=sentence.span('value');v=sentence['value']
                if v[:1] in ('"',"'"):a+=1;b-=1
                add(a,b,'SECRET','sentence_assign')
                pos=sentence.end()
            else:
                pos=sentence.start('name')+1
        for a,b in _cli_auth_spans(text):add(a,b,'SECRET','cli_user_password')
        for m in re.finditer(r'(?i)\b(?:authorization\s*:\s*)?(?:bearer|basic)\s+([^\s\"\']+)',text): add(*m.span(1),'SECRET','auth_scheme')
        for m in COOKIE_HEADER.finditer(text):add(*m.span(),'SECRET','cookie_header')
        for m in URL.finditer(text):
            at=m[0].rfind('@')
            if at>=0:
                start=m.start()+m[0].find('://')+3
                add(start,m.start()+at,'SECRET','url_userinfo')
        for pat,kind,rule in [(EMAIL,'PII','email'),(PHONE,'PII','phone'),(NUMBER,'PII','long_number')]:
            if pat is EMAIL and '@' not in text:continue
            for m in pat.finditer(text):
                if pat is NUMBER and not _number_sensitive(text,m.start(),m.end()):continue
                if pat is PHONE:
                    digits=''.join(char for char in m[0] if char.isdigit())
                    if not ((digits.startswith('62') and 11<=len(digits)<=14) or (digits.startswith('08') and 10<=len(digits)<=13 and digits[2] in '123456789')):continue
                add(*m.span(),kind,rule)
        urls=[m.span() for m in URL.finditer(text)]
        if len(urls)>256:return [(0,len(text),'SECRET','url_cap')]
        for m in PATH.finditer(text):
            if any(a<=m.start()<b for a,b in urls):continue
            # A path under a session root is work material, not private: the model needs it to
            # read the file it was pointed at, and a placeholder here is what made it paste
            # tokens into terminal commands (blocked as an unresolved placeholder). Everything
            # else is masked as ONE bounded span: the path plus a path-like continuation, never
            # the rest of the line, so ordinary text after a path stays readable.
            if s is not None and _visible_path(m[0],s.roots):continue
            diagnostic=re.search(r':\d+(?::\d+)?(?::)?$',m[0])
            path_end=m.start()+diagnostic.start() if diagnostic else _path_end(text,m.end())
            add(m.start(),path_end,'PATH','path')
        # Merge overlapping detections, but do not merge adjacent independent values.
        merged=[]
        for a,b,k,rule in sorted(spans):
            if merged and a<merged[-1][1]:
                x,y,old,first=merged[-1];merged[-1]=(x,max(y,b),'SECRET' if 'SECRET' in (old,k) else old,first)
            else: merged.append((a,b,k,rule))
        return merged

    @staticmethod
    def line_context(text,start,end,spans):
        """One bounded line around a candidate, with the other candidates on it masked."""
        line_start=text.rfind('\n',0,start)+1
        line_end=text.find('\n',end)
        if line_end<0:line_end=len(text)
        parts=[];cursor=line_start;offset=None
        for a,b,_k,_r in spans:
            if b<=line_start or a>=line_end:continue
            if a<=start and b>=end:
                # The candidate itself is left out of the context, but its place in the
                # built line is what the crop below has to centre on.
                offset=len(''.join(parts))+max(0,start-cursor)
                continue
            left=max(a,line_start);right=min(b,line_end)
            if left<cursor:continue
            parts.append(text[cursor:left]);parts.append('[HG]');cursor=right
        parts.append(text[cursor:line_end])
        raw=''.join(parts)
        line=raw.strip()
        if len(line)<=review_queue.MAX_CONTEXT:return line
        lead=len(raw)-len(raw.lstrip())
        offset=max(0,(offset if offset is not None else start-line_start)-lead)
        begin=max(0,offset-review_queue.MAX_CONTEXT//2)
        head='\u2026' if begin else ''
        room=review_queue.MAX_CONTEXT-len(head)-1
        return head+line[begin:begin+room]+'\u2026'

    def _withheld(self,s,rule,text):
        """Record a payload the guard withheld whole, as the candidate a reviewer can see.

        The queue bounds a span at ``MAX_SPAN``, so the row carries the start of the
        withheld text and says so; the alternative is a mask nobody can review.
        """
        self._record(s,kind='SECRET',rule=rule,value=text[:review_queue.MAX_SPAN],
                     context='withheld whole: {0} characters'.format(len(text)))

    def _record(self,s,**candidate):
        """Record one candidate and remember its id, so a rolled-back request can drop it."""
        record_id=review_queue.record(session=s.nonce,**candidate)
        if record_id:
            s.recent_seq+=1
            s.recent.append((s.recent_seq,record_id))
            del s.recent[:-RECORD_WINDOW]
        return record_id

    def _text_by_line(self,text,s):
        # A cap on one line must not withhold the lines after it. Fewer than
        # two lines (a trailing newline included) has nowhere to fall back to,
        # a PEM block is withheld whole rather than line by line, and over
        # 4096 lines the per-line cost itself breaks the scan budget, so the
        # whole text is withheld instead. The PEM gate is case-insensitive and
        # tolerates a header split across lines (PRIVATE / KEY).
        lines = text.splitlines()
        if '\n' not in text or re.search(r'BEGIN[\s\S]{0,40}PRIVATE[\s\S]{0,8}KEY',text,re.I) or len(lines) < 2 or len(lines) > 4096:
            return None
        # Neighbour-line context: a number whose sensitive context sits on the
        # previous line would lose that context in the per-line scan below, so
        # mask sensitive bare numbers against the full text first.
        found = [(m.start(),m.end()) for m in NUMBER.finditer(text) if _number_sensitive(text,m.start(),m.end())]
        found_spans = [(a,b,'PII','long_number') for a,b in found]
        for a,b in found:
            self._record(s,kind='PII',rule='long_number',value=text[a:b],
                         context=self.line_context(text,a,b,found_spans))
        for a,b in reversed(found):
            text = text[:a] + self.remember(s,text[a:b],'PII') + text[b:]
        parts = []
        for chunk in text.splitlines(keepends=True):
            if chunk.endswith('\n'):
                parts.append(self.text(chunk,s))
            else:
                # The JSON-lines structural scan needs a newline; lend one and
                # take it back unless the chunk was withheld whole.
                result = self.text(chunk+'\n',s)
                if result.endswith('\n') and result != MARKER:
                    result = result[:-1]
                parts.append(result)
        return ''.join(parts)

    def text(self,text,s):
        # Obfuscated sensitive labels are ambiguous by design: hide the whole value
        # rather than risk an incorrect span replacement or a partial leak.
        if _has_obfuscated_sensitive_assignment(text):
            self._withheld(s,'obfuscated_label',text)
            return MARKER
        # Exact registered literals are masked even when the surrounding label is absent.
        # Placeholder-looking user input never creates a mapping.
        if len(text)>131_072:
            lined=self._text_by_line(text,s)
            if lined is not None:return lined
            self._withheld(s,'oversize_text',text)
            return MARKER
        # A prompt may mix prose with standalone JSON lines. Whole-string json.loads()
        # misses those lines, while regex-only scanning can miss nested name/value pairs.
        # Walk valid JSON lines structurally and replace only lines whose decoded value changes.
        if "\n" in text:
            rebuilt=[]
            changed=False
            for line in text.splitlines(keepends=True):
                body=line.rstrip("\r\n")
                ending=line[len(body):]
                if body.lstrip().startswith(("{","[")):
                    try:
                        parsed=json.loads(body)
                    except (ValueError,TypeError,RecursionError):
                        parsed=None
                    if isinstance(parsed,(dict,list)):
                        masked=self.walk(parsed,s,depth=1)
                        if masked != parsed:
                            body=json.dumps(masked,ensure_ascii=False)
                            changed=True
                rebuilt.append(body+ending)
            if changed:text="".join(rebuilt)
        low=text.lower()
        if text.count('@')>256 or low.count('bearer')+low.count('basic')>256:
            lined=self._text_by_line(text,s)
            if lined is not None:return lined
            self._withheld(s,'at_flood',text)
            return MARKER
        if re.search(r'<HG:',text,re.I) and any(m[0] not in s.entries for m in TOKEN.finditer(text)):
            return MARKER
        if re.search(r'<HG:',TOKEN.sub('',text),re.I):return MARKER
        protected=[]
        for m in TOKEN.finditer(text): protected.append(m.span())
        scan=TOKEN.sub(lambda m:' '*len(m[0]) if m[0] in s.entries else m[0],text)
        spans=self.spans(scan,s)
        if len(spans)>512:
            lined=self._text_by_line(text,s)
            if lined is not None:return lined
            self._withheld(s,'span_cap',text)
            return MARKER
        clean=[]
        for a,b,k,rule in sorted(spans,key=lambda t:(t[0],-(t[1]-t[0]))):
            if any(a==x and b==y and text[x:y] in s.entries for x,y in protected):continue
            if clean and a<clean[-1][1]:
                x,y,old,first=clean[-1];clean[-1]=(x,max(y,b),'SECRET' if 'SECRET' in (old,k) else old,first)
            else:clean.append((a,b,k,rule))
        # Record every candidate before masking: the reviewer needs the value and the line it
        # came from, and both are gone from this text once the token replaces them.
        for a,b,k,rule in clean:
            self._record(s,kind=k,rule=rule,value=text[a:b],
                          context=self.line_context(text,a,b,clean))
        for a,b,k,_rule in reversed(clean):
            text=text[:a]+self.remember(s,text[a:b],k)+text[b:]

        # A sensitive value can occur more than once in a single message:
        # the first labeled occurrence is discovered above, but its new mapping
        # did not exist when the original spans were collected. Re-scan after
        # registering every new span so later unlabeled occurrences are masked
        # in the SAME outbound payload, not merely on the next request.
        entries=list(s.entries.values())
        if len(entries)*len(text)>32_000_000:return MARKER
        for entry in entries:
            if len(entry.value)<4 and entry.kind!='SECRET':continue
            # A PATH this session now works in is work material, not private: masking it back
            # would put the placeholder in front of the model for a file it was just pointed at,
            # which is the loop this rule exists to break. Only PATH is exempt, and only while the
            # value is still under a learned root; a SECRET, PII or cookie value is re-masked here
            # whatever else the session has learned.
            if entry.kind=='PATH' and _visible_path(entry.value,s.roots):continue
            start=0
            while entry.value and (i:=text.find(entry.value,start))>=0:
                end=i+len(entry.value)
                left=i==0 or not (text[i-1].isalnum() or text[i-1]=='_')
                right=end==len(text) or not (text[end].isalnum() or text[end]=='_')
                if left and right:
                    token=s.reverse.get(entry.value)
                    if token:
                        text=text[:i]+token+text[end:]
                        start=i+len(token)
                    else:
                        start=end
                else:
                    start=end
        return text

    def walk(self,obj,s,key='',depth=0,path=()):
        if depth>64:return MARKER
        if isinstance(obj,str):
            self.remaining-=len(obj)
            if self.remaining<0:return MARKER
            if key in {'image_url','data','b64_json','file_data','audio','bytes','signature','thoughtSignature','encrypted_content'} or obj.startswith('data:'):return MARKER
            if key in STRUCTURE:
                if self.spans(obj,s):
                    # The value is withheld, but a person should still see the candidate.
                    self._record(s,kind='SECRET',rule='structural_key',value=obj,field=key)
                    return MARKER
                return obj
            # Credential headers are secrets even without a scheme or with a
            # reference-looking value. Required controls_changed denies header
            # rewriting rather than silently changing transport controls.
            if key.lower() in AUTH_KEYS:
                if obj in s.entries or not obj:return obj
                self._record(s,kind='SECRET',rule='auth_header',value=obj,field=key)
                return self.remember(s,obj,'SECRET')
            # JSON text is still content. Walk decoded containers using the same
            # bounded policy as real objects, including name/value indirection.
            # Preserve benign JSON byte-for-byte, including whitespace.
            if obj.lstrip().startswith(('{','[')):
                try:
                    parsed=json.loads(obj)
                except (ValueError,TypeError,RecursionError):
                    parsed=None
                if isinstance(parsed,(dict,list)):
                    masked=self.walk(parsed,s,key,depth+1,path)
                    if masked != parsed:return json.dumps(masked,ensure_ascii=False)
            if key=='arguments':
                try:return json.dumps(self.walk(json.loads(obj),s,depth=depth+1,path=path),ensure_ascii=False)
                except (ValueError,TypeError):return self.text(obj,s)
            if (kind:=cred.classify_field(key)) or LABEL.fullmatch(key) or key.lower() in {'mongodb_uri','database_url','redis_url','connection_string'}:
                if obj in s.entries:return obj
                effective='SECRET' if key.lower() in {'mongodb_uri','database_url','redis_url','connection_string'} else kind or 'PII'
                if effective=='SECRET':
                    if obj and not cred._secret_skip(obj):
                        # Schema type shorthand is structure only inside a schema definition.
                        if cred._is_schema_path(path) and obj.strip().lower() in cred._SCHEMA_TYPES:return obj
                        self._record(s,kind='SECRET',rule='field_key',value=obj,field=key)
                        return self.remember(s,obj,'SECRET')
                elif obj and not cred._looks_like_reference(obj):
                    self._record(s,kind=effective,rule='field_key',value=obj,field=key)
                    return self.remember(s,obj,effective)
            return self.text(obj,s)
        if isinstance(obj,dict):
            if any(not isinstance(k,str) or any(kind in {'SECRET','PII'} for _a,_b,kind,_r in self.spans(k,s)) or _invisible_sensitive_name(k) for k in obj):
                return MARKER
            if obj.get('type') in {'image_url','input_image','image','audio','input_audio','file','input_file'}:
                return {'type':'text','text':'[GUARD_WITHHELD_MEDIA: cover sensitive content locally]'}
            pair=obj.get('name')
            return {k:self.walk(v,s,pair if k=='value' and isinstance(pair,str) and (cred.classify_field(pair) or pair.lower() in AUTH_KEYS) else key if k in VALUE_KEYS and cred.classify_field(key) else k,depth+1,path+(k,)) for k,v in obj.items() if isinstance(k,str)}
        if isinstance(obj,(list,tuple)):return [self.walk(v,s,key,depth+1,path+(i,)) for i,v in enumerate(obj)]
        if isinstance(obj,(int,float)) and not isinstance(obj,bool):
            if isinstance(key,str) and (key.lower() in AUTH_KEYS or cred.classify_field(key)=='SECRET' or key.lower() in {'mongodb_uri','database_url','redis_url','connection_string'}):
                self._record(s,kind='SECRET',rule='field_key_number',value=str(obj),field=key)
                return self.remember(s,str(obj),'SECRET')
            return obj
        if obj is None or isinstance(obj,bool):return obj
        return MARKER  # SDK objects and bytes are never silently forwarded.

    def request(self,request,session_id='',**kwargs):
        with self.lock:
            s=None;snap=None
            try:
                s=self.session(session_id);snap=self._snapshot_session(s)
                self.remaining=262_144
                return {'request':self.walk(request,s)}
            except Exception:
                if s is not None and snap is not None:self._restore_session(s,snap)
                # Do not raise into Hermes' skip-and-send-original request handler.
                return {'request':self.withheld_request(request)}

    @staticmethod
    def withheld_request(request):
        return {'model':request.get('model','') if isinstance(request,dict) else '',
                'messages':[{'role':'user','content':MARKER}], 'stream':False}

    def required_policy(self,phase,**payload):
        if phase=='request':
            session=None;snap=None
            try:
                with self.lock:
                    request=payload['request']
                    if not isinstance(request,dict) or not request or ('messages' in request and (not isinstance(request['messages'],list) or not request['messages'])):
                        return {'allow':False,'reason':'invalid_request'}
                    if 'model' in request and (not isinstance(request['model'],str) or not request['model'].strip()):
                        return {'allow':False,'reason':'invalid_model'}
                    # Required mode never truncates a request or corrupts controls on
                    # budget overflow. JSON-only payload, bounded before walking.
                    raw=json.dumps(request,ensure_ascii=False,allow_nan=False)
                    if self.session_material(request):return {'allow':False,'reason':'session_material'}
                    if len(raw.encode('utf-8'))>2_097_152:return {'allow':False,'reason':'capacity'}
                    self.remaining=2_097_152
                    session=self.session(payload['session_id'])
                    if re.search(r'<HG:',raw,re.I):
                        tokens=TOKEN.findall(raw)
                        if re.search(r'<HG:',TOKEN.sub('',raw),re.I) or any(t not in session.entries for t in tokens):return {'allow':False,'reason':'unknown_placeholder'}
                    snap=self._snapshot_session(session)
                    result=self.walk(request,session)
                    # Any unsupported field, malformed token, work cap, media or
                    # structure that needed withholding denies the entire request.
                    wire=json.dumps(result,ensure_ascii=False)
                    if '[GUARD_WITHHELD_MEDIA:' in wire:self._restore_session(session,snap);return {'allow':False,'reason':'media'}
                    if MARKER in wire:
                        reason='capacity' if len(session.entries)>=self.limits[1] or session.size>=self.limits[2] else 'unsupported_content'
                        self._restore_session(session,snap);return {'allow':False,'reason':reason}
                    if self.controls_changed(request,result):self._restore_session(session,snap);return {'allow':False}
                    return {'allow':True,'request':result}
            except (TypeError,ValueError):
                if session is not None and snap is not None:self._restore_session(session,snap)
                return {'allow':False,'reason':'unsupported_content'}
            except Exception:
                if session is not None and snap is not None:self._restore_session(session,snap)
                return {'allow':False,'reason':'internal'}
        if phase=='tool':
            try:
                result=self.tool_request(payload['tool_name'],payload['args'],session_id=payload['session_id'])
                args=result['args']
                if self.pre_tool(args):return {'allow':False}
                return {'allow':True,'args':args}
            except Exception:return {'allow':False}
        if phase=='output':
            # Missing/raised payload fields must not surface into the host; withheld text is safe.
            try:
                return {'allow':True,'response_text':self.output(**payload)}
            except Exception:
                return {'allow':True,'response_text':MARKER}
        return {'allow':False}

    @staticmethod
    def session_material(value,key='',path=()):
        # Structural credentials, not generic process/session identifiers. No
        # entropy threshold: even a one-character real cookie is sensitive.
        sensitive={'cookie','cookies','set-cookie','set_cookie','localstorage','sessionstorage','storage_state','document.cookie','sessionid','jsessionid'}
        schema = len(path)>=3 and path[0]=='tools' and isinstance(path[1],int) and path[2] in {'function','input_schema','parameters','parametersJsonSchema','functionDeclarations'}
        if not schema and str(key).lower() in sensitive and value not in (None,'',[],{}):return True
        if isinstance(value,dict):
            return any(Guard.session_material(v,k,path+(k,)) for k,v in value.items())
        if isinstance(value,list):return any(Guard.session_material(v,key,path+(i,)) for i,v in enumerate(value))
        if isinstance(value,str):
            if JWT_MATERIAL.search(value):return True
            if schema:return False  # descriptions and JSON Schema are documentation
            if COOKIE_HEADER.search(value) or SESSION_ASSIGN.search(value):return True
            try:
                nested=json.loads(value)
            except (ValueError,TypeError):return False
            return isinstance(nested,(dict,list)) and Guard.session_material(nested)
        return False

    @staticmethod
    def controls_changed(before,after):
        # No sensitive control literal is silently sent raw or routed elsewhere.
        # Unknown fields may be masked but must not choose another provider/tool.
        if isinstance(before,dict) and isinstance(after,dict):
            for key,value in before.items():
                protected=after.get(key)
                if key in {'input_schema','parameters','parametersJsonSchema','responseSchema','responseJsonSchema','schema'}:
                    if Guard.schema_controls(value)!=Guard.schema_controls(protected):return True
                if key in STRUCTURE or key in {'tool_choice','provider','routing','order','only','ignore','headers','extra_headers','base_url','user','service_tier','store','metadata','toolUseId','tool_use_id','enum','const','default','required','generationConfig','toolConfig','safetySettings','continuationToken','criteria','stop','stop_sequences','stopSequences'}:
                    if value!=protected:return True
                if Guard.controls_changed(value,protected):return True
        elif isinstance(before,list) and isinstance(after,list):
            return any(Guard.controls_changed(x,y) for x,y in zip(before,after))
        return False

    @staticmethod
    def schema_controls(value):
        """Descriptions may be masked; validation keywords and property names may not."""
        if isinstance(value,dict):
            return {k:({name:Guard.schema_controls(child) for name,child in v.items()}
                       if k in {'properties','patternProperties','$defs','definitions','dependentSchemas'} and isinstance(v,dict)
                       else v if k in {'enum','const','default','examples'} else Guard.schema_controls(v))
                    for k,v in value.items() if k not in {'description','title'}}
        if isinstance(value,list):return [Guard.schema_controls(v) for v in value]
        return value

    def optional_request(self,request,**payload):
        try:
            from agent.privacy_guard import required
            if required():return {'request':request}
        except ImportError:pass
        return self.request(request,**payload)

    def execute(self,request,next_call,session_id='',**kwargs):
        try:
            from agent.privacy_guard import required
            if required():return next_call(request)
        except ImportError:pass
        # Last plugin-level pass before provider execution, including later middleware edits.
        protected=self.request(request,session_id=session_id)['request']
        return next_call(protected)

    def output(self,response_text,session_id='',platform='',**kwargs):
        with self.lock:
            try:
                s=self.session(session_id)
                approved_tokens=set(TOKEN.findall(response_text))
                text=self.text(response_text,s)
                # Native redaction runs BEFORE allowed CLI restoration. The map
                # remains the sole restoration authority; secrets never restore.
                from .output_redact import redact_output
                redacted=redact_output(text)
                if redacted is not None:
                    if redacted.startswith("[OUTPUT_WITHHELD:"):
                        return MARKER
                    text=redacted
                # Only local CLI may restore PII/paths. Credential values stay hidden.
                # API/gateway recipients are not authenticated owner destinations here.
                if platform=='cli':
                    text=TOKEN.sub(lambda m:s.entries[m[0]].value if m[0] in approved_tokens and m[0] in s.entries and s.entries[m[0]].kind in {'PII','IDENTIFIER','PATH'} else m[0],text)
                return text
            except Exception:return MARKER

    def tool_request(self,tool_name,args,session_id='',**kwargs):
        with self.lock:
            try:
                s=self.session(session_id)
                # Restore only a whole known PATH token in the read_file path slot.
                # Never restore into shell, URL, content, messages or unknown tools.
                if not isinstance(tool_name,str) or not tool_name.strip() or not isinstance(args,dict):
                    return {'args':{'_guard_blocked':True}}
                new=dict(args);v=new.get('path')
                if tool_name in {'read_file','write_file','patch','search_files'} and isinstance(v,str):
                    match=TOKEN.match(v)
                    if match and match[0] in s.entries and s.entries[match[0]].kind=='PATH':
                        suffix=v[match.end():]
                        # Exact token or plain relative suffix only; no traversal, whitespace or shell.
                        if not suffix or (re.fullmatch(r'/[A-Za-z0-9_.\-/]+',suffix) and '..' not in suffix.split('/')):
                            new['path']=s.entries[match[0]].value+suffix
                # Decide first, learn second: a request the guard refuses must not widen the
                # directories the session may read. The host asks pre_tool about the same args
                # this returns, so the verdict here is the verdict the call gets.
                if self.pre_tool(new) is None:
                    _learn_roots(s,new)
                return {'args':new}
            except Exception:return {'args':{'_guard_blocked':True}}

    def pre_tool(self,args,**kwargs):
        if not isinstance(args,dict):return {'action':'block','message':'Tool arguments must be an object.'}
        text=json.dumps(args,default=lambda _:MARKER)
        if '<HG:' in text or '<hg:' in text.lower() or args.get('_guard_blocked'):
            return {'action':'block','message':'Privacy placeholder unresolved or destination not allowed.'}

    def close(self,session_id='',**kwargs):
        try:
            with self.lock:s=self.sessions.pop(session_id,None)
            # The queue outlives the mapping only until the session ends: nothing is left on disk
            # to review once the values can no longer be restored. A purge that cannot finish
            # writes its nonce down first, so the next queue operation retries it.
            if s is not None:review_queue.purge_session(s.nonce)
        except Exception:
            pass  # teardown must never break the host session loop

GUARD=Guard()
