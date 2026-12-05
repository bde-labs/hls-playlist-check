# hls-playlist-check

Check one HLS playlist for RFC 8216 structure rules and for local-file URIs.

[![Checks](https://github.com/bde-labs/hls-playlist-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/hls-playlist-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing. Pass a file on your machine.
uvx --from git+https://github.com/bde-labs/hls-playlist-check hls-playlist-check path/to/playlist.m3u8

# Or install as a CLI command, then pass a local file
pipx install git+https://github.com/bde-labs/hls-playlist-check
hls-playlist-check path/to/playlist.m3u8

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/hls-playlist-check.git && cd hls-playlist-check
python3 -B -m hls_playlist_check samples/rfc-simple.m3u8
```

`uvx` and `pipx` do not ship the bundled samples. Pass a file that already exists on your machine. After you clone the repository, the bundled sample prints:

```
summary file-form=0 structure-and-timing=0 sequence-and-range=0 version-floor=0 local-uri=0
```

An offline checker for one HLS playlist (`.m3u8`). It reports two kinds of problems:

1. Breaks of RFC 8216 "MUST" rules about how the playlist is written, which can make players stall or refuse the stream.
2. URIs that point at local files, parent folders or unusual schemes instead of `http`/`https` addresses (a pipeline-safety rule, not an RFC rule).

It only reads the file. It never opens a network connection and never opens any path named inside the playlist.

## Usage

```
python3 -B -m hls_playlist_check playlist.m3u8
python3 -B -m hls_playlist_check - < playlist.m3u8
bash check    # run the tests and two sample checks
```

Output is one line per finding, `<check-id> line <n>: <message>`, sorted by line, then
`summary file-form=a structure-and-timing=b sequence-and-range=c version-floor=d local-uri=e`.
Exit 1 if there is any finding, else 0. Usage errors, unreadable input, empty input and input over 1 MiB print one `error: ...` line on stderr and exit 2.

## Checks

| Check id | Rule (RFC 8216 section) |
| --- | --- |
| `file-form` | UTF-8, no byte order mark, no control characters other than CR and LF (U+0000 to U+001F, U+007F to U+009F), first line exactly `#EXTM3U` (4.1, 4.3.1.1). A file that is not UTF-8 stops here. |
| `structure-and-timing` | At most one `EXT-X-VERSION`; no Media Segment tag in a Master Playlist; in a Media Playlist exactly one integer `EXT-X-TARGETDURATION`, every segment URI after an `EXTINF`, each `EXTINF` rounded half up at most the target duration, no Media Playlist tag repeated; attribute lists must parse (4.2, 4.3.1.2, 4.3.2, 4.3.3). |
| `sequence-and-range` | `EXT-X-MEDIA-SEQUENCE` and `EXT-X-DISCONTINUITY-SEQUENCE` before the first segment, `EXT-X-DISCONTINUITY-SEQUENCE` before any `EXT-X-DISCONTINUITY`; `EXT-X-BYTERANGE` without `@offset` only after a byte range of the same URI (4.3.2.2, 4.3.3.2, 4.3.3.3). |
| `version-floor` | The declared `EXT-X-VERSION` (1 if absent) must be at least what the features need: `IV` 2, non-integer `EXTINF` 3, `EXT-X-BYTERANGE` or `EXT-X-I-FRAMES-ONLY` 4, `KEYFORMAT`/`KEYFORMATVERSIONS` 5, `EXT-X-MAP` 6 (5 with `EXT-X-I-FRAMES-ONLY`) (section 7). |
| `local-uri` | Every segment URI and every `URI="..."` attribute is checked against an allowlist: `http://` or `https://` addresses, or relative paths made of ordinary URL characters. Anything else is reported: another scheme (`file:`, `data:`, `concat:`, `pipe:`, ...), an absolute path (`/...`, `\...`, `C:\...`), unusual characters, or a `..` segment (also when written `%2e%2e`). This is a pipeline-safety rule from the Rails Active Storage advisory GHSA-3f4q-8x5m-76v8, not an RFC 8216 rule. |

## Limits

- This checks how a playlist is written and where its URIs point. It does not fetch or validate segments.
- It does not check Master Playlist attribute rules (BANDWIDTH, CODECS, GROUP-ID linking), LL-HLS tags or DASH manifests, and it does not fix playlists.
- A clean result does not mean a player will play the stream, and it does not mean FFmpeg is safely configured.
- The real fix for the Active Storage problem is restricting what FFmpeg may open: limit input formats with `-format_whitelist` (or `-f` with a fixed demuxer) and protocols with `-protocol_whitelist`, and for the HLS demuxer keep `allowed_extensions` narrow and `extension_picky` on (FFmpeg docs: ffmpeg-formats and ffmpeg-protocols). This tool is an extra early warning, not a replacement.
- The rule table follows RFC 8216 as read on Nov 26, 2026; RFC 8216bis drafts were not checked.

## Sources

- RFC 8216: https://www.rfc-editor.org/rfc/rfc8216.txt
- GHSA-3f4q-8x5m-76v8: https://github.com/advisories/GHSA-3f4q-8x5m-76v8
- FFmpeg formats and hls demuxer options: https://ffmpeg.org/ffmpeg-formats.html
- FFmpeg protocols (`protocol_whitelist`): https://ffmpeg.org/ffmpeg-protocols.html

All samples are synthetic, written for this project, with `example.com` hosts and made-up paths. No code was copied from FFmpeg, globocom/m3u8 or any other parser.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/hls-playlist-check/issues) or start a [discussion](https://github.com/bde-labs/hls-playlist-check/discussions). Run `bash check` from the repository root to verify all tests offline.
