"""CI gate for container images and dependencies (F-24.08)."""

from pathlib import Path

import pytest

from mathlab.security_gate import main, scan, scan_compose, scan_dockerfile

SAFE = (
    "FROM python:3.12.12-slim-bookworm\n"
    "RUN pip install --no-cache-dir sympy==1.13.3\n"
    "USER 65534:65534\n"
)


def dockerfile(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "x.Dockerfile"
    path.write_text(text, encoding="utf-8")
    return path


def messages(path: Path) -> list[str]:
    return [f.message for f in scan_dockerfile(path)]


def test_the_repository_images_pass() -> None:
    assert scan() == []
    assert main([]) == 0


def test_a_pinned_unprivileged_image_passes(tmp_path: Path) -> None:
    assert messages(dockerfile(tmp_path, SAFE)) == []


@pytest.mark.parametrize(
    "image", ["python", "python:latest", "ghcr.io/org/tool", "localhost:5000/tool"]
)
def test_a_base_image_without_a_version_tag_fails(tmp_path: Path, image: str) -> None:
    [message] = messages(dockerfile(tmp_path, SAFE.replace("python:3.12.12-slim-bookworm", image)))

    assert "without a version tag" in message


def test_a_digest_pins_an_image_and_local_images_and_stages_are_exempt(tmp_path: Path) -> None:
    text = (
        "FROM python@sha256:" + "a" * 64 + " AS base\n"
        "FROM mathlab-lean:latest AS lean\n"
        "FROM scratch AS empty\n"
        "FROM base\n"
        "USER lean\n"
    )

    assert messages(dockerfile(tmp_path, text)) == []


def test_an_unpinned_pip_install_fails(tmp_path: Path) -> None:
    text = SAFE.replace("sympy==1.13.3", "sympy mpmath==1.3.0")

    assert messages(dockerfile(tmp_path, text)) == [
        "pip package 'sympy' without an exact `==` version"
    ]


def test_a_requirements_file_is_not_a_package(tmp_path: Path) -> None:
    assert messages(dockerfile(tmp_path, SAFE + "RUN pip install -r req.txt\nUSER 1\n")) == []


def test_add_of_a_url_fails(tmp_path: Path) -> None:
    text = SAFE.replace("USER", "ADD https://example.invalid/x.tar /x\nUSER")

    assert messages(dockerfile(tmp_path, text)) == ["ADD of a URL; fetch it pinned in a RUN step"]


PIPE = "RUN curl -sSfL https://example.invalid/i.sh \\\n    | sh -s -- -y\n"


def test_a_download_piped_into_a_shell_fails_across_continuation_lines(tmp_path: Path) -> None:
    text = SAFE.replace("USER", PIPE + "USER")

    assert messages(dockerfile(tmp_path, text)) == ["download piped into a shell"]


def test_an_allow_comment_with_a_reason_permits_the_pipe(tmp_path: Path) -> None:
    allow = "# security-gate: allow download-pipe no versioned URL\n"

    assert messages(dockerfile(tmp_path, SAFE.replace("USER", allow + PIPE + "USER"))) == []


def test_an_allow_comment_without_a_reason_or_for_another_line_does_not_count(
    tmp_path: Path,
) -> None:
    bare = "# security-gate: allow download-pipe\n"
    assert messages(dockerfile(tmp_path, SAFE.replace("USER", bare + PIPE + "USER"))) == [
        "download piped into a shell"
    ]
    other = "# security-gate: allow download-pipe reason\nRUN true\n"
    assert messages(dockerfile(tmp_path, SAFE.replace("USER", other + PIPE + "USER"))) == [
        "download piped into a shell"
    ]


@pytest.mark.parametrize("ending", ["", "USER root\n", "USER 0:0\n"])
def test_an_image_that_runs_as_root_fails(tmp_path: Path, ending: str) -> None:
    text = SAFE.replace("USER 65534:65534\n", ending)

    assert messages(dockerfile(tmp_path, text)) == ["the image would run as root; end with a USER"]


def test_only_the_last_user_counts(tmp_path: Path) -> None:
    assert messages(dockerfile(tmp_path, SAFE + "USER root\nRUN true\nUSER lean\n")) == []


def test_compose_images_need_a_tag(tmp_path: Path) -> None:
    path = tmp_path / "compose.yaml"
    path.write_text(
        "services:\n  a:\n    image: postgres\n  b:\n    image: postgres:latest\n"
        "  c:\n    image: postgres:17.6-bookworm\n  d:\n    image: mathlab-sympy:latest\n",
        encoding="utf-8",
    )

    findings = scan_compose(path)

    assert [f.line for f in findings] == [3, 5]


def test_the_command_reports_findings_with_exit_status_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "docker").mkdir()
    (tmp_path / "docker" / "a.Dockerfile").write_text("FROM python\n", encoding="utf-8")

    assert main(["--root", str(tmp_path)]) == 1
    assert "2 finding" in capsys.readouterr().err
