import io
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from repoharvester import (
    ALL_GROUPS,
    CloneError,
    HarvestCancelled,
    HarvestError,
    HarvestOptions,
    collect_files,
    get_repo_name,
    harvest,
    harvest_text,
    main,
    remove_comments,
)


def test_remove_comments_keeps_strings():
    assert remove_comments('x = "#fff"  # note\n', 'py') == 'x = "#fff"  \n'
    assert remove_comments('u = "http://a"; /* c */ // d\n', 'js') == 'u = "http://a";  \n'
    assert remove_comments('<a/><!-- c -->', 'html') == '<a/>'
    assert remove_comments('# kept', 'md') == '# kept'


def test_get_repo_name():
    assert get_repo_name('git@github.com:user/proj.git') == 'proj'
    assert get_repo_name('https://github.com/user/proj/') == 'proj'


def test_harvest_local_folder(tmp_path: Path):
    src = tmp_path / 'proj'
    (src / 'node_modules').mkdir(parents=True)
    (src / 'node_modules' / 'x.js').write_text('nope')
    (src / 'pkg').mkdir()
    (src / 'pkg' / 'a.py').write_text('a = 1  # c\n')
    (src / 'logo.PNG').write_bytes(b'\x89PNG')
    (src / 'package-lock.json').write_text('{}')
    (src / 'bad.txt').write_bytes(b'\xff\xfe')

    assert [p.name for p in collect_files(src)] == ['bad.txt', 'a.py']

    out = harvest(str(src), HarvestOptions(tmp_path / 'out', strip_comments=True))
    assert out.read_text() == (
        '## proj\n'
        '### Files: 1, ~10 tokens\n'
        'pkg/a.py  ~10\n'
        '\n'
        '### pkg/a.py\na = 1  \n\n### end of file\n'
    )
    assert (tmp_path / 'out' / 'skipped_files.txt').read_text() == 'bad.txt\n'


def test_remove_comments_edge_cases():
    assert remove_comments('s = """\nSELECT 1 # x\n"""  # c\n', 'py') == 's = """\nSELECT 1 # x\n"""  \n'
    assert remove_comments('echo ${#arr[@]} # c\n', 'sh') == 'echo ${#arr[@]} \n'
    assert remove_comments('url: http://x/#frag\n', 'yaml') == 'url: http://x/#frag\n'
    assert remove_comments('a { b: url(http://x.com/a.png); } /* c */', 'scss') == 'a { b: url(http://x.com/a.png); } '
    assert remove_comments('s = [[ a -- b ]] -- c\n--[==[ long\n]==]x', 'lua') == 's = [[ a -- b ]] \nx'


def test_php_attribute_is_kept():
    assert remove_comments("#[Route('/x')]\nfunction a() {} # c\n", 'php') == "#[Route('/x')]\nfunction a() {} \n"
    assert remove_comments('#[A] $x = 1; // c\n', 'php') == '#[A] $x = 1; \n'


def test_rust_lifetime_and_char_are_not_strings():
    assert remove_comments("let s: &'static str = x; // it's\n", 'rs') == "let s: &'static str = x; \n"
    assert remove_comments("fn f<'a>(x: &'a str) {} // don't\n", 'rs') == "fn f<'a>(x: &'a str) {} \n"
    assert remove_comments("let c = '/'; // c\n", 'rs') == "let c = '/'; \n"
    assert remove_comments("let c = '\\''; // it's\n", 'rs') == "let c = '\\''; \n"
    assert remove_comments('let u = "http://a"; /* c */ // d\n', 'rs') == 'let u = "http://a";  \n'


def test_output_dir_inside_source_is_not_harvested(tmp_path: Path):
    (tmp_path / 'a.txt').write_text('a')
    harvest(str(tmp_path), HarvestOptions(tmp_path / 'output'))
    out = harvest(str(tmp_path), HarvestOptions(tmp_path / 'output'))
    assert '### output/' not in out.read_text()


def test_cli_lists_do_not_swallow_repo(tmp_path: Path):
    (tmp_path / 'src' / 'docs').mkdir(parents=True)
    (tmp_path / 'src' / 'docs' / 'd.txt').write_text('d')
    (tmp_path / 'src' / 'k.txt').write_text('k')
    main(['--exclude', 'docs,vendor', '--no-skip', 'media', str(tmp_path / 'src'), '-o', str(tmp_path / 'o')])
    harvested = (tmp_path / 'o' / 'src_all_files.txt').read_text()
    assert '### k.txt' in harvested
    assert 'd.txt' not in harvested


