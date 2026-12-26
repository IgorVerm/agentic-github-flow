"""The `gh api` calls the git guard's --claude mode passes and asks about (#282).

Protects: none: the cases of tests/git_guard.py and tests/claude_permissions.py, which name what
  they protect

READS are provably reads and pass; WRITES write, or are not provably a read, and ask. NET are the
writes the policy's own ask rules still catch when the hook does not run. tests/git_guard.py runs
the hook on READS and WRITES; tests/claude_permissions.py checks the policy's rules against all
three. Every repository, id and text is made up. Nothing here calls GitHub.
"""
QUERY = 'query{repository(owner:"octo",name:"demo"){issue(number:7){title body}}}'

READS = [
    # no method, field or --input: a GET, which the rules never asked about
    'gh api repos/octo/demo/pulls', 'gh api user --jq .login', 'gh api repos/octo/demo/pulls/$n',
    'gh api "repos/{owner}/{repo}/pulls" -q ".[0]"', 'gh api --paginate repos/octo/demo/issues | wc -l',
    'gh api "$url"', "gh api -H 'Accept: application/vnd.github.raw+json' repos/octo/demo/readme",
    # graphql with one literal query
    "gh api graphql -f query='%s'" % QUERY,
    "gh api graphql -f 'query=%s'" % QUERY, "gh api graphql -F query='%s'" % QUERY,
    "gh api graphql -fquery='{viewer{login}}'", "gh api graphql --raw-field query='{viewer{login}}'",
    "gh api graphql --raw-field=query='{viewer{login}}' --jq .data",
    "gh api graphql --field 'query={viewer{login}}'", "gh api -f query='{viewer{login}}' graphql",
    'gh api graphql -f query="query{repository(owner:\\"octo\\",name:\\"demo\\"){id}}" --jq .data',
    'gh api graphql -f query="query(\\$n:Int!){repository(owner:\\"o\\",name:\\"d\\"){issue(number:\\$n){id}}}"'
    ' -F n=7',
    "gh api graphql -F owner='{owner}' -F name='{repo}' -f query='query($owner:String!,$name:String!)"
    "{repository(owner:$owner,name:$name){a:issue(number:1){...f}}} fragment f on Issue{title}'",
    "gh api graphql -f query='query($q:String!){search(type:ISSUE,query:$q,first:5){issueCount}}' "
    "-f q='two words'",
    "gh api graphql --paginate --slurp -f query='\n  query($endCursor: String) {\n    viewer { "
    "login } # a mutation in a comment\n  }\n' | jq length",
    "gh api graphql -f query='query Named @x(a: {b: 1}) { viewer { login } }'",
    # the words of a write inside a string, a field name, a jq text
    "gh api graphql -f query='{search(type:ISSUE,query:\"mutation { x }\",first:1){issueCount}}'",
    "gh api graphql -f query='{a(b:\"\"\"mutation{x} \\\"\"\" }\"\"\"){id}}'",
    "gh api graphql -f query='{__schema{queryType{name}}}' --jq '.data | \"mutation\"'",
    "gh api graphql -f query='query A{a{id}} query B{b{id}}' -f operationName=B",
    # a computed value of an option that writes nothing, alone
    'gh api user -q"$jq"', 'gh api user --jq="$jq" --paginate', 'gh api user -H "$h" --jq .login',
    # REST with an explicit GET
    'gh api -X GET rate_limit --jq .rate.limit', 'gh api -XGET rate_limit',
    'gh api --method GET search/issues -f q=x -f per_page=100',
    "gh api --method=GET search/issues -f q='repo:octo/demo in:title -X POST'",
    'gh api repos/octo/demo/issues/7/comments --method GET -f per_page=100 -F page=2',
    # inside other text
    "cd /r && gh api graphql -f query='{viewer{login}}'; echo ok",
    "for i in 1 2; do gh api -X GET search/issues -f q=x; done",
    "x=$(gh api graphql -f query='{viewer{login}}' --jq .data)", "env A=b gh api -X GET rate_limit",
    "bash -c 'gh api -X GET rate_limit'", "timeout 60 gh api graphql -f query='{viewer{login}}'",
    # text about a write that runs nothing
    'git commit -m "gh api -X POST repos/octo/demo/issues is asked"', "echo ok # gh api -X POST x",
    "gh issue comment 7 --body 'use gh api x -f a=b'",
    'gh api "$e"', 'gh api "repos/$r/pulls" --jq "$q"', 'gh api repos/$r/pulls/$n --paginate',
    'gtimeout 5 gh api rate_limit', 'gh api "repos/{owner}/{repo}/pulls" --jq "[.[]|{number,title}]"',
    'gh api -X=GET rate_limit', 'gh api -- rate_limit', 'gh issue list --label api',
    'gh "$S" list --limit 5',
    "cat > notes.md <<'EOF'\nRun gh api -X POST repos/octo/demo/issues -f title=x\nEOF",
    "git commit -F - <<'EOF'\nThe rule for gh api * -f * is gone\nEOF",
    # another command's flags are not this call's
    "echo ok; gh api user | cut -f 1; [ -f x ]", "gh workflow run x.yml -f a=b",
]

