#!/usr/bin/env python3
"""Read GitHub's API; this script has no way to write.

Usage: python3 gh_read.py <path>[?<query string>] [--paginate] [--jq <expression>]
       python3 gh_read.py graphql (-f query=<text> | -F query=@<file>)
                                  [-f|-F <variable>=<value>]... [--jq <expression>]

It takes a small part of `gh api`'s own command line, so a read that `gh api` would make changes
only its first words. `gh api` can write and delete, so it gets no standing permission; this script
may have one (docs/install.md), because of what it starts (#293). That is one of two calls, as an
argument list, never through a shell:

  gh api --hostname github.com --method GET <path>
  gh api --hostname github.com graphql -f query=<document> ...

- The path is a path, never a URL. Characters a URL cannot hold are encoded in the query string:
  `gh_read.py 'search/issues?q=repo:o/r is:open&per_page=50'`. `{owner}`, `{repo}` and `{branch}`
  are filled in by gh.
- The document is sent only when every definition in it is a `query` or a `fragment`
  (`check_document`). A block string, a control character, a bracket that does not close: what its
  reader does not know is refused, and the text that was checked is the text that is sent.
- Every other option of `gh api` is refused: a method, a body, a header, a host, a field on a path.
- gh gets only the environment variables in KEPT, and an expression with the word `env` is refused,
  because gh's jq reads the environment, a token included.
- An e-mail address in what would be sent is refused, also percent-encoded or with a `\\u` escape:
  the personal-data guard, which asks about it, judges `gh` calls and not this script. It takes
  an image name with `@2x` for one, and does not know the user's name; the caller does.

Exit: 2 with `refused: ...` on stderr when nothing was sent, else gh's own exit code.
Test: python3 tests/gh_read.py.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
from urllib.parse import quote, unquote

HOST = "github.com"
MAX_DOCUMENT = 100_000  # characters
KEPT = {
    "PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE",
    "GH_TOKEN", "GITHUB_TOKEN", "GH_CONFIG_DIR", "XDG_CONFIG_HOME",  # gh's login
    "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS",  # the keyring that holds it on Linux
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR",
    "SYSTEMROOT", "SYSTEMDRIVE", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA",
    "LOCALAPPDATA", "PROGRAMDATA", "TEMP", "TMP", "PATHEXT",  # Windows
}
PLACEHOLDER = r"\{(?:owner|repo|branch)\}"
SEGMENT = r"(?:[A-Za-z0-9._~%:@+,=-]|" + PLACEHOLDER + ")+"
PATH = re.compile(r"/?(?!-)" + SEGMENT + "(?:/" + SEGMENT + ")*")
QUERY_PART = re.compile(PLACEHOLDER + r"|%[0-9A-Fa-f]{2}|[A-Za-z0-9._~&=+,/-]|(.)", re.S)
VARIABLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
RESERVED = ("query", "operationName")  # gh sends these beside the variables, not among them
ADDRESS = re.compile(r"[\w.+-]@(?:[\w-]+\.)+[A-Za-z]{2}")
ESCAPE = re.compile(r"\\u([0-9A-Fa-f]{4})")
A_WRITE = "; a write is a `gh api` call, and only on the user's word"

TOKEN = re.compile(r"""
    (?P<skip>[ \t\n,]+|\#[^\n]*)
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<number>-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?(?![A-Za-z0-9_.]))
  | (?P<string>"(?:[^"\\\n]|\\["\\/bfnrt]|\\u[0-9A-Fa-f]{4})*")
  | (?P<mark>\.\.\.|[!$()\[\]{}:=@|])
""", re.X)
CONTROL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff]")
CLOSES = {")": "(", "]": "[", "}": "{"}


class Refused(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refused(message + A_WRITE)


def check_document(text):
    """Raises Refused unless every definition of the GraphQL document is a query or a fragment."""
    if CONTROL.search(text) or '"""' in text:
        raise Refused("the document holds a block string or a control character")
    opened, heading, queries, at = [], False, 0, 0
    while at < len(text):
        token = TOKEN.match(text, at)
        if not token:
            raise Refused(f"the document cannot be read at character {at + 1}")
        at = token.end()
        word = token.group()
        if token.lastgroup == "skip":
            continue
        if not opened:  # outside every bracket: a definition begins, or its heading goes on
            if word in ("mutation", "subscription"):
                raise Refused(f"the document holds a {word}" + A_WRITE)
            if not heading:
                if word not in ("query", "fragment", "{"):
                    raise Refused("a definition in the document is not a query or a fragment")
                heading = True
                queries += word != "fragment"
        if token.lastgroup != "mark":
            continue
        if word in CLOSES.values():
            opened.append(word)
        elif word in CLOSES:
            if not opened or opened.pop() != CLOSES[word]:
                raise Refused("the brackets of the document do not match")
            if word == "}" and not opened:
                heading = False  # the selection set closed, and the definition with it
    if heading or not queries:  # an open bracket is part of a heading that goes on
        raise Refused("the document is not complete, or holds no query")