def test_git_repo_respects_gitignore(tmp_path: Path):
    src = tmp_path / 'proj'
    (src / 'dist').mkdir(parents=True)
    (src / 'dist' / 'bundle.js').write_text('built')
    (src / '.env').write_text('SECRET=1')
    (src / '.gitignore').write_text('dist/\n.env\n')
    (src / 'app.py').write_text('x = 1\n')
    (src / 'new.py').write_text('untracked but not ignored\n')
    subprocess.run(['git', 'init', '-q', str(src)], check=True)
    subprocess.run(['git', '-C', str(src), 'add', 'app.py', '.gitignore'], check=True)

    text = harvest(str(src), HarvestOptions(tmp_path / 'out')).read_text()

    assert '### app.py' in text
    assert '### new.py' in text
    assert 'dist/bundle.js' not in text
    assert '### .env' not in text
    assert 'SECRET' not in text


def test_harvest_logs_token_estimate(tmp_path: Path, caplog):
    (tmp_path / 'src').mkdir()
    (tmp_path / 'src' / 'a.txt').write_text('x' * 4000)
    with caplog.at_level(logging.INFO, logger='repoharvester'):
        harvest(str(tmp_path / 'src'), HarvestOptions(tmp_path / 'out'))
    assert '~1.0k tokens' in caplog.text


def test_python_comments_use_tokenizer():
    src = '#!/usr/bin/env python\nx = f"{a}#b"  # c\ns = """\n# kept\n"""\n'
    assert remove_comments(src, 'py') == '#!/usr/bin/env python\nx = f"{a}#b"  \ns = """\n# kept\n"""\n'
    assert remove_comments('x = (  # broken python\n', 'py') == 'x = (  \n'


def test_shebang_is_kept_for_hash_languages():
    assert remove_comments('#!/bin/bash\necho hi # c\n', 'sh') == '#!/bin/bash\necho hi \n'
    assert remove_comments('#!/usr/bin/env ruby\nx = 1 # c\n', 'rb') == '#!/usr/bin/env ruby\nx = 1 \n'
    assert remove_comments('#!/usr/bin/perl\n$x = 1; # c\n', 'pl') == '#!/usr/bin/perl\n$x = 1; \n'
    assert remove_comments('echo a\n#! no\n', 'sh') == 'echo a\n\n'
    assert remove_comments('#!/usr/bin/env python\nx = (  # c\n', 'py') == '#!/usr/bin/env python\nx = (  \n'


def test_cancel_stops_a_hanging_clone(tmp_path: Path, monkeypatch):
    monkeypatch.setenv('GIT_SSH_COMMAND', 'sleep 30; true')
    cancel = threading.Event()
    threading.Timer(0.5, cancel.set).start()
    started = time.monotonic()
    with pytest.raises(HarvestCancelled):
        harvest('git@example.invalid:x/y.git', HarvestOptions(tmp_path / 'out'), cancel)
    assert time.monotonic() - started < 5


def test_failed_clone_keeps_previous_result(tmp_path: Path):
    previous = tmp_path / 'out' / 'y_all_files.txt'
    previous.parent.mkdir()
    previous.write_text('good result')
    with pytest.raises(CloneError, match=r'y\.git'):
        harvest(str(tmp_path / 'missing' / 'y.git'), HarvestOptions(tmp_path / 'out'))
    assert previous.read_text() == 'good result'


def _sample_repo(tmp_path: Path) -> Path:
    src = tmp_path / 'src'
    for rel in ('app.py', 'lib/util.py', 'tests/test_app.py', 'README.md', 'notes.txt'):
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_text(f'# {rel}\n')
    return src


def test_file_tree_lists_every_file_with_tokens(tmp_path: Path):
    text = harvest_text(str(_sample_repo(tmp_path))).text
    tree = text.split('\n\n', 1)[0].splitlines()
    assert tree[1].startswith('### Files: 5, ~')
    assert [line.split('  ~')[0] for line in tree[2:]] == [
        'README.md', 'app.py', 'notes.txt', 'lib/util.py', 'tests/test_app.py']


def test_include_and_exclude_globs(tmp_path: Path):
    options = HarvestOptions(include_globs=('*.py',), exclude_globs=('tests/*',))
    text = harvest_text(str(_sample_repo(tmp_path)), options).text
    assert '### app.py' in text
    assert '### lib/util.py' in text
    assert 'test_app.py' not in text
    assert 'README.md' not in text