MUTATION = 'mutation{addStar(input:{starrableId:"R_1"}){clientMutationId}}'
WRITES = [
    # graphql that is not only queries
    "gh api graphql -f query='%s'" % MUTATION, "gh api graphql -f query='  \n\t%s'" % MUTATION,
    "gh api graphql -f query='# query{viewer{login}}\n%s'" % MUTATION,
    "gh api graphql -f query=',,%s'" % MUTATION,
    "gh api graphql -f query='mutation Query($a:ID!){addStar(input:{starrableId:$a}){id}}' -f a=R_1",
    "gh api graphql -f query='query A{viewer{login}} %s' -f operationName=B" % MUTATION,
    "gh api graphql -f query='{viewer{login}}%s'" % MUTATION,
    "gh api graphql -f query='fragment f on User{id} %s'" % MUTATION,
    "gh api graphql -f query='subscription{x{id}}'",
    "gh api graphql -f query='{a(b:\"\\\"\"){id}} %s #\"'" % MUTATION,
    "gh api graphql -f query='{a(b:\"\"\"\\\"\"\"\"\"\"){id}} %s'" % MUTATION,
    'gh api graphql -f query="mutation{addStar(input:{starrableId:\\"R_1\\"}){id}}"',
    # a query the guard cannot read to its end, or that is none
    "gh api graphql -f query='{viewer{login}'", "gh api graphql -f query='{a(b:\"x){id}}'",
    "gh api graphql -f query='\"\"\"text\"\"\" {viewer{login}}'", "gh api graphql -f query='{a)}'",
    "gh api graphql -f query='#\r\"\"\"\n%s\n#\"\"\"\n{a}'" % MUTATION,
    "gh api graphql -f query='{a} # x\r%s'" % MUTATION, "gh api graphql -f query='[a]'",
    "gh api graphql -f query='query Q mutation{a}'", "gh api graphql -f query='query \"x\" {a}'",
    "gh api graphql -f query='{a} query B'",
    # a method or field from an array, a brace expansion or a computed word
    'args=(-X PATCH -f state=closed); gh api repos/o/r/issues/7 "${args[@]}"',
    'gh api repos/o/r/issues/7 "${args[@]}"', 'gh api x "${a[*]}"', 'gh api x "$@"',
    'gh api repos/o/r/issues {-f,title=x}', 'gh api repos/o/r/issues "$flag" title=x',
    'gh api x "-$f" title=x', 'gh api x "-i$f"', 'gh api x "--$o" title=x', 'gh $sub x -f a=b',
    'gh "$s" x -XPOST', 'f() { gh api x "$@"; }; f -X POST',
    'gh api repos/o/r/issues "${a[0]}" title=x', 'gh api repos/o/r/issues "${!n}" title=x',
    'for f do gh api repos/o/r/issues -f title="$f"; done',
    # a method or a field, and any computed word: also where the call would only read
    "gh api graphql -f query='query($q:String!){search(type:ISSUE,query:$q,first:5){issueCount}}' "
    '-f q="$text"', "gh api graphql -f query='query($n:Int!){x(n:$n){id}}' -F n=\"1$n\"",
    'gh api --method GET search/issues -f q="$q" -f per_page=100', 'gh api -X GET "repos/$r/pulls"',
    "for i in 1 2; do gh api -X GET search/issues -f q=\"$i\"; done", 'gh api -X GET x -H "$h"',
    "gh api graphql -f query='{viewer{login}}' --jq \"$jq\"",
    # in a text the reader is not certain of, a method or a field anywhere behind the call: a
    # separator may stand inside a substitution, or belong to a redirection
    'gh api repos/o/r/issues/comments/$(seq $((n+1)) | tail -1) --method=DELETE',
    'gh api repos/o/r/issues/$(seq $((n+1)) | tail -1)/comments -f body=x',
    'gh api repos/o/r/issues/`cat n | head -1`/comments 2>&1 -f body=x',
    'gh api "repos/o/r/issues/$((n+1))" >| out.json -XDELETE', 'gh api x/$[1|2] --field a=b',
    'gh api "${y/|/}" 2>| f -f "a=$b"', 'gh api `a\nb` >&2 --raw-field=a=b',
    'echo `date`; gh api user | cut -f 1; [ -f x ]',
    # a here-document that runs its substitutions, with a backslash-newline in it
    'cat <<E\n$(gh api x \\\n -f a=b)\nE', 'cat <<E\n$(gh \\\n api x -f a=b)\nE',
    'cat <<E\n`gh api x \\\n -XDELETE`\nE',
    # gh fills `{repo}` in a -F value
    "gh api graphql -F query='{a{repo}}'", "gh api graphql -F query='{a(b:\"{owner}\"){id}}'",
    # an option whose attached value is computed: the next word is no value of it
    'gh api repos/o/r/issues/7 -H"$accept" -XDELETE', 'gh api repos/o/r/issues -H"$accept" -f body=x',
    'gh api x -q"$jq" -f a=b', 'gh api x -t$tpl --field a=b', 'gh api x -p"$p" --method=PUT',
    'gh api x -iq"$jq" -XPATCH', 'gh api -XPOST x -q"$jq"', 'gh api x -H="$h" --input f.json',
    'gh api x -q"$a" "$b"', 'gh api x "-H$h" "-X$m"', 'gh api x --jq="$jq" -f a=b',
    # behind other programs that run one
    'npx gh api x -f a=b', 'op run -- gh api x -f a=b', 'direnv exec . gh api x -f a=b',
    'mise exec -- gh api x -f a=b',
    'gtimeout 5 gh api repos/o/r/issues -f title=x', 'setsid gh api x -X POST',
    'unbuffer gh api x -f a=b', 'xcrun gh api x -f a=b', 'watch gh api x -f a=b',
    'parallel gh api x -f a={} ::: b', 'parallel gh api -X GET x -f a={} ::: b',
    # an option gh does not list, alone or before one it does
    'gh api x -Z', 'gh api x -Z --jq .a', 'gh api x --new --jq .a', 'gh api x --new -q .a',
    'gh api x -X',
    "gh api graphql -f query='fragment f on User{id}'", "gh api graphql -f query=''",
    # the query is computed, comes from a file, or is there twice
    'gh api graphql -f query="$q"', 'gh api graphql -f query="$(cat q.graphql)"',
    'gh api graphql -f query="{viewer{$f}}"', 'gh api graphql -f "$field"',
    "gh api graphql -F query=@q.graphql", "gh api graphql -F query=@- < q.graphql",
    "gh api graphql -f query='{a}' -f query='%s'" % MUTATION, "gh api graphql -f a=b",
    "gh api graphql -f query='{a}' -f \"${k}=%s\"" % 'mutation{b}',
    "gh api graphql -f query='{a}' -f \"q$k=mutation{b}\"", "gh api graphql -f query='{a}' -f 'query[]=b'",
    # a value from a file or standard input, or one that may be
    "gh api graphql -f query='query($b:String){a(b:$b){id}}' -F b=@notes.md",
    "gh api graphql -f query='query($b:String){a(b:$b){id}}' -F b=\"$b\"",
    'gh api -X GET search/issues -F q=@q.txt', 'gh api graphql --input q.json',
    'gh api repos/octo/demo/issues --input -', 'gh api -X GET search/issues --input=q.json',
    # words that may be more than one, or a flag
    "gh api graphql -f query='{a}' $more", "gh api graphql -f query='{a}' \"$@\"",
    'gh api -X GET search/issues -f q=$q', 'gh api $args', 'gh api "$@"',
    "gh api graphql -f query='{a}' -f a={b,c}",
    # REST writes
    'gh api repos/octo/demo/issues/7/comments -f body=x', 'gh api repos/octo/demo/issues -F title=x',
    'gh api repos/octo/demo/issues --field title=x', 'gh api repos/octo/demo/issues --raw-field=title=x',
    'gh api -X POST repos/octo/demo/issues', 'gh api repos/octo/demo/issues/7 -X PATCH -f state=closed',
    'gh api -XPUT repos/octo/demo/x', 'gh api --method PUT repos/octo/demo/x',
    'gh api repos/octo/demo/x --method=PATCH', 'gh api -iXPOST repos/octo/demo/x',
    'gh api -X=POST repos/octo/demo/x', 'gh api -X "$m" repos/octo/demo/x', 'gh api -X get x -f a=b',
    'gh api -X GET repos/octo/demo/x -X POST', "gh api -X GET graphql -f query='%s'" % MUTATION,
    "gh api /graphql -f query='{a}'", "gh api \"$e\" -f query='{a}'", 'gh api -X GET x y -f a=b',
    "gh api -X GET x -H 'X-HTTP-Method-Override: PATCH'", 'gh api repos/octo/demo/x --new-flag POST',
    # another spelling of the command
    "/opt/homebrew/bin/gh api -X POST x", "g''h api -X POST x", "gh 'api' -X POST x",
    'gh -X POST api x', 'gh $sub -X POST x', '$pfx gh api -X POST x', 'gh api \\\n  -X POST x',
    'gh api x 2>&1 -X POST', 'GH_REPO=octo/demo gh api -X POST x',
    # behind a wrapper, in a string another program runs
    'env A=b gh api -X POST x', 'timeout 60 gh api x -f a=b', "bash -c 'gh api -X POST x'",
    "bash -c \"gh api graphql -f query='mutation{a}'\"", "eval 'gh api x -f a=b'",
    'echo "$(gh api -X POST x)"', 'cd /r && gh api -X POST x', '(gh api -X POST x)',
    'if true; then gh api -X POST x; fi', "trap 'gh api -X POST x' EXIT", 'echo `gh api -X POST x`',
    'f() { gh api x -f a=b; }; f', 'case x in x) gh api -X POST x;; esac',
    "echo $((1+1)); gh api graphql -f query='mutation{a}'", "gh api x --jq '.a|.b' -f a=\"`date`\"",
    # what xargs and find hand over becomes part of the call
    "ls | xargs -I{} gh api graphql -f query='{a(b:\"{}\"){id}}'", 'ls | xargs gh api -X GET x',
    'ls | env xargs env gh api -X GET x', 'find . -name x -exec gh api -X GET {} \\;',
    # a pipe and a here-document
    "echo 'gh api -X POST x' | sh", "printf 'gh api x -f a=b' | bash -s", "bash <<< 'gh api -X POST x'",
    "bash <<'EOF'\ngh api -X POST x\nEOF", "cat <<EOF\n$(gh api x -f a=b)\nEOF",
    "bash -c \"$(cat <<'EOF'\ngh api x -f a=b\nEOF\n)\"",
    "cat > x <<'EOF'\ngh api -X POST x\nEOF\nA=b ./x", "cat > x <<'EOF'\ngh api -X POST x\nEOF\ntime ./x",
    "cat > x.sh <<'EOF'\ngh api -X POST x\nEOF\nsh x.sh","cat > x <<'EOF'\ngh api -X POST x\nEOF\n./x",
]

NET = [
    'gh api -X POST repos/octo/demo/issues', 'gh api repos/octo/demo/issues/7 -X PATCH -f state=closed',
    'gh api --method PUT repos/octo/demo/x', 'gh api repos/octo/demo/x --method PATCH',
    'gh api repos/octo/demo/issues --input -',
    "gh api graphql -f query='%s'" % MUTATION,
]
