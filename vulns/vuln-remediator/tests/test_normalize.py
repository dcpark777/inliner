from remediator.normalize import canonical, matches, find_in_manifest, register_alias


def test_pep503_case_and_separators():
    assert canonical("PyYAML") == "pyyaml"
    assert canonical("Flask-Cors") == "flask-cors"
    assert canonical("flask_cors") == "flask-cors"
    assert canonical("zope.interface") == "zope-interface"
    assert canonical("  Requests  ") == "requests"


def test_idempotent():
    once = canonical("Flask__Cors")
    assert canonical(once) == once


def test_import_name_aliases():
    assert canonical("cv2") == "opencv-python"
    assert canonical("yaml") == "pyyaml"
    assert canonical("sklearn") == "scikit-learn"
    assert canonical("bs4") == "beautifulsoup4"


def test_conda_vs_pip_aliases():
    # conda spells it pytorch; pip distribution is torch
    assert canonical("pytorch") == "torch"
    assert matches("pytorch", "torch") is True


def test_matches_across_spellings():
    assert matches("PyYAML", "pyyaml") is True
    assert matches("PyYAML", "PyYAML") is True
    assert matches("opencv-python", "cv2") is True
    assert matches("numpy", "scipy") is False


def test_find_in_manifest_hit_and_miss():
    tokens = ["numpy", "PyYAML", "opencv-python", "flask-cors"]
    # Mend names on the left in various spellings
    assert find_in_manifest("pyyaml", tokens) == "PyYAML"
    assert find_in_manifest("cv2", tokens) == "opencv-python"
    assert find_in_manifest("Flask_Cors", tokens) == "flask-cors"
    # A genuine miss returns None -> caller must FLAG, not skip
    assert find_in_manifest("some-unlisted-pkg", tokens) is None


def test_runtime_alias_registration():
    register_alias("weirdname", "real-distribution")
    assert canonical("WeirdName") == "real-distribution"