def test_cli_writes_to_stdout(tmp_path: Path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    main([str(_sample_repo(tmp_path)), '-o', '-', '--include', 'README.md'])
    out = capsys.readouterr().out
    assert out.startswith('## src\n### Files: 1, ~')
    assert '### README.md\n# README.md\n' in out
    assert not (tmp_path / 'output').exists()


def test_stdout_is_utf8_even_on_a_legacy_console(tmp_path: Path, monkeypatch):
    src = tmp_path / 'src'
    src.mkdir()
    (src / 'notes.md').write_text('Привет 👋\n', encoding='utf-8')
    raw = io.BytesIO()
    monkeypatch.setattr(sys, 'stdout', io.TextIOWrapper(raw, encoding='cp1252'))  # Windows pipe default
    main([str(src), '-o', '-'])
    assert 'Привет 👋' in raw.getvalue().decode('utf-8')


def test_log_and_header_report_the_same_token_total(tmp_path: Path, caplog):
    src = tmp_path / 'src'
    src.mkdir()
    for i in range(30):
        (src / f'f{i:02}.txt').write_text('y' * 400)
    with caplog.at_level(logging.INFO, logger='repoharvester'):
        text = harvest_text(str(src)).text
    header_total = text.splitlines()[1].split('~')[1].split(' ')[0]
    assert f'~{header_total} tokens' in caplog.text


def test_python_comments_with_form_feed_line():
    src = 'x = 1\n\x0c\n# comment\ny = 2\n'
    assert remove_comments(src, 'py') == 'x = 1\n\x0c\n\ny = 2\n'


def test_ds_store_is_skipped_by_default(tmp_path: Path):
    src = tmp_path / 'src'
    src.mkdir()
    (src / '.DS_Store').write_bytes(b'\x00\x00\x00\x01Bud1')
    (src / 'a.txt').write_text('a')
    assert [p.name for p in collect_files(src)] == ['a.txt']
    assert [p.name for p in collect_files(src, HarvestOptions(skip_groups=frozenset()))] == ['.DS_Store', 'a.txt']


def test_clone_times_out(tmp_path: Path, monkeypatch):
    import repoharvester
    monkeypatch.setenv('GIT_SSH_COMMAND', 'sleep 30; true')
    monkeypatch.setattr(repoharvester, 'CLONE_TIMEOUT_S', 0.5)
    started = time.monotonic()
    with pytest.raises(CloneError, match='timed out'):
        harvest('git@example.invalid:x/y.git', HarvestOptions(tmp_path / 'out'))
    assert time.monotonic() - started < 5


def test_interrupted_write_keeps_previous_output(tmp_path: Path, monkeypatch):
    src = _sample_repo(tmp_path)
    out = tmp_path / 'out'
    out_file = harvest(str(src), HarvestOptions(out))
    good = out_file.read_text()

    def boom(*_):
        raise OSError('disk full')
    monkeypatch.setattr(os, 'replace', boom)
    (src / 'app.py').write_text('changed\n')
    with pytest.raises(OSError):
        harvest(str(src), HarvestOptions(out))
    assert out_file.read_text() == good
    assert [p.name for p in out.iterdir() if p.suffix == '.tmp'] == []


def test_env_files_are_skipped_outside_git(tmp_path: Path):
    src = tmp_path / 'proj'
    upper = src / 'upper'  # separate folder: .env and .ENV collide on case-insensitive filesystems
    upper.mkdir(parents=True)
    names = ('.env', '.env.local', '.env.production', 'prod.env', '.DS_Store', '.env.example', '.env.dist',
             '.envrc', '.envrc.local', 'a.py')
    for name in names:
        (src / name).write_text('SECRET=fake\n')
    for name in ('.ENV', '.Env.Local'):
        (upper / name).write_text('SECRET=fake\n')

    assert [p.name for p in collect_files(src)] == ['.env.dist', '.env.example', 'a.py']
    text = harvest_text(str(src)).text
    assert '### .env\n' not in text and '### .env.local' not in text and '### prod.env' not in text
    opted_out = HarvestOptions(skip_groups=frozenset(ALL_GROUPS) - {'secrets'})
    assert {'.env.local', 'prod.env', '.envrc', '.envrc.local', '.ENV'} <= {
        p.name for p in collect_files(src, opted_out)}


def test_credential_files_without_extension_are_skipped(tmp_path: Path):
    secret = {'.npmrc', '.netrc', '_netrc', '.pypirc', '.pgpass', '.git-credentials',
              'id_rsa', 'id_dsa', 'id_ecdsa', 'id_ed25519', 'id_ecdsa_sk', 'id_ed25519_sk'}
    for name in secret | {'id_rsa.pub', 'id_rsa.py', 'npmrc.md'}:
        (tmp_path / name).write_text('fake\n')
    (tmp_path / 'upper').mkdir()
    (tmp_path / 'upper' / 'ID_RSA').write_text('fake\n')

    assert {p.name for p in collect_files(tmp_path)} == {'id_rsa.pub', 'id_rsa.py', 'npmrc.md'}
    opted_out = HarvestOptions(skip_groups=frozenset(ALL_GROUPS) - {'secrets'})
    assert secret | {'ID_RSA'} <= {p.name for p in collect_files(tmp_path, opted_out)}


def test_repo_starting_with_dash_is_not_a_git_option(tmp_path: Path, monkeypatch):
    seen = []
    real_popen = subprocess.Popen

    def spy(cmd, *a, **kw):
        seen.append(cmd)
        return real_popen(cmd, *a, **kw)

    monkeypatch.setattr(subprocess, 'Popen', spy)
    repo = f'--upload-pack=touch {tmp_path}/pwned'
    with pytest.raises(CloneError):
        harvest(repo, HarvestOptions(tmp_path / 'out'))
    clone = next(c for c in seen if c[:2] == ['git', 'clone'])
    assert clone.index('--') < clone.index(repo)
    assert not (tmp_path / 'pwned').exists()


def _hanging_ls_files(tmp_path: Path, monkeypatch) -> Path:
    """Put a fake `git` on PATH that hangs in a child, as with a stuck hook; returns the file with both pids."""
    pid_file = tmp_path / 'git.pid'
    fake = tmp_path / 'bin' / 'git'
    fake.parent.mkdir()
    fake.write_text(f'#!/bin/sh\nsleep 30 &\necho $$ $! > "{pid_file}"\nwait\n')
    fake.chmod(0o755)
    monkeypatch.setenv('PATH', f'{fake.parent}{os.pathsep}{os.environ["PATH"]}')
    return pid_file


@pytest.mark.skipif(os.name != 'posix', reason='fake git is a shell script')
def test_ls_files_timeout_stops_instead_of_keeping_ignored_files(tmp_path: Path, monkeypatch, capsys):
    src = _sample_repo(tmp_path)
    previous = tmp_path / 'out' / 'src_all_files.txt'
    previous.parent.mkdir()
    previous.write_text('good result')
    pid_file = _hanging_ls_files(tmp_path, monkeypatch)
    started = time.monotonic()
    with pytest.raises(SystemExit) as exit_info:
        main(['--timeout', '0.5', str(src), '-o', str(tmp_path / 'out')])
    assert exit_info.value.code == 1
    assert 'git ls-files' in capsys.readouterr().err
    assert time.monotonic() - started < 5
    assert previous.read_text() == 'good result'
    for pid in map(int, pid_file.read_text().split()):
        _wait_gone(pid)


def _wait_gone(pid: int) -> None:
    for _ in range(50):  # init reaps an orphan a moment after the kill
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)
    pytest.fail(f'process {pid} is still running')


