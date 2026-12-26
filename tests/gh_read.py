#!/usr/bin/env python3
"""Checks plugins/core/scripts/gh_read.py: python3 tests/gh_read.py.

Protects: plugins/core/scripts/gh_read.py (loss)

The script gets a standing permission outside the sandbox, so what reaches gh may only read. Each
call that is taken is compared with the exact arguments gh gets: a GET on github.com, or a GraphQL
document of queries and fragments. Each call that is refused must end before gh starts: a
mutation or subscription (also behind a comment, a string, a fragment, a second operation or an
operationName), a method, a field on a path, a body, a header, another host, a URL, an unknown
option, a text its reader does not know, an environment read through jq, an e-mail address. A
stand-in `gh` records what a real process hands over: the arguments, the environment and the exit
code. Every process has a time limit that ends its group, a limit on what it writes and a folder
of its own. Offline: no network, no real gh.
"""
import contextlib
import importlib.util
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TOOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'plugins', 'core',
                    'scripts', 'gh_read.py')
_spec = importlib.util.spec_from_file_location('gh_read_script', TOOL)
gr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gr)  # by path: this test file has the same name

LIMIT = 30  # seconds per process
MAX_FILE = 20480 * 512  # bytes: `ulimit -f 20480`
REST = ['api', '--hostname', 'github.com', '--method', 'GET']
GRAPHQL = ['api', '--hostname', 'github.com', 'graphql', '-f']

STUB = r'''import json, os, sys
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'log.json'), 'w') as f:
    json.dump({'args': sys.argv[1:], 'env': dict(os.environ), 'stdin': sys.stdin.read()}, f)
print('answer')
sys.exit(7)
'''
START = r'''import importlib.util, sys
tool, stub = sys.argv[1:3]
spec = importlib.util.spec_from_file_location('gh_read_script', tool)
gr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gr)
gr.gh_command = lambda: [sys.executable, stub]
sys.exit(gr.main(sys.argv[3:]))
'''

QUERIES = [
    '{viewer{login}}',
    'query{viewer{login}}',
    'query Q($o:String!,$n:Int=5){repository(owner:$o,name:"x"){issues(first:$n){nodes{title}}}}',
    'query Q($a:[I!]={b:[{c:1.5e3}]}) @d(x:{y:-2}) {a{...F ...on Issue @include(if:true){id}}}\n'
    'fragment F on Issue{number}',
    'fragment F on Issue{number} query{a{...F}}',
    'query A{a} query B{b}',
    '# mutation{x}\n{a(q:"mutation{x}") mutation subscription(x:MUTATION){id}}',
    '{a(q:"a \\" } \\\\") b(q:"\\u007b # é")}',
    'query mutations{a}',
]
WRITES = [
    'mutation{a}', ' ,\n mutation M($x:I!){a(i:$x){id}}', '# a query\nmutation{a}',
    '#{\nmutation{a}', 'query{a} mutation{b}', '{a(q:"}")}mutation{b}',
    'fragment F on X{a} mutation{b}', 'query A{a} mutation B{b}', 'subscription{a}',
    '{a} subscription S{b}', 'query{a(q:"\\"")} mutation{b}', '{a(q:"\\\\")} mutation{b}',
    '{a(q:"#")} mutation{b}', '{a}#\nmutation{b}', 'query A mutation{b}',
    '\ufeffmutation{b}', '{a}\ufeffmutation{b}',
]
UNREADABLE = [
    '', ' ', '# only a comment', 'fragment F on X{a}', 'query', 'query{a', '{a}}', '{a(b:[1)]}',
    '{a(q:"x)}', '{a(q:"\\q")}', '{a(q:"x\ny")}', '{a(q:"""x""")}', '# """\n{a}',
    '# x\rmutation{a}\n{b}', '# x\u2028mutation{a}\n{b}', '{a\x00}', '{a(n:1x)}', "{a(q:'x')}",
    'Mutation{a}', 'type T{a:I}', 'extend type T{a:I}', 'schema{mutation:M}', '{a} {b} c',
    '@/tmp/x.graphql', '\u00a0{a}', '{\u00e9}',
]


def taken(*argv):
    return gr.gh_arguments(list(argv))


