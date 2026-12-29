#!/usr/bin/env bash
# Link this checkout and a site config into a blog workspace, so the workflows find their tools at
# <workspace>/tools/... and the config at <workspace>/blog-config/site.yaml.
#
# Usage (Git Bash on Windows, or any Unix shell):
#   ./setup.sh <workspace> <config dir, or its site.yaml>
#   ./setup.sh ~/blog-ws examples/acme               # the fictional example config
# Existing links are left alone (delete one by hand to repoint it). Several workspaces can share one checkout,
# and one workspace can be pointed at another checkout (e.g. a git worktree of this repo) for testing.
set -e
ws=$(mkdir -p "${1:?workspace dir}" && cd "$1" && pwd)
cfg=${2:?config dir or site.yaml}
[ -f "$cfg" ] && cfg=$(dirname "$cfg")
cfg=$(cd "$cfg" && pwd)
[ -f "$cfg/site.yaml" ] || { echo "no site.yaml in $cfg (start from config/site.example.yaml)"; exit 1; }
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$ws/.claude" "$ws/tools" "$ws/docs" "$ws/work" "$ws/worktrees"

link() {  # link <target> <link path>
  if [ -e "$2" ]; then echo "exists, skipped: $2"; return; fi
  if command -v cygpath >/dev/null; then  # Windows: directory junctions need no admin rights
    powershell -NoProfile -Command "New-Item -ItemType Junction -Path '$(cygpath -w "$2")' -Target '$(cygpath -w "$1")' | Out-Null"
  else
    ln -s "$1" "$2"
  fi
  echo "linked $2 -> $1"
}
for d in .claude/workflows tools/blog-pipeline tools/blog-lint docs/blog; do link "$here/$d" "$ws/$d"; done
link "$cfg" "$ws/blog-config"

command -v python >/dev/null || { echo "need a \"python\" command (Python 3.11+); on macOS/Linux with only python3: alias python=python3 or install python-is-python3"; exit 1; }
site=$(python -c "import sys,yaml; print((yaml.safe_load(open(sys.argv[1], encoding='utf-8')).get('site') or {}).get('repo', ''))" "$cfg/site.yaml")
[ -n "$site" ] && [ ! -d "$ws/$site" ] && echo "next: clone your site repo into $ws/$site"
[ -f "$ws/.env" ] || echo "next: copy $here/.env.example to $ws/.env and fill it in"
echo "then: cd $ws && claude   (check: python tools/blog-pipeline/config.py)"
