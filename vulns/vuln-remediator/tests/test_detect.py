import textwrap
from pathlib import Path

from remediator.detect import detect


def _write(root: Path, name: str, content: str = "") -> None:
    (root / name).write_text(textwrap.dedent(content), encoding="utf-8")


def test_pip_only(tmp_path):
    _write(tmp_path, "requirements.txt", "flask==2.0.0\nrequests>=2.28\n")
    r = detect(tmp_path)
    assert r.manager == "pip"
    assert "requirements.txt" in r.manifests
    assert r.is_scientific is False


def test_conda_only(tmp_path):
    _write(tmp_path, "environment.yml", """
        name: env
        dependencies:
          - python=3.10
          - requests
    """)
    r = detect(tmp_path)
    assert r.manager == "conda"
    assert r.has_pip_section_in_conda is False


def test_hybrid_via_pip_section(tmp_path):
    _write(tmp_path, "environment.yml", """
        name: env
        dependencies:
          - python=3.10
          - numpy
          - pip:
            - some-internal-pkg==1.2.3
    """)
    r = detect(tmp_path)
    assert r.manager == "hybrid"
    assert r.has_pip_section_in_conda is True
    assert r.is_scientific is True  # numpy present


def test_hybrid_via_both_manifests(tmp_path):
    _write(tmp_path, "environment.yml", "dependencies:\n  - python=3.10\n")
    _write(tmp_path, "requirements.txt", "torch==2.1.0\n")
    r = detect(tmp_path)
    assert r.manager == "hybrid"
    assert r.is_scientific is True
    # No pip: block, both manifests -> a clarifying note is emitted
    assert any("vestigial" in n for n in r.notes)


def test_unknown(tmp_path):
    r = detect(tmp_path)
    assert r.manager == "unknown"
    assert r.notes


def test_lockfiles_detected(tmp_path):
    _write(tmp_path, "requirements.txt", "flask==2.0.0\n")
    _write(tmp_path, "poetry.lock", "# lock\n")
    r = detect(tmp_path)
    assert "poetry.lock" in r.lockfiles