class Taken(unittest.TestCase):
    def test_paths(self):
        for argv, rest in (
                (['rate_limit'], ['rate_limit']),
                (['/repos/o/r/issues/5'], ['/repos/o/r/issues/5']),
                (['repos/{owner}/{repo}/commits/{branch}'],
                 ['repos/{owner}/{repo}/commits/{branch}']),
                (['repos/o/r/compare/a...b', '--paginate'],
                 ['--paginate', 'repos/o/r/compare/a...b']),
                (['rate_limit', '-q', '.rate.limit'], ['rate_limit', '--jq=.rate.limit']),
                (['--jq', '.[] | .environment', 'x/y'], ['x/y', '--jq=.[] | .environment']),
                (['search/issues?q=repo:{owner}/{repo} "a b" created:>=2026-12-01&per_page=5'],
                 ['search/issues?q=repo%3A{owner}/{repo}%20%22a%20b%22%20created%3A%3E=2026-12-01'
                  '&per_page=5']),
                (['x?q=a%20b+c%&u=https://e.example/#h{x}'],
                 ['x?q=a%20b+c%25&u=https%3A//e.example/%23h%7Bx%7D'])):
            with self.subTest(argv=argv):
                self.assertEqual(taken(*argv), REST + rest)

    def test_queries(self):
        for query in QUERIES:
            with self.subTest(query=query):
                self.assertEqual(taken('graphql', '-f', 'query=' + query),
                                 GRAPHQL + ['query=' + query])
        self.assertEqual(
            taken('graphql', '-F', 'n=5', '-f', 'query={a}', '-f', 'at=@x', '-F', 'o={owner}',
                  '--jq', '.data'),
            GRAPHQL + ['query={a}', '-f', 'at=@x', '-F', 'n=5', '-F', 'o={owner}', '--jq=.data'])

    def test_query_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'q.graphql')

            def write(data):
                with open(path, 'wb') as f:
                    f.write(data)
                return 'query=@' + path
            self.assertEqual(taken('graphql', '-F', write(b'\xef\xbb\xbf# all\r\nquery{a}\r\n')),
                             GRAPHQL + ['query=# all\nquery{a}\n'])
            for data in (b'mutation{a}', b'{a}\r\nmutation{b}', b'# x\rmutation{a}\n{b}',
                         b'TOKEN=s3cret', b'\xff\xfe{a}', b'{a}' + b' ' * 100_000):
                with self.subTest(data=data[:20]), self.assertRaises(gr.Refused) as caught:
                    taken('graphql', '-F', write(data))
                self.assertNotIn('s3cret', str(caught.exception))
            write(b'{a}')
            for value in ('@' + tmp, '@' + path + 'x', '@-', path, 'x' + path):
                with self.subTest(value=value), self.assertRaises(gr.Refused):
                    taken('graphql', '-F', 'query=' + value)


class RefusedCalls(unittest.TestCase):
    def refused(self, *argv):
        with self.subTest(argv=argv), mock.patch.object(gr.subprocess, 'run') as run, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(gr.main(list(argv)), 2)
            run.assert_not_called()
            self.assertTrue(err.getvalue().startswith('refused: '), err.getvalue())

    def test_documents(self):
        for text in WRITES + UNREADABLE:
            self.refused('graphql', '-f', 'query=' + text)

    def test_graphql_calls(self):
        q = 'query={a}'
        for argv in ([], ['-F', q], ['-f', q, '-f', q], ['-f', q, '-F', 'query=@x'],
                     ['-f', q, '-f', 'operationName=B'], ['-f', q, '-F', 'v=@/etc/hosts'],
                     ['-f', q, '-f', 'v'], ['-f', q, '-f', 'v[]=1'], ['-f', q, '-f', '=1'],
                     ['-f', q, '-f', 'v=1', '-F', 'v=2'], ['-f', q, '--paginate'],
                     ['-f', q, 'repos/o/r']):
            self.refused('graphql', *argv)

    def test_options(self):
        for option in (['-X', 'GET'], ['-X', 'DELETE'], ['-XPOST'], ['--method', 'PATCH'],
                       ['--method=PUT'], ['-f', 'a=b'], ['-F', 'a=b'], ['-fa=b'],
                       ['--field', 'a=b'], ['--raw-field=a=b'], ['--input', 'x'], ['--input=-'],
                       ['-H', 'X-HTTP-Method-Override: DELETE'], ['--header=a: b'],
                       ['--hostname', 'e.example'], ['--cache', '1h'], ['--template', '{{.}}'],
                       ['-t', 'x'], ['-i'], ['--include'], ['--verbose'], ['--slurp'], ['--silent'],
                       ['--pag'], ['--preview', 'x'], ['extra'], ['--', '-XDELETE']):
            self.refused('repos/o/r/issues/5', *option)

    def test_paths(self):
        for path in ('', 'https://api.github.com/user', 'http://e.example/x', '//e.example/x',
                     'a//b', '-5', '-XDELETE', '--method=DELETE', '/-x y', 'repos/{x}/r', 'a/../b', './a',
                     'a b', 'a#b', '/graphql',
                     'graphql?query={a}', 'GraphQL', 'a\nb', 'a\\b', '?q=x'):
            self.refused(path)

    def test_environment_through_jq(self):
        for jq in ('env', '$ENV', '$ENV.GH_TOKEN', 'env.PATH', '"\\(env|keys)"', '.a|env|.b',
                   '[$ENV]', '$ ENV'):
            self.refused('rate_limit', '--jq', jq)

    def test_address(self):
        # put together here, so that no address stands in this file
        address = 'someone' + '@' + 'company.example'
        self.refused('search/users?q=' + address)
        self.refused('search/users?q=' + address.replace('@', '%40'))
        self.refused('graphql', '-f', 'query={a(q:"%s")}' % address)
        self.refused('graphql', '-f', 'query={a(q:"%s")}' % address.replace('@', '\\u0040'))
        self.refused('graphql', '-f', 'query={a}', '-f', 'v=' + address)
        self.assertEqual(taken('search/code?q=pkg@1.2.3')[-1], 'search/code?q=pkg%401.2.3')

    def test_next_step(self):
        # a refusal of an environment read or an address never points to another command
        for argv, write in ((['x', '--jq', 'env'], False), (['x?q=a' + '@' + 'b.example'], False),
                            (['x', '-XPOST'], True), (['graphql', '-f', 'query=mutation{a}'], True)):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(gr.main(argv), 2)
                self.assertEqual('gh api' in err.getvalue(), write, err.getvalue())


