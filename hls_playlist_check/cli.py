"""Command line: python3 -B -m hls_playlist_check FILE (or - for stdin)."""
import sys
from typing import BinaryIO, Callable, List, TextIO, Tuple

from hls_playlist_check.rules import check_bytes, render

MAX_BYTES = 1048576


class InputError(Exception):
    """Bad arguments or unreadable input: one `error:` line, exit 2."""


def read_file(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read(MAX_BYTES + 1)


def parse_args(argv: List[str]) -> str:
    if len(argv) != 1 or (argv[0].startswith("-") and argv[0] != "-"):
        raise InputError("expected one FILE argument (or - for stdin)")
    return argv[0]


def check_data(data: bytes) -> Tuple[str, int]:
    """Check playlist bytes. Returns (stdout, exit code); exit 2 has empty stdout."""
    if len(data) == 0 or len(data) > MAX_BYTES:
        return "", 2
    return render(check_bytes(data))


def main(
    argv: List[str],
    stdin: BinaryIO,
    out: TextIO,
    err: TextIO,
    read_bytes: Callable[[str], bytes] = read_file,
) -> int:
    try:
        path = parse_args(argv)
        if path == "-":
            data = stdin.read(MAX_BYTES + 1)
        else:
            try:
                data = read_bytes(path)
            except OSError:
                raise InputError("cannot read input")
        if len(data) > MAX_BYTES:
            raise InputError("input is too large")
        if len(data) == 0:
            raise InputError("input is empty")
    except InputError as exc:
        err.write("error: %s\n" % exc)
        return 2
    text, code = render(check_bytes(data))
    out.write(text)
    return code


def main_cli() -> int:
    return main(sys.argv[1:], sys.stdin.buffer, sys.stdout, sys.stderr)
