#!/bin/sh
# ./build-plugin.sh [version]  ->  dist/BIXL-skills-<version>.zip
# One Claude plugin zip holding every skill folder (any dir with SKILL.md).
# Layout: .claude-plugin/plugin.json + skills/<name>/ at the zip root.
set -e
cd "$(dirname "$0")"
version=${1:-1.0}   # MAJOR.MINOR
stage=$(mktemp -d); out="dist/BIXL-skills-$version.zip"
mkdir -p "$stage/.claude-plugin" "$stage/skills" dist
for f in */SKILL.md; do
  d=$(dirname "$f"); cp -R "$d" "$stage/skills/$d"
done
cat > "$stage/.claude-plugin/plugin.json" <<JSON
{
  "name": "bixl-skills",
  "version": "$version.0",
  "description": "BIXL Skills (Backwell IXL): costing, CAD design, drawings, fixtures, backbar, ICL, PFC, SOP, CAD compare"
}
JSON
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