def process(command, env):
    """(exit code, stdout, stderr) of a process that ends within LIMIT, its children too."""
    posix = os.name == 'posix'

    def limit():
        import resource
        resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_FILE, MAX_FILE))
    p = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, start_new_session=posix,
                         preexec_fn=limit if posix else None)
    try:
        out, err = p.communicate(timeout=LIMIT)
        return p.returncode, out, err
    except subprocess.TimeoutExpired:
        if posix:
            os.killpg(p.pid, signal.SIGKILL)
        else:
            p.kill()
        p.communicate()
        raise


class StandIn(unittest.TestCase):
    def test_what_gh_gets(self):
        with tempfile.TemporaryDirectory() as tmp:
            stub, start = os.path.join(tmp, 'stub.py'), os.path.join(tmp, 'start.py')
            log = os.path.join(tmp, 'log.json')
            for path, text in ((stub, STUB), (start, START)):
                with open(path, 'w') as f:
                    f.write(text)
            env = dict(os.environ, GH_TOKEN='t', GH_HOST='e.example', GH_DEBUG='api', PAGER='x',
                       GH_REPO='e.example/o/r', GIT_DIR='x', AWS_SECRET_ACCESS_KEY='s')
            query = 'query=query($o:String!){a(q:"$(x) `y` \'z\'")}'
            for argv, args in ((['x?q=a "b" $c'], REST + ['x?q=a%20%22b%22%20%24c']),
                               (['graphql', '-f', query, '-f', 'o=a b'],
                                GRAPHQL + [query, '-f', 'o=a b'])):
                with self.subTest(argv=argv):
                    code, out, err = process([sys.executable, start, TOOL, stub, *argv], env)
                    self.assertEqual((code, out.strip(), err), (7, 'answer', ''))
                    with open(log) as f:
                        got = json.load(f)
                    os.remove(log)
                    self.assertEqual((got['args'], got['stdin']), (args, ''))
                    self.assertEqual(got['env']['GH_TOKEN'], 't')
                    self.assertFalse({'GH_HOST', 'GH_DEBUG', 'PAGER', 'GH_REPO', 'GIT_DIR',
                                      'AWS_SECRET_ACCESS_KEY'} & set(got['env']))
            code, out, err = process([sys.executable, start, TOOL, stub, 'graphql', '-f',
                                      'query=mutation{a}'], env)
            self.assertEqual((code, out, os.path.exists(log)), (2, '', False))
            self.assertIn('refused: the document holds a mutation', err)

    @unittest.skipUnless(os.name == 'posix', 'a stand-in gh on PATH is a shebang script')
    def test_gh_from_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            gh = os.path.join(tmp, 'gh')
            with open(gh, 'w') as f:
                f.write('#!%s\n%s' % (sys.executable, STUB))
            os.chmod(gh, 0o755)
            command = [sys.executable, TOOL, 'rate_limit']
            self.assertEqual(process(command, dict(os.environ, PATH=tmp))[0], 7)
            with open(os.path.join(tmp, 'log.json')) as f:
                self.assertEqual(json.load(f)['args'], REST + ['rate_limit'])
            code, _, err = process(command, dict(os.environ, PATH=os.path.join(tmp, 'none')))
            self.assertEqual((code, 'gh is not installed' in err), (2, True))


if __name__ == '__main__':
    unittest.main(verbosity=1)
