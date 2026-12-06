import io
import unittest
from pathlib import Path
from typing import List, Tuple

from hls_playlist_check.cli import check_data, main

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
ZERO = (
    "summary file-form=0 structure-and-timing=0 sequence-and-range=0 "
    "version-floor=0 local-uri=0\n"
)
SAFETY = "(pipeline-safety rule from GHSA-3f4q-8x5m-76v8, not an RFC 8216 rule)"
HEAD = "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:10\n"


def run(argv: List[str], stdin: bytes = b"") -> Tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = main(argv, io.BytesIO(stdin), out, err)
    return code, out.getvalue(), err.getvalue()


def run_sample(name: str) -> Tuple[int, str, str]:
    return run([str(SAMPLES / name)])


def check(text: str) -> Tuple[str, int]:
    return check_data(text.encode("utf-8"))


def one_segment(uri: str) -> str:
    return HEAD + "#EXTINF:9.0,\n" + uri + "\n#EXT-X-ENDLIST\n"


class SampleTests(unittest.TestCase):
    def test_rfc_simple_exits_0(self) -> None:
        self.assertEqual(run_sample("rfc-simple.m3u8"), (0, ZERO, ""))

    def test_clean_vod_exits_0(self) -> None:
        self.assertEqual(run_sample("clean-vod.m3u8"), (0, ZERO, ""))

    def test_bom(self) -> None:
        code, out, err = run_sample("bom.m3u8")
        self.assertEqual((code, err), (1, ""))
        self.assertEqual(
            out,
            "file-form line 1: starts with a byte order mark\n"
            "summary file-form=1 structure-and-timing=0 sequence-and-range=0 "
            "version-floor=0 local-uri=0\n",
        )

    def test_control_character(self) -> None:
        code, out, err = run_sample("control-char.m3u8")
        self.assertEqual((code, err), (1, ""))
        self.assertIn("file-form line 4: control character\n", out)
        self.assertIn("file-form=1 ", out)

    def test_missing_extm3u(self) -> None:
        code, out, err = run_sample("no-extm3u.m3u8")
        self.assertEqual((code, err), (1, ""))
        self.assertIn("file-form line 1: first line is not #EXTM3U\n", out)

    def test_no_target_duration(self) -> None:
        code, out, err = run_sample("no-target-duration.m3u8")
        self.assertEqual((code, err), (1, ""))
        self.assertIn("structure-and-timing line 1: no EXT-X-TARGETDURATION\n", out)

    def test_extinf_over_target(self) -> None:
        code, out, err = run_sample("extinf-over-target.m3u8")
        self.assertEqual((code, err), (1, ""))
        self.assertIn(
            "structure-and-timing line 4: EXTINF 10.6 rounds above EXT-X-TARGETDURATION 10\n", out
        )
        self.assertIn("structure-and-timing=1 ", out)

    def test_two_versions(self) -> None:
        code, out, err = run_sample("two-versions.m3u8")
        self.assertEqual((code, err), (1, ""))
        self.assertIn("structure-and-timing line 3: EXT-X-VERSION repeated\n", out)

    def test_mixed_tags(self) -> None:
        code, out, err = run_sample("mixed-tags.m3u8")
        self.assertEqual((code, err), (1, ""))
        self.assertIn("structure-and-timing line 4: media segment tag in a master playlist\n", out)

    def test_media_sequence_late(self) -> None:
        code, out, err = run_sample("media-sequence-late.m3u8")
        self.assertEqual((code, err), (1, ""))
        self.assertIn("sequence-and-range line 6: EXT-X-MEDIA-SEQUENCE after the first segment\n", out)

    def test_discontinuity_sequence_late(self) -> None:
        code, out, err = run_sample("discontinuity-sequence-late.m3u8")
        self.assertEqual((code, err), (1, ""))
        self.assertIn(
            "sequence-and-range line 5: EXT-X-DISCONTINUITY-SEQUENCE after EXT-X-DISCONTINUITY\n",
            out,
        )

    def test_byterange_no_offset_first_segment(self) -> None:
        code, out, err = run_sample("byterange-no-offset.m3u8")
        self.assertEqual((code, err), (1, ""))
        self.assertEqual(
            out,
            "sequence-and-range line 4: EXT-X-BYTERANGE without offset does not follow "
            "a range of the same URI\n"
            "summary file-form=0 structure-and-timing=0 sequence-and-range=1 "
            "version-floor=0 local-uri=0\n",
        )

    def test_float_extinf_version_2(self) -> None:
        code, out, err = run_sample("float-extinf-v2.m3u8")
        self.assertEqual((code, err), (1, ""))
        self.assertIn(
            "version-floor line 2: EXT-X-VERSION 2 is below 3 needed by line 4 "
            "(non-integer EXTINF)\n",
            out,
        )

    def test_map_version_5(self) -> None:
        code, out, err = run_sample("map-v5.m3u8")
        self.assertEqual((code, err), (1, ""))
        self.assertIn(
            "version-floor line 2: EXT-X-VERSION 5 is below 6 needed by line 4 (EXT-X-MAP)\n", out
        )

    def test_file_uri(self) -> None:
        code, out, err = run_sample("file-uri.m3u8")
        self.assertEqual((code, err), (1, ""))
        self.assertIn("local-uri line 5: scheme file " + SAFETY + "\n", out)

    def test_parent_segment(self) -> None:
        code, out, err = run_sample("parent-segment.m3u8")
        self.assertEqual((code, err), (1, ""))
        self.assertIn("local-uri line 5: parent segment " + SAFETY + "\n", out)

    def test_data_key_uri(self) -> None:
        code, out, err = run_sample("data-key.m3u8")
        self.assertEqual((code, err), (1, ""))
        self.assertIn("local-uri line 4: scheme data " + SAFETY + "\n", out)

    def test_non_utf8_stops_after_file_form(self) -> None:
        data = b"#EXT-X-VERSION:3\n#EXTINF:9.0,\nseg\xff.ts\n"
        code, out, err = run(["-"], data)
        self.assertEqual((code, err), (1, ""))
        self.assertEqual(
            out,
            "file-form line 3: not UTF-8\n"
            "summary file-form=1 structure-and-timing=0 sequence-and-range=0 "
            "version-floor=0 local-uri=0\n",
        )


