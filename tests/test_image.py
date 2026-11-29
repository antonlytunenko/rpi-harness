"""Tests for harness.image."""
from unittest.mock import MagicMock, patch

from harness.backends import get_backend
from harness.image import build_argv, build_image


def test_build_argv_installs_the_backends_cli_into_its_image():
    assert build_argv(get_backend("copilot"), "/ctx") == [
        "docker", "build",
        "--build-arg", "AGENT_NPM_PACKAGE=@github/copilot",
        "-t", "rpi-harness-agent:latest",
        "/ctx",
    ]


def test_build_image_returns_docker_exit_code():
    with patch("harness.image.subprocess.run", return_value=MagicMock(returncode=3)):
        assert build_image(get_backend("copilot"), "/c") == 3
