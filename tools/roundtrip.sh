#!/usr/bin/env bash
# Write and undo real tags with a built program.
#
#   tools/roundtrip.sh ./dist/sortiton
#   tools/roundtrip.sh /tmp/wheel-test/bin/sortiton
#
# The smoke tests of the release only start the program and read a folder; they
# never prove that the bundled tag writer works. This script builds a real audio
# file with ffmpeg, cleans its tags, checks the result with ffprobe and undoes
# the run again - so a missing mutagen, a broken ffmpeg call or a journal that
# cannot be replayed fails the release instead of the user.
#
# Needs ffmpeg and ffprobe on PATH. Everything happens in a temp dir; the
# settings, rules, logs and backups of the caller stay untouched.
set -euo pipefail

if [ $# -ne 1 ]; then
    printf 'usage: %s <sortiton-command>\n' "$(basename "$0")" >&2
    exit 2
fi

sortiton="$1"
if [ ! -e "$sortiton" ]; then
    printf 'not found: %s\n' "$sortiton" >&2
    exit 2
fi
# A checkout passes sortiton.py, which is not marked executable; a built
# program is. Both are started the same way from here on.
if [ ! -x "$sortiton" ]; then
    sortiton_cmd=(python3 "$sortiton")
else
    sortiton_cmd=("$sortiton")
fi

for tool in ffmpeg ffprobe; do
    command -v "$tool" >/dev/null 2>&1 || {
        printf '%s is required for the roundtrip\n' "$tool" >&2
        exit 2
    }
done

work="$(mktemp -d "${TMPDIR:-/tmp}/sortiton-roundtrip-XXXXXX")"
trap 'rm -rf "$work"' EXIT

export SORTITON_SETTINGS="$work/settings.ini"
export SORTITON_RULES="$work/my_rules.ini"
export SORTITON_LOG_DIR="$work/logs"
export SORTITON_BACKUP_DIR="$work/backups"
unset SORTITON_LANG

music="$work/music"
mkdir -p "$music"
track="$music/track.mp3"

# A messy artist tag: the cleanup collapses the double space.
ffmpeg -v error -f lavfi -i "sine=frequency=440:duration=0.3" \
    -metadata artist="  the  artist " -metadata title="a song" \
    -metadata album="an album" -metadata genre="Rock" -metadata track="1/11" \
    -y "$track"

tag() {
    ffprobe -v error -show_entries "format_tags=$1" -of default=nw=1:nk=1 "$track"
}

fail() {
    printf 'FAIL: %s\n' "$1" >&2
    printf '  artist now: %s\n' "$(tag artist)" >&2
    exit 1
}

printf '== write ==\n'
"${sortiton_cmd[@]}" tags "$music" --apply
[ "$(tag artist)" = "the artist" ] || fail "the artist tag was not cleaned"
[ "$(tag title)" = "a song" ] || fail "the title tag was lost"
printf '   artist: %s\n' "$(tag artist)"

printf '== undo ==\n'
"${sortiton_cmd[@]}" restore --apply
[ "$(tag artist)" = "the  artist" ] || fail "the undo did not restore the tag"
printf '   artist: %s\n' "$(tag artist)"

printf 'roundtrip ok: %s\n' "$sortiton"
