"""RFC 8216 MUST rules for one playlist, plus the local-URI pipeline-safety rule."""
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Callable, Dict, List, NamedTuple, Optional, Tuple

CHECK_IDS = ("file-form", "structure-and-timing", "sequence-and-range", "version-floor", "local-uri")

MASTER_TAGS = (
    "EXT-X-MEDIA", "EXT-X-STREAM-INF", "EXT-X-I-FRAME-STREAM-INF",
    "EXT-X-SESSION-DATA", "EXT-X-SESSION-KEY",
)
SEGMENT_TAGS = (
    "EXTINF", "EXT-X-BYTERANGE", "EXT-X-DISCONTINUITY", "EXT-X-KEY", "EXT-X-MAP",
    "EXT-X-PROGRAM-DATE-TIME", "EXT-X-DATERANGE",
)
MEDIA_PLAYLIST_TAGS = (
    "EXT-X-TARGETDURATION", "EXT-X-MEDIA-SEQUENCE", "EXT-X-DISCONTINUITY-SEQUENCE",
    "EXT-X-ENDLIST", "EXT-X-PLAYLIST-TYPE", "EXT-X-I-FRAMES-ONLY",
)
URI_ATTRIBUTE_TAGS = (
    "EXT-X-KEY", "EXT-X-MAP", "EXT-X-MEDIA", "EXT-X-I-FRAME-STREAM-INF",
    "EXT-X-SESSION-DATA", "EXT-X-SESSION-KEY",
)

DECIMAL_INTEGER = re.compile(r"[0-9]{1,20}")
DURATION = re.compile(r"([0-9]{1,20}(?:\.[0-9]{1,20})?),.*")
BYTERANGE = re.compile(r"([0-9]{1,20})(@[0-9]{1,20})?")
ATTRIBUTE = re.compile(r'([A-Z0-9-]+)=("[^"\r\n]*"|[^",\s]+)')
DRIVE = re.compile(r"[A-Za-z]:[\\/]")
SCHEME = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*):")
RELATIVE_SAFE = re.compile(r"[A-Za-z0-9._~!$&'()*+,;=@/?#%-]*")
SAFETY = "pipeline-safety rule from GHSA-3f4q-8x5m-76v8, not an RFC 8216 rule"


class Finding(NamedTuple):
    check_id: str
    line: int
    message: str


Emit = Callable[[str, int, str], None]


def is_control(ch: str) -> bool:
    code = ord(ch)
    if ch in "\r\n":
        return False
    return code <= 0x1F or 0x7F <= code <= 0x9F


def tag_of(line: str) -> Optional[Tuple[str, str]]:
    """(name, value) for a `#EXT` tag line, else None."""
    if not line.startswith("#EXT"):
        return None
    body = line[1:]
    name, sep, value = body.partition(":")
    return name, value


def parse_attributes(value: str) -> Optional[Dict[str, str]]:
    """RFC 8216 4.2 attribute list; None when malformed."""
    found: Dict[str, str] = {}
    pos = 0
    while pos < len(value):
        match = ATTRIBUTE.match(value, pos)
        if not match:
            return None
        attr_name = match.group(1)
        if attr_name in found:
            return None
        found[attr_name] = match.group(2)
        pos = match.end()
        if pos < len(value):
            if value[pos] != ",":
                return None
            pos += 1
            if pos == len(value):
                return None
    return found


def uri_problem(uri: str) -> Optional[str]:
    """Why a URI may make a media tool read local data, or None (allowlist)."""
    if DRIVE.match(uri):
        return "absolute path"
    scheme = SCHEME.match(uri)
    if scheme:
        name = scheme.group(1).lower()
        if name not in ("http", "https"):
            return "scheme " + name
        if not uri[scheme.end():].startswith("//"):
            return "unexpected form"
        rest = uri[scheme.end() + 2:]
        authority_and_path = re.split(r"[?#]", rest, maxsplit=1)[0]
        path = authority_and_path.split("/", 1)[1] if "/" in authority_and_path else ""
    else:
        if uri.startswith("/") or uri.startswith("\\"):
            return "absolute path"
        if not RELATIVE_SAFE.fullmatch(uri):
            return "unexpected characters"
        path = re.split(r"[?#]", uri, maxsplit=1)[0]
    if any(part.lower().replace("%2e", ".") == ".." for part in path.split("/")):
        return "parent segment"
    return None


