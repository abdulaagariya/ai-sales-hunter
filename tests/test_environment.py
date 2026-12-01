"""Phase 1 tests: the development environment meets project requirements."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_environment as env  # noqa: E402


@pytest.fixture(scope="module")
def report():
    return env.build_report()


def test_python_version_supported():
    assert sys.version_info >= env.MIN_PYTHON


def test_running_inside_project_venv():
    assert Path(sys.prefix).resolve() == (ROOT / ".venv").resolve()


def test_node_and_npm_available(report):
    assert report.tools["node"].found, "Node.js missing"
    assert report.tools["npm"].found, "npm missing"
    major = int(report.tools["node"].version.lstrip("v").split(".")[0])
    assert major >= env.MIN_NODE_MAJOR


def test_git_available(report):
    assert report.tools["git"].found


def test_enough_ram_and_disk(report):
    assert report.ram_total_gb >= env.MIN_RAM_GB
    assert report.disk_free_gb >= env.MIN_FREE_DISK_GB


def test_no_blocking_problems(report):
    assert report.ok, report.problems


@pytest.mark.parametrize(
    "ram,vram,expected",
    [
        (32, 4096, "qwen3:8b"),
        (16, 0, "qwen3:8b"),
        (12, 0, "qwen2.5:3b"),
        (6, 0, "qwen2.5:1.5b"),
    ],
)
def test_model_recommendation(ram, vram, expected):
    model, reason = env.recommend_model(ram, vram)
    assert model == expected
    assert reason


def test_project_structure_exists():
    for d in ["backend/app", "frontend", "scripts", "docs", "data/backups", "data/imports", "tests"]:
        assert (ROOT / d).is_dir(), f"missing {d}"


def test_gitignore_protects_secrets_and_data():
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in [".env", ".venv/", "node_modules/", "*.db", "*.db-wal", "*.db-shm",
                    "data/.secret_key", "data/uploads/"]:
        assert pattern in text
