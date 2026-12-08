#!/bin/sh
# ./build-plugin.sh [version]  ->  dist/BIXL-skills-<version>.zip
# One Claude plugin zip holding every skill folder (any dir with SKILL.md).
# Layout: .claude-plugin/plugin.json + skills/<name>/ at the zip root.
set -e
cd "$(dirname "$0")"
# .claude-plugin/plugin.json is the one version source (marketplace, zip, upload).
# A version argument (MAJOR.MINOR) writes <version>.0 into it; none reads it.
stage=$(mktemp -d)
mkdir -p "$stage/.claude-plugin" "$stage/skills" dist
version=$(python3 - "${1:-}" "$stage" <<'PY'
import glob, json, os, sys
p = '.claude-plugin/plugin.json'; m = json.load(open(p))
if sys.argv[1]:
    m['version'] = sys.argv[1] + '.0'
    with open(p, 'w') as f: json.dump(m, f, indent=2); f.write('\n')
listed = sorted(s[2:] for s in m['skills'])
found = sorted(os.path.dirname(f) for f in glob.glob('*/SKILL.md'))
if listed != found: sys.exit(f'plugin.json skills {listed} != skill folders {found}')
del m['skills']  # the zip keeps skills under skills/, found by default
with open(sys.argv[2] + '/.claude-plugin/plugin.json', 'w') as f: json.dump(m, f, indent=2); f.write('\n')
print(m['version'].rsplit('.', 1)[0])
PY
)
out="dist/BIXL-skills-$version.zip"
for f in */SKILL.md; do
  d=$(dirname "$f"); cp -R "$d" "$stage/skills/$d"
done
rm -f "$out"
(cd "$stage" && zip -qr "$OLDPWD/$out" . -x '*__pycache__*' '*.pyc' '*.DS_Store' '*.fixture-cache*')
# Skill version list for release notes (version stamp from each SKILL.md description).
for f in */SKILL.md; do
  v=$(grep -m1 -oE '^description: "?v[0-9.]+' "$f" | grep -oE 'v[0-9.]+$' || true)
  echo "- $(dirname "$f") ${v:-unversioned}"
done > dist/skills.md
# Same versions into the README skill table's Version column.
while read -r _ name v; do
  sed -i.bak -E "s#^(\| [^|]*\*\*$name\*\* \| )[^|]*\|#\1${v} |#" README.md && rm -f README.md.bak
done < dist/skills.md
echo "$out ($(ls "$stage/skills" | wc -l | tr -d ' ') skills, $(du -h "$out" | cut -f1))"