def file_form(data: bytes) -> Tuple[List[Finding], Optional[List[str]]]:
    """BOM, UTF-8, control characters and the first line. Lines are None if not UTF-8."""
    findings: List[Finding] = []
    if data.startswith(b"\xef\xbb\xbf"):
        findings.append(Finding("file-form", 1, "starts with a byte order mark"))
        data = data[3:]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        line = data[: exc.start].count(b"\n") + 1
        findings.append(Finding("file-form", line, "not UTF-8"))
        return findings, None
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    lines = [line[:-1] if line.endswith("\r") else line for line in lines]
    for number, line in enumerate(lines, 1):
        if any(is_control(ch) for ch in line):
            findings.append(Finding("file-form", number, "control character"))
    if not lines or lines[0] != "#EXTM3U":
        findings.append(Finding("file-form", 1, "first line is not #EXTM3U"))
    return findings, lines


class State:
    """Running state for one pass over a Media Playlist."""

    def __init__(self) -> None:
        self.extinf_pending = False
        self.first_uri_seen = False
        self.discontinuity_seen = False
        self.prev_uri: Optional[str] = None
        self.prev_had_range = False
        self.range_pending: Optional[Tuple[int, bool]] = None
        self.seen_media_tags: Dict[str, int] = {}


def check_lines(lines: List[str]) -> List[Finding]:
    found: List[Finding] = []

    def emit(check_id: str, line: int, message: str) -> None:
        found.append(Finding(check_id, line, message))

    tags: List[Tuple[int, str, str]] = []
    for number, line in enumerate(lines, 1):
        tag = tag_of(line)
        if tag:
            tags.append((number, tag[0], tag[1]))
    names = [name for _, name, _ in tags]
    master = any(name in MASTER_TAGS for name in names)
    iframes_only = "EXT-X-I-FRAMES-ONLY" in names
    if master:
        first_segment = next((n for n, name, _ in tags if name in SEGMENT_TAGS), None)
        if first_segment is not None:
            emit("structure-and-timing", first_segment, "media segment tag in a master playlist")
        first_media = next((n for n, name, _ in tags if name in MEDIA_PLAYLIST_TAGS), None)
        if first_media is not None:
            emit("structure-and-timing", first_media, "media playlist tag in a master playlist")

    target: Optional[int] = None
    for _, name, value in tags:
        if name == "EXT-X-TARGETDURATION":
            if DECIMAL_INTEGER.fullmatch(value):
                target = int(value)
            break
    version_line = 1
    version: Optional[int] = 1
    floor, floor_line, floor_reason = 1, 0, ""

    def need(level: int, line: int, reason: str) -> None:
        nonlocal floor, floor_line, floor_reason
        if level > floor:
            floor, floor_line, floor_reason = level, line, reason

    state = State()
    version_seen = False
    for number, line in enumerate(lines, 1):
        if line == "":
            continue
        tag = tag_of(line)
        if tag is None:
            if line.startswith("#"):
                continue
            problem = uri_problem(line)
            if problem:
                emit("local-uri", number, "%s (%s)" % (problem, SAFETY))
            if not master:
                segment_uri(state, number, line, emit)
            continue
        name, value = tag
        if name == "EXT-X-VERSION":
            if version_seen:
                emit("structure-and-timing", number, "EXT-X-VERSION repeated")
                continue
            version_seen = True
            version_line = number
            version = int(value) if DECIMAL_INTEGER.fullmatch(value) else None
            if version is None:
                emit("structure-and-timing", number, "bad EXT-X-VERSION value")
            continue
        if name in URI_ATTRIBUTE_TAGS:
            attrs = parse_attributes(value)
            if attrs is None:
                emit("structure-and-timing", number, "bad attribute list on " + name)
            else:
                uri = attrs.get("URI")
                if uri is not None:
                    if len(uri) >= 2 and uri.startswith('"') and uri.endswith('"'):
                        uri = uri[1:-1]
                    problem = uri_problem(uri)
                    if problem:
                        emit("local-uri", number, "%s (%s)" % (problem, SAFETY))
                if name == "EXT-X-KEY":
                    if "IV" in attrs:
                        need(2, number, "IV attribute")
                    if "KEYFORMAT" in attrs or "KEYFORMATVERSIONS" in attrs:
                        need(5, number, "KEYFORMAT attribute")
        if name == "EXT-X-MAP":
            need(6 if not iframes_only else 5, number, "EXT-X-MAP")
        if name in ("EXT-X-BYTERANGE", "EXT-X-I-FRAMES-ONLY"):
            need(4, number, name)
        if master:
            continue
        if name in MEDIA_PLAYLIST_TAGS:
            if name in state.seen_media_tags:
                emit("structure-and-timing", number, name + " repeated")
                continue
            state.seen_media_tags[name] = number
        if name == "EXT-X-TARGETDURATION":
            if not DECIMAL_INTEGER.fullmatch(value):
                emit("structure-and-timing", number, "bad EXT-X-TARGETDURATION value")
        elif name == "EXTINF":
            match = DURATION.fullmatch(value)
            if not match:
                emit("structure-and-timing", number, "bad EXTINF")
            else:
                duration = Decimal(match.group(1))
                if "." in match.group(1):
                    need(3, number, "non-integer EXTINF")
                rounded = int(duration.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
                if target is not None and rounded > target:
                    emit(
                        "structure-and-timing", number,
                        "EXTINF %s rounds above EXT-X-TARGETDURATION %d" % (match.group(1), target),
                    )
            state.extinf_pending = True
        elif name == "EXT-X-MEDIA-SEQUENCE" and state.first_uri_seen:
            emit("sequence-and-range", number, "EXT-X-MEDIA-SEQUENCE after the first segment")
        elif name == "EXT-X-DISCONTINUITY-SEQUENCE":
            if state.first_uri_seen:
                emit("sequence-and-range", number, "EXT-X-DISCONTINUITY-SEQUENCE after the first segment")
            elif state.discontinuity_seen:
                emit("sequence-and-range", number, "EXT-X-DISCONTINUITY-SEQUENCE after EXT-X-DISCONTINUITY")
        elif name == "EXT-X-DISCONTINUITY":
            state.discontinuity_seen = True
        elif name == "EXT-X-BYTERANGE":
            match = BYTERANGE.fullmatch(value)
            if not match:
                emit("sequence-and-range", number, "bad EXT-X-BYTERANGE")
                state.range_pending = (number, True)
            else:
                state.range_pending = (number, match.group(2) is not None)
    if not master and "EXT-X-TARGETDURATION" not in state.seen_media_tags:
        emit("structure-and-timing", 1, "no EXT-X-TARGETDURATION")
    if version is not None and floor > version:
        emit(
            "version-floor", version_line,
            "EXT-X-VERSION %d is below %d needed by line %d (%s)"
            % (version, floor, floor_line, floor_reason),
        )
    return found


def segment_uri(state: State, number: int, uri: str, emit: Emit) -> None:
    if not state.extinf_pending:
        emit("structure-and-timing", number, "segment URI without EXTINF")
    state.extinf_pending = False
    state.first_uri_seen = True
    had_range = state.range_pending is not None
    if state.range_pending is not None:
        range_line, has_offset = state.range_pending
        if not has_offset and not (state.prev_had_range and state.prev_uri == uri):
            emit(
                "sequence-and-range", range_line,
                "EXT-X-BYTERANGE without offset does not follow a range of the same URI",
            )
    state.prev_uri = uri
    state.prev_had_range = had_range
    state.range_pending = None


def check_bytes(data: bytes) -> List[Finding]:
    findings, lines = file_form(data)
    if lines is not None:
        findings.extend(check_lines(lines))
    return sorted(findings, key=lambda f: f.line)


def render(findings: List[Finding]) -> Tuple[str, int]:
    counts = {check_id: 0 for check_id in CHECK_IDS}
    out = []
    for f in findings:
        counts[f.check_id] += 1
        out.append("%s line %d: %s\n" % (f.check_id, f.line, f.message))
    out.append("summary " + " ".join("%s=%d" % (c, counts[c]) for c in CHECK_IDS) + "\n")
    return "".join(out), 1 if findings else 0