class RuleTests(unittest.TestCase):
    def test_https_uri_allowed(self) -> None:
        self.assertEqual(check(one_segment("https://cdn.example.com/v/a.ts?t=1")), (ZERO, 0))

    def test_absolute_path(self) -> None:
        out, code = check(one_segment("/srv/app/a.ts"))
        self.assertEqual(code, 1)
        self.assertIn("local-uri line 5: absolute path " + SAFETY + "\n", out)

    def test_windows_drive(self) -> None:
        out, code = check(one_segment("C:\\media\\a.ts"))
        self.assertEqual(code, 1)
        self.assertIn("local-uri line 5: absolute path " + SAFETY + "\n", out)

    def test_concat_scheme(self) -> None:
        out, code = check(one_segment("concat:a.ts|b.ts"))
        self.assertEqual(code, 1)
        self.assertIn("local-uri line 5: scheme concat " + SAFETY + "\n", out)

    def test_subfile_form_unexpected(self) -> None:
        out, code = check(one_segment("subfile,,start,0,end,0,,:a.ts"))
        self.assertEqual(code, 1)
        self.assertIn("local-uri line 5: unexpected characters " + SAFETY + "\n", out)

    def test_encoded_parent_segment(self) -> None:
        out, code = check(one_segment("%2e%2E/a.ts"))
        self.assertEqual(code, 1)
        self.assertIn("local-uri line 5: parent segment " + SAFETY + "\n", out)

    def test_parent_segment_in_https_path(self) -> None:
        out, code = check(one_segment("https://cdn.example.com/v/../a.ts"))
        self.assertEqual(code, 1)
        self.assertIn("local-uri line 5: parent segment " + SAFETY + "\n", out)

    def test_https_query_and_fragment_slashes_not_treated_as_path(self) -> None:
        self.assertEqual(check(one_segment("https://example.com?next=/v/../a.ts")), (ZERO, 0))
        self.assertEqual(check(one_segment("https://example.com#section/../other")), (ZERO, 0))
        out, code = check(one_segment("https://example.com/v/../a.ts?next=/ok"))
        self.assertEqual(code, 1)
        self.assertIn("local-uri line 5: parent segment " + SAFETY + "\n", out)

    def test_http_without_slashes(self) -> None:
        out, code = check(one_segment("http:a.ts"))
        self.assertEqual(code, 1)
        self.assertIn("local-uri line 5: unexpected form " + SAFETY + "\n", out)

    def test_discontinuity_sequence_after_first_segment(self) -> None:
        out, code = check(HEAD + "#EXTINF:9,\na.ts\n#EXT-X-DISCONTINUITY-SEQUENCE:2\n")
        self.assertEqual(code, 1)
        self.assertIn(
            "sequence-and-range line 6: EXT-X-DISCONTINUITY-SEQUENCE after the first segment\n", out
        )

    def test_round_half_up(self) -> None:
        out, code = check(HEAD + "#EXTINF:10.5,\na.ts\n")
        self.assertEqual(code, 1)
        self.assertIn("EXTINF 10.5 rounds above EXT-X-TARGETDURATION 10\n", out)
        self.assertEqual(check(HEAD + "#EXTINF:10.49,\na.ts\n"), (ZERO, 0))

    def test_uri_without_extinf(self) -> None:
        out, code = check(HEAD + "a.ts\n")
        self.assertEqual(code, 1)
        self.assertIn("structure-and-timing line 4: segment URI without EXTINF\n", out)

    def test_repeated_media_playlist_tag(self) -> None:
        out, code = check(HEAD + "#EXT-X-TARGETDURATION:10\n#EXTINF:9,\na.ts\n")
        self.assertEqual(code, 1)
        self.assertIn("structure-and-timing line 4: EXT-X-TARGETDURATION repeated\n", out)

    def test_iv_needs_version_2_when_absent(self) -> None:
        text = (
            "#EXTM3U\n#EXT-X-TARGETDURATION:10\n"
            '#EXT-X-KEY:METHOD=AES-128,URI="https://keys.example.com/k1",IV=0x1\n'
            "#EXTINF:9,\na.ts\n"
        )
        out, code = check(text)
        self.assertEqual(code, 1)
        self.assertIn(
            "version-floor line 1: EXT-X-VERSION 1 is below 2 needed by line 3 (IV attribute)\n", out
        )

    def test_map_with_iframes_only_needs_5(self) -> None:
        text = (
            "#EXTM3U\n#EXT-X-VERSION:5\n#EXT-X-TARGETDURATION:10\n#EXT-X-I-FRAMES-ONLY\n"
            '#EXT-X-MAP:URI="init.mp4"\n#EXT-X-BYTERANGE:100@0\n#EXTINF:9,\nall.mp4\n'
        )
        self.assertEqual(check(text), (ZERO, 0))

    def test_bad_attribute_list(self) -> None:
        out, code = check(HEAD + '#EXT-X-KEY:METHOD=AES-128,URI="k1",\n#EXTINF:9,\na.ts\n')
        self.assertEqual(code, 1)
        self.assertIn("structure-and-timing line 4: bad attribute list on EXT-X-KEY\n", out)

    def test_unquoted_attribute_whitespace_or_empty_rejected(self) -> None:
        for attr_list in (
            'METHOD= AES-128,URI="key.bin"',
            'METHOD=AES 128,URI="key.bin"',
            'METHOD=AES-128 ,URI="key.bin"',
            'METHOD=,URI="key.bin"',
        ):
            out, code = check(HEAD + "#EXT-X-KEY:" + attr_list + "\n#EXTINF:9,\na.ts\n")
            self.assertEqual(code, 1, attr_list)
            self.assertIn("structure-and-timing line 4: bad attribute list on EXT-X-KEY\n", out)
        quoted_spaces = (
            "#EXTM3U\n"
            '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="English Audio",URI="en.m3u8"\n'
            '#EXT-X-STREAM-INF:BANDWIDTH=1280000,AUDIO="aud"\nlow/index.m3u8\n'
        )
        self.assertEqual(check(quoted_spaces), (ZERO, 0))

    def test_duplicate_attribute_name_rejected(self) -> None:
        text = (
            HEAD
            + '#EXT-X-KEY:METHOD=AES-128,URI="file:///etc/passwd",URI="https://example.com/key"\n'
            + "#EXTINF:9,\na.ts\n"
        )
        out, code = check(text)
        self.assertEqual(code, 1)
        self.assertIn("structure-and-timing line 4: bad attribute list on EXT-X-KEY\n", out)

    def test_media_playlist_tag_in_master_playlist_rejected(self) -> None:
        text = "#EXTM3U\n#EXT-X-TARGETDURATION:10\n#EXT-X-STREAM-INF:BANDWIDTH=1280000\nlow.m3u8\n"
        out, code = check(text)
        self.assertEqual(code, 1)
        self.assertIn("structure-and-timing line 2: media playlist tag in a master playlist\n", out)

    def test_clean_master_playlist(self) -> None:
        text = (
            "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1280000,CODECS=\"avc1.4d401f,mp4a.40.2\"\n"
            "low/index.m3u8\n#EXT-X-STREAM-INF:BANDWIDTH=2560000\nhttps://cdn.example.com/mid.m3u8\n"
        )
        self.assertEqual(check(text), (ZERO, 0))

    def test_master_media_uri_checked(self) -> None:
        text = (
            "#EXTM3U\n"
            '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="en",URI="pipe:0"\n'
            "#EXT-X-STREAM-INF:BANDWIDTH=1280000,AUDIO=\"aud\"\nlow/index.m3u8\n"
        )
        out, code = check(text)
        self.assertEqual(code, 1)
        self.assertIn("local-uri line 2: scheme pipe " + SAFETY + "\n", out)

    def test_keyformat_needs_version_5(self) -> None:
        text = HEAD.replace("VERSION:3", "VERSION:4") + (
            '#EXT-X-KEY:METHOD=SAMPLE-AES,URI="https://keys.example.com/k2",KEYFORMAT="identity"\n'
            "#EXTINF:9,\na.ts\n"
        )
        out, code = check(text)
        self.assertEqual(code, 1)
        self.assertIn(
            "version-floor line 2: EXT-X-VERSION 4 is below 5 needed by line 4 (KEYFORMAT attribute)\n",
            out,
        )

    def test_byterange_with_offset_ok(self) -> None:
        text = HEAD.replace("VERSION:3", "VERSION:4") + "#EXT-X-BYTERANGE:100@0\n#EXTINF:9,\nall.ts\n"
        self.assertEqual(check(text), (ZERO, 0))


class ErrorTests(unittest.TestCase):
    def test_empty_exits_2(self) -> None:
        self.assertEqual(run(["-"], b""), (2, "", "error: input is empty\n"))

    def test_too_large_exits_2(self) -> None:
        self.assertEqual(run(["-"], b"#" * 1048577), (2, "", "error: input is too large\n"))

    def test_no_args_exits_2(self) -> None:
        self.assertEqual(run([]), (2, "", "error: expected one FILE argument (or - for stdin)\n"))

    def test_option_exits_2(self) -> None:
        self.assertEqual(
            run(["--fix"]), (2, "", "error: expected one FILE argument (or - for stdin)\n")
        )

    def test_unreadable_file_exits_2(self) -> None:
        def fail(path: str) -> bytes:
            raise OSError("no")

        out, err = io.StringIO(), io.StringIO()
        code = main(["x.m3u8"], io.BytesIO(b""), out, err, read_bytes=fail)
        self.assertEqual((code, out.getvalue(), err.getvalue()), (2, "", "error: cannot read input\n"))


if __name__ == "__main__":
    unittest.main()