def read_document(path):
    try:
        if not os.path.isfile(path) or os.path.getsize(path) > 4 * MAX_DOCUMENT:
            raise Refused("the query file is missing, not a plain file or too large")
        with open(path, encoding="utf-8-sig", newline="") as f:
            return f.read()
    except (OSError, ValueError):  # never the file's text in a message
        raise Refused("the query file cannot be read as UTF-8 text")


def no_address(text):
    text = ESCAPE.sub(lambda m: chr(int(m[1], 16)), unquote(text))
    if ADDRESS.search(text):
        raise Refused("what would be sent holds an e-mail address, which leaves this machine only "
                      "when the user confirms it")


def rest_call(path, paginate):
    where, mark, query = path.partition("?")
    if (not PATH.fullmatch(where) or {".", ".."} & set(where.split("/"))
            or where.strip("/").lower() == "graphql"):
        raise Refused("the path is not a plain API path such as repos/{owner}/{repo}/pulls")
    no_address(path)
    query = QUERY_PART.sub(lambda m: quote(m[1], safe="") if m[1] else m[0], query)
    return ["--method", "GET", *(["--paginate"] if paginate else []), where + mark + query]


def graphql_call(raw, typed):
    document, sent, names = None, [], set()
    for flag, field in [("-f", f) for f in raw] + [("-F", f) for f in typed]:
        name, equals, value = field.partition("=")
        if not equals or not VARIABLE.fullmatch(name) or name in names:
            raise Refused("a field is not <name>=<value>, or a name stands twice")
        names.add(name)
        if name == "query":
            if flag == "-F" and not value.startswith("@"):
                raise Refused("give the text of a query with -f, a file with -F query=@<file>")
            document = read_document(value[1:]) if flag == "-F" else value
            continue
        if name in RESERVED:
            raise Refused(f"{name} is not taken: send a document with the one query to run")
        if flag == "-F" and value.startswith("@"):
            raise Refused("a variable is not read from a file")
        no_address(value)
        sent += [flag, field]
    if document is None:
        raise Refused("no query: -f query=<text> or -F query=@<file>")
    document = document.replace("\r\n", "\n")
    if len(document) > MAX_DOCUMENT:
        raise Refused(f"the document is longer than {MAX_DOCUMENT} characters")
    check_document(document)
    no_address(document)
    return ["graphql", "-f", "query=" + document, *sent]


def gh_arguments(argv):
    """The arguments for gh, or Refused."""
    parser = Parser(prog="gh_read.py", allow_abbrev=False, description=__doc__,
                    formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path")
    parser.add_argument("--paginate", action="store_true")
    parser.add_argument("-q", "--jq")
    parser.add_argument("-f", "--raw-field", action="append", default=[])
    parser.add_argument("-F", "--field", action="append", default=[])
    args = parser.parse_args(argv)
    if args.path == "graphql":
        if args.paginate:
            raise Refused("--paginate is for a path; page a query with its own cursor")
        call = graphql_call(args.raw_field, args.field)
    elif args.raw_field or args.field:
        raise Refused("a path takes no field: write it in the query string, "
                      "'search/issues?q=is:open&per_page=50'")
    else:
        call = rest_call(args.path, args.paginate)
    if args.jq is not None:
        if re.search(r"\benv\b", args.jq, re.I):
            raise Refused("the jq expression names env, which reads the environment, a token "
                          "included; leave it out, here and in any other command")
        call.append("--jq=" + args.jq)
    return ["api", "--hostname", HOST, *call]


def gh_command():
    found = shutil.which("gh")
    if not found or (os.name == "nt" and not found.lower().endswith(".exe")):
        raise Refused("gh is not installed")  # a .cmd file would start a shell
    if os.name == "nt" and os.path.dirname(os.path.abspath(found)) == os.getcwd():
        raise Refused("the gh found is a file of the working folder")  # Windows looks there first
    return [found]


def gh_environment():
    kept = {k: v for k, v in os.environ.items() if k.upper() in KEPT}
    return {**kept, "GH_PAGER": "cat", "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1"}


def main(argv=None):
    try:
        call = gh_arguments(sys.argv[1:] if argv is None else argv)
        return subprocess.run(gh_command() + call, stdin=subprocess.DEVNULL,
                              env=gh_environment()).returncode
    except Refused as reason:
        print(f"refused: {reason}. Nothing was sent.", file=sys.stderr)
    except (OSError, ValueError) as error:
        print(f"refused: gh could not be started ({type(error).__name__}). Nothing was sent.",
              file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
