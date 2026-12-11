from pywebarchive.cli import _build_parser


def test_capture_cli_arguments():
    args = _build_parser().parse_args(
        ["capture", "https://example.com", "--output", "page.html"]
    )
    assert args.action == "capture"
    assert args.url == "https://example.com"
    assert args.output == "page.html"
    assert args.wait_until == "networkidle"


def test_setup_cli_command():
    args = _build_parser().parse_args(["setup"])
    assert args.action == "setup"