@pytest.mark.skipif(sys.platform != 'linux', reason='needs a file system that takes non-UTF-8 names')
@pytest.mark.parametrize('limit', [None, 1])
def test_non_utf8_file_name_does_not_break_the_size_count(tmp_path: Path, limit):
    (tmp_path / os.fsdecode(b'caf\xe9.txt')).write_text('text')
    assert harvest_text(str(tmp_path), HarvestOptions(max_total_mb=limit)).file_count == 1


@pytest.mark.skipif(sys.platform != 'linux', reason='needs a file system that takes non-UTF-8 names')
@pytest.mark.parametrize('target', ['dir', '-'])
def test_non_utf8_file_name_is_escaped_in_the_output(tmp_path: Path, capsys, target):
    src = tmp_path / 'src'
    src.mkdir()
    (src / os.fsdecode(b'\xff.txt')).write_text('text')
    (src / os.fsdecode(b'\xfe.txt')).write_bytes(b'\xff\xfe')
    out_dir = tmp_path / 'out'
    main([str(src), '-o', str(out_dir) if target == 'dir' else target])
    if target == 'dir':
        written = (out_dir / 'src_all_files.txt').read_text(encoding='utf-8')
        assert (out_dir / 'skipped_files.txt').read_text(encoding='utf-8') == '\\xfe.txt\n'
    else:
        written = capsys.readouterr().out
    assert '### \\xff.txt\ntext\n' in written


