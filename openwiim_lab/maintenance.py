"""Local, authenticated, opt-in self-update and bounded log inspection."""
import copy
import logging.config
import os
from pathlib import Path
import re
import secrets
import signal
import stat
import subprocess
from collections import deque

ORIGIN = 'https://github.com/sin7ek/openwiim-lab'
BRANCHES = ('main', 'experiment/master-v2')
SHA = re.compile(r'[0-9a-f]{40,64}\Z')
LOG_BYTES = 16 * 1024 * 1024
RUN_LOGS = ('sender.log', 'capture.log', 'receiver-decoded.log')
DEPENDENCIES = ('requirements.txt', 'pyproject.toml', 'setup.py', 'setup.cfg', 'poetry.lock', 'uv.lock')


def log_tail(path, query='', limit=250):
    """Literal search, last N matching lines, bounded read and response size."""
    if not 1 <= limit <= 1000 or len(query) > 160:
        raise ValueError('Choose 1–1000 lines and a search of at most 160 characters.')
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError('Log not available.')
    query = query.casefold()
    lines = deque(maxlen=limit)
    matches = 0
    with path.open('rb') as f:
        size = os.fstat(f.fileno()).st_size
        if size > LOG_BYTES:
            f.seek(size - LOG_BYTES)
        raw = f.read(LOG_BYTES)
    # Drop a possible partial first line after seeking into a larger log.
    if size > LOG_BYTES:
        raw = raw.partition(b'\n')[2]
    for line in raw.decode('utf-8', errors='replace').splitlines():
        if query in line.casefold():
            lines.append(line[:2000] + (' … [line truncated]' if len(line)>2000 else ''))
            matches += 1
    return {'lines': list(lines), 'matches': matches, 'file_bytes': size,
            'scanned_bytes': len(raw), 'truncated': size>LOG_BYTES or matches>limit}


def uvicorn_log_config(path):
    """Keep the most recent service messages in private, rotating local files."""
    from uvicorn.config import LOGGING_CONFIG
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError('Service log must be a regular file.')
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    config = copy.deepcopy(LOGGING_CONFIG)
    config['formatters']['local'] = {'format': '%(asctime)s %(levelname)s %(name)s: %(message)s'}
    config['handlers']['local'] = {'class': 'logging.handlers.RotatingFileHandler',
        'filename': str(path), 'maxBytes': 2*1024*1024, 'backupCount': 3,
        'encoding': 'utf-8', 'formatter': 'local'}
    # uvicorn.error propagates to uvicorn; access has its own handler.
    for name in ('uvicorn', 'uvicorn.access'):
        config['loggers'][name]['handlers'].append('local')
    config['root'] = {'handlers': ['local'], 'level': 'INFO'}
    return config


class Updater:
    def __init__(self, root, enabled=False, branch='main'):
        if branch not in BRANCHES:
            raise ValueError('Unsupported update branch.')
        self.branch = branch
        self.root = Path(root).resolve()
        self.enabled = bool(enabled and os.geteuid() != 0)
        self.instance = secrets.token_hex(8)

    def git(self, *args, timeout=10):
        env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0')
        env.pop('OPENWIIM_PASSWORD', None)
        try:
            result = subprocess.run(['git', '-C', str(self.root), '-c', 'core.hooksPath=/dev/null',
                                     '-c', 'credential.helper=', *args], env=env,
                                    stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError('Git unavailable or command timed out.') from exc
        if result.returncode:
            raise ValueError('Git operation failed: '+args[0]+'. Check the local checkout and network.')
        return result.stdout.strip()

    def head(self):
        value = self.git('rev-parse', 'HEAD')
        if not SHA.fullmatch(value):
            raise ValueError('Invalid Git HEAD.')
        return value

    def status(self):
        try:
            head = self.head()
            branch = self.git('branch', '--show-current')
        except ValueError:
            head = branch = None
        return {'enabled': self.enabled, 'head': head, 'branch': branch, 'instance': self.instance, 'target_branch': self.branch}

    def preflight(self):
        if not self.enabled:
            raise ValueError('UI updates are disabled. Configure the non-root supervised service first.')
        if Path(self.git('rev-parse', '--show-toplevel')).resolve() != self.root:
            raise ValueError('Configured directory is not the Git checkout root.')
        if self.git('branch', '--show-current') != self.branch:
            raise ValueError('UI updates are restricted to '+self.branch+'.')
        if self.git('remote', 'get-url', 'origin') not in (ORIGIN, ORIGIN+'.git'):
            raise ValueError('Origin must be the configured official project HTTPS repository.')
        if self.git('status', '--porcelain', '--untracked-files=no'):
            raise ValueError('Tracked files are modified. Resolve changes in the terminal first.')
        for name in ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply', 'sequencer'):
            p = Path(self.git('rev-parse', '--git-path', name))
            if (self.root/p).exists():
                raise ValueError('A Git operation is already in progress.')
        return self.head()

    def fetch(self):
        # Only the fixed official branch for this checkout; no request-supplied URL/ref.
        self.git('fetch', '--no-tags', '--no-recurse-submodules', ORIGIN, 'refs/heads/'+self.branch, timeout=45)
        value = self.git('rev-parse', 'FETCH_HEAD')
        if not SHA.fullmatch(value):
            raise ValueError('Invalid fetched revision.')
        return value

    def check(self):
        head = self.preflight()
        candidate = self.fetch()
        if head == candidate:
            return {'state':'current', 'head':head, 'candidate':candidate, 'can_update':False}
        try:
            self.git('merge-base', '--is-ancestor', head, candidate)
        except ValueError:
            raise ValueError('Remote is not a fast-forward. Resolve the checkout manually.')
        files = self.git('diff', '--name-only', head, candidate).splitlines()
        deps = any(f in DEPENDENCIES or f.startswith('requirements/') for f in files)
        return {'state':'manual_dependencies' if deps else 'available', 'head':head,
                'candidate':candidate, 'can_update':not deps, 'changed_files':len(files)}

    def apply(self, expected):
        if not SHA.fullmatch(expected):
            raise ValueError('Invalid confirmed revision.')
        info = self.check()
        if info['candidate'] != expected:
            raise ValueError('The remote changed. Check for updates again before confirming.')
        if not info['can_update']:
            raise ValueError('No eligible code-only update. Check the update status.')
        if self.preflight() != info['head']:
            raise ValueError('Local HEAD changed; check again.')
        self.git('merge', '--ff-only', '--no-edit', expected, timeout=30)
        if self.head() != expected:
            raise ValueError('Update revision could not be verified.')
        logging.getLogger(__name__).info('Installed %s revision %s', self.branch, expected[:12])
        return {'state':'restart_pending' if self.branch == 'main' else 'updated',
                'head':expected, 'instance':self.instance}


def request_restart():
    # Uvicorn handles SIGTERM gracefully; systemd Restart=always starts new code.
    os.kill(os.getpid(), signal.SIGTERM)
