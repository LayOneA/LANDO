# Author: YANG Jiahao
# Github: LayOneA
# Email: layonea134@gmail.com

from pathlib import Path

from lando.config import load_config
import pytest


def test_load_config(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        """
[writer]
provider = "gpt"
model = "writer-model"

[[reviewers]]
name = "reviewer"
provider = "gemini"
model = "review-model"

[workflow]
papers = 7
""",
        encoding="utf-8",
    )
    config = load_config(path)
    assert config.writer.model == "writer-model"
    assert config.reviewers[0].name == "reviewer"
    assert config.workflow.papers == 7


def test_packaged_config_matches_repository_example() -> None:
    root = Path(__file__).resolve().parents[1]
    assert (root / "config.example.toml").read_text(encoding="utf-8") == (
        root / "src" / "lando" / "config.example.toml"
    ).read_text(encoding="utf-8")


def test_invalid_workflow_config_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        '[writer]\nprovider="gpt"\nmodel="x"\n'
        '[[reviewers]]\nprovider="gemini"\nmodel="y"\n'
        '[workflow]\nrequest_retries=0\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="request_retries"):
        load_config(path)

