#!/bin/sh
# ./release.sh <version> <notes>
#   e.g. ./release.sh 1.1 "- design-fixture: new rib check"
# BIXL Skills ships as ONE plugin zip, named BIXL-skills-<version>.zip. This builds it, repoints the README
# download link at it, tags bixl-skills-v<version>,
# and publishes a release with the zip attached and the per-skill versions appended
# to the notes. Bump each changed skill's description stamp ("v1.16 · ...") first.
# Run each skill's tests first: python -m unittest discover -s tests
set -e
version=$1; notes=$2
[ -n "$notes" ] || { echo "usage: ./release.sh <version> <notes>" >&2; exit 1; }
tag="bixl-skills-v$version"
./build-plugin.sh "$version"
sed -i.bak -E "s#^  <a href=\"[^\"]*\"><b>Download[^<]*</b></a>#  <a href=\"../../releases/download/$tag/BIXL-skills-$version.zip\"><b>Download BIXL-skills-$version.zip</b></a>#" README.md && rm -f README.md.bak
git commit -q -m "Release $tag: README download link, plugin.json version" README.md .claude-plugin/plugin.json
git push -q origin HEAD
git tag -a "$tag" -m "BIXL Skills $version"
git push -q origin "$tag"
printf '%s\n\n### Skill versions\n%s\n' "$notes" "$(cat dist/skills.md)" > dist/notes.md
gh release create "$tag" "dist/BIXL-skills-$version.zip" --title "BIXL Skills $version" --notes-file dist/notes.md