@pytest.mark.skipif(sys.platform != 'linux', reason='needs a file system that takes non-UTF-8 names')
def test_non_utf8_file_name_in_a_git_repo_is_harvested(tmp_path: Path):
    src = tmp_path / 'src'
    src.mkdir()
    bad = os.fsdecode(b'bad\xff.txt')
    (src / bad).write_text('text')
    (src / os.fsdecode(b'secret\xfe.txt')).write_text('hidden')
    (src / '.gitignore').write_text('secret*\n')
    subprocess.run(['git', 'init', '-q', str(src)], check=True)
    subprocess.run(['git', '-C', str(src), 'add', '.gitignore', bad], check=True)

    text = harvest_text(str(src)).text

    assert '### bad\\xff.txt\ntext\n' in text
    assert 'hidden' not in text


def test_cli_timeout_overrides_the_clone_deadline(tmp_path: Path, monkeypatch, capsys):
    monkeypatch.setenv('GIT_SSH_COMMAND', 'sleep 30; true')
    started = time.monotonic()
    with pytest.raises(SystemExit) as exit_info:
        main(['--timeout', '0.5', 'git@example.invalid:x/y.git', '-o', str(tmp_path / 'out')])
    assert exit_info.value.code == 1
    assert 'timed out after 0.5 s' in capsys.readouterr().err
    assert time.monotonic() - started < 5


def test_huge_timeout_does_not_overflow(tmp_path: Path):
    src = _sample_repo(tmp_path)
    assert harvest_text(str(src), HarvestOptions(timeout_s=1e300)).file_count == 5


@pytest.mark.parametrize('flag', ['--timeout', '--max-total-mb'])
@pytest.mark.parametrize('value', ['0', '-1', 'abc', 'nan', 'inf'])
def test_cli_rejects_bad_limits(tmp_path: Path, capsys, flag, value):
    with pytest.raises(SystemExit) as exit_info:
        main([f'{flag}={value}', str(tmp_path), '-o', str(tmp_path / 'out')])
    assert exit_info.value.code == 2
    assert flag in capsys.readouterr().err
    assert not (tmp_path / 'out').exists()


def _mb(size: int) -> str:
    return str(size / (1024 * 1024))


def test_max_total_mb_is_the_exact_output_size(tmp_path: Path, capsys):
    src = _sample_repo(tmp_path)
    out = tmp_path / 'out'
    size = len(harvest_text(str(src)).text.encode())
    main(['--max-total-mb', _mb(size), str(src), '-o', str(out)])
    good = (out / 'src_all_files.txt').read_text()
    (out / 'skipped_files.txt').write_text('old')
    capsys.readouterr()
    for target in (str(out), '-'):
        with pytest.raises(SystemExit) as exit_info:
            main(['--max-total-mb', _mb(size - 1), str(src), '-o', target])
        assert exit_info.value.code == 1
        captured = capsys.readouterr()
        assert '--max-total-mb' in captured.err
        assert captured.out == ''
    assert (out / 'src_all_files.txt').read_text() == good
    assert (out / 'skipped_files.txt').read_text() == 'old'


def test_max_total_mb_counts_only_what_goes_into_the_output(tmp_path: Path):
    src = tmp_path / 'src'
    src.mkdir()
    (src / 'keep.py').write_text('x = 1  # ' + 'c' * 5000 + '\n')
    (src / 'excluded.txt').write_text('e' * 5000)
    (src / 'binary.txt').write_bytes(b'\xff' * 5000)
    (src / 'ignored.txt').write_text('i' * 5000)
    (src / '.gitignore').write_text('ignored.txt\n')
    subprocess.run(['git', 'init', '-q', str(src)], check=True)
    options = HarvestOptions(strip_comments=True, include_globs=('*.py', '*.txt'),
                             exclude_globs=('excluded.txt',), max_total_mb=float(_mb(1000)))
    assert harvest_text(str(src), options).file_count == 1


def test_max_total_mb_stops_reading_files_once_exceeded(tmp_path: Path, monkeypatch):
    src = _sample_repo(tmp_path)
    read = []
    real_read_text = Path.read_text
    monkeypatch.setattr(Path, 'read_text', lambda self, **kw: read.append(self.name) or real_read_text(self, **kw))
    with pytest.raises(HarvestError):
        harvest_text(str(src), HarvestOptions(max_total_mb=float(_mb(1))))
    assert read == ['README.md']
