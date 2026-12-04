"""Packaging: what was checked by hand in F4, so a change can't break it silently."""
from __future__ import annotations

import importlib.util
import re
import struct

import pytest

from app import __version__
from tests.conftest import ROOT


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "packaging" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_icon_is_a_valid_ico_with_all_sizes():
    ico = load("make_icon").ico()
    reserved, kind, count = struct.unpack("<HHH", ico[:6])
    assert (reserved, kind) == (0, 1) and count == 7
    sizes = [ico[6 + 16 * i] or 256 for i in range(count)]
    assert sizes == [16, 24, 32, 48, 64, 128, 256]
    first_offset = struct.unpack("<I", ico[6 + 12:6 + 16])[0]
    assert ico[first_offset:first_offset + 8] == b"\x89PNG\r\n\x1a\n"


def test_the_window_and_the_exe_use_the_same_icon():
    """The icon ships with the UI: the window (also with `py -m app`) and the .exe use it, and it's up to date."""
    ico = ROOT / "app" / "ui" / "icon.ico"
    assert ico.read_bytes() == load("make_icon").ico()
    assert 'icon=str(ui_dir() / "icon.ico")' in (ROOT / "app" / "main.py").read_text(encoding="utf-8")
    assert 'icon=str(ROOT / "app" / "ui" / "icon.ico")' in (ROOT / "packaging" / "PlaylistTransfer.spec").read_text(encoding="utf-8")


def test_version_info_matches_the_app(tmp_path, monkeypatch):
    build = load("build")
    monkeypatch.setattr(build, "PKG", tmp_path)
    build.version_info()
    text = (tmp_path / "version_info.txt").read_text(encoding="utf-8")
    assert f"'ProductVersion', '{__version__}'" in text and "PlaylistTransfer.exe" in text


def test_third_party_licenses_cover_what_is_bundled():
    names = {d.metadata["Name"].lower() for d in load("build").dependencies(["tidalapi", "ytmusicapi", "pywebview"])}
    assert {"tidalapi", "ytmusicapi", "pywebview", "requests"} <= names


def test_personal_files_stop_the_build(tmp_path):
    build = load("build")
    (tmp_path / "_internal").mkdir()
    (tmp_path / "_internal" / "browser.json").write_text("{}")
    with pytest.raises(SystemExit):
        build.check_no_personal_data(tmp_path)
    (tmp_path / "_internal" / "browser.json").unlink()
    (tmp_path / "PlaylistTransfer.exe").write_bytes(b"MZ")
    build.check_no_personal_data(tmp_path)          # no personal data: it goes on


def test_spec_keeps_tidalapi_replaceable_and_no_upx():
    spec = (ROOT / "packaging" / "PlaylistTransfer.spec").read_text(encoding="utf-8")
    assert 'module_collection_mode={"tidalapi": "py"}' in spec        # LGPL-3.0
    assert "upx=False" in spec and "console=False" in spec and "COLLECT(" in spec   # a folder, not a single file


def test_workflow_only_uses_github_actions_and_checks_the_version():
    wf = (ROOT / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")
    uses = re.findall(r"uses:\s*([\w./-]+)@", wf)
    assert uses and all(u.startswith("actions/") for u in uses), uses
    assert "does not match version" in wf and "PT_SMOKE" in wf
    assert re.search(r"release:\n\s+if: startsWith\(github.ref, 'refs/tags/v'\)", wf)
    assert "permissions:\n  contents: read" in wf                     # read-only by default


def test_every_action_is_pinned_to_a_commit():
    """A tag like @v7 can be moved to other code; a commit can't. The version goes beside it, to read it."""
    wf = (ROOT / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")
    uses = re.findall(r"uses:\s*(\S+)(.*)", wf)
    assert uses
    for action, comment in uses:
        assert re.fullmatch(r"actions/[\w-]+@[0-9a-f]{40}", action), action
        assert re.fullmatch(r"\s+# v\d+\.\d+\.\d+", comment), f"{action}: the version goes beside it"


def test_build_requirements_are_pinned():
    for f in ("requirements.txt", "requirements-build.txt"):
        for line in (ROOT / f).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith(("#", "-r")):
                assert "==" in line, f"{f}: {line} sin versión fija"


def _workflow_job(name: str) -> str:
    """The text of one job of the workflow, up to the next job."""
    wf = (ROOT / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")
    m = re.search(rf"^  {name}:\n(.*?)(?=^  [\w-]+:\n|\Z)", wf, re.S | re.M)
    assert m, name
    return m.group(1)


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.lower())


def _locked() -> dict[str, tuple[str, int]]:
    """requirements-build-lock.txt: name -> (version, number of hashes)."""
    text = (ROOT / "requirements-build-lock.txt").read_text(encoding="utf-8")
    pattern = r"^([A-Za-z0-9_.-]+)==(\S+)((?:\s*\\\n\s+--hash=sha256:[0-9a-f]{64})*)"
    return {_norm(m.group(1)): (m.group(2), m.group(3).count("--hash=")) for m in re.finditer(pattern, text, re.M)}


def test_the_exe_is_built_from_dependencies_locked_with_hashes():
    """Every package that goes into the .exe, the ones the app asks for and the ones those bring, has an exact
    version and its hashes: a package swapped on PyPI stops the build (the user's request, 2026-12-04)."""
    locked = _locked()
    assert len(locked) > 20
    assert all(n >= 1 for _, n in locked.values()), [k for k, (_, n) in locked.items() if n < 1]
    text = (ROOT / "requirements-build-lock.txt").read_text(encoding="utf-8")
    entries = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith(("#", "--hash"))]
    assert len(entries) == len(locked), "a line in the lock without an exact version and hashes"
    for f in ("requirements.txt", "requirements-build.txt"):          # the lock says the same as the pins
        for line in (ROOT / f).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith(("#", "-r")):
                name, version = line.split("==")
                assert locked[_norm(name)][0] == version, f"{f}: {line}: regenerate the lock (CLAUDE.md, Comandos)"
    build = _workflow_job("build")
    assert "pip install --require-hashes -r requirements-build-lock.txt" in build
    assert "-r requirements-build.txt" not in build


def test_the_release_zip_gets_a_provenance_attestation():
    """Anyone can check that a zip was built by this repository's workflow, from its code
    (`gh attestation verify`): it isn't a signature, but it proves where it came from."""
    release = _workflow_job("release")
    for p in ("id-token: write", "attestations: write", "artifact-metadata: write", "contents: write"):
        assert p in release, p
    assert re.search(r"uses: actions/attest@\w+ +# v\d[\d.]*\n\s+with:\n\s+subject-path: dist/\*\.zip", release)
    assert release.index("actions/attest@") < release.index("gh release create")    # never a Release without it
    for f in ("README.md", "README.es.md", "SECURITY.md"):
        assert "gh attestation verify" in (ROOT / f).read_text(encoding="utf-8"), f


@pytest.mark.parametrize("readme, lang", [("README.md", "en"), ("README.es.md", "es")])
def test_readme_screenshots_exist_in_its_language(readme, lang):
    """README.md (English, what GitHub shows) and README.es.md: each with its screenshots
    (tools/readme_screenshots.py) and a link to the other."""
    text = (ROOT / readme).read_text(encoding="utf-8")
    imgs = re.findall(r"\((docs/img/[\w/-]+\.png)\)", text)
    assert imgs
    for img in imgs:
        assert img.startswith(f"docs/img/{lang}/") and (ROOT / img).exists(), img
    other = "README.es.md" if readme == "README.md" else "README.md"
    assert f"]({other})" in text


def test_checksum_file_works_with_sha256sum(tmp_path):
    f = tmp_path / "PlaylistTransfer-9.9.9-windows.zip"
    f.write_bytes(b"contenido")
    digest = load("build").write_checksum(f)
    raw = (tmp_path / (f.name + ".sha256")).read_bytes()
    assert raw == f"{digest}  {f.name}\n".encode() and b"\r" not in raw


def test_files_in_the_zip_root_have_ascii_names():
    build = (ROOT / "packaging" / "build.py").read_text(encoding="utf-8")
    roots = re.findall(r'app_dir / "([^"]+)"', build)
    assert roots and all(name.isascii() for name in roots), roots


@pytest.mark.parametrize("name", ["README_USER", "README_USER_EN"])
def test_user_readmes_have_clean_windows_paths(name):
    text = getattr(load("build"), name).format(version="9.9.9")
    assert "\t" not in text and "\\\\" not in text                    # no tabs (from a stray "\t") and no double backslashes
    assert r"%LOCALAPPDATA%\PlaylistTransfer" in text and r"_internal\tidalapi" in text


def test_what_the_window_needs_is_never_excluded_from_the_package():
    """clr_loader (pywebview's window) uses cffi, and cffi uses pycparser: excluding them looks harmless."""
    spec = (ROOT / "packaging" / "PlaylistTransfer.spec").read_text(encoding="utf-8")
    unused = re.search(r"UNUSED = \[(.*?)\]", spec, re.S).group(1)
    assert not {"cffi", "pycparser", "ssl", "sqlite3"} & set(re.findall(r'"(\w+)"', unused))
    assert "a.binaries =" not in spec and "a.datas =" not in spec         # pywebview looks for each architecture's DLLs


def test_the_build_stops_if_the_package_grows(tmp_path):
    build = load("build")
    big = tmp_path / "x.zip"
    big.write_bytes(b"0" * (int(build.MAX_ZIP_MB * 1e6) + 1))
    with pytest.raises(SystemExit, match="tope"):
        build.check_size(big)


def test_dotnet_trusts_the_app_files_even_marked_as_downloaded():
    """Unzipped with Windows Explorer, every file carries the mark of the web and .NET refused to load the
    window's assemblies: the app never opened. PlaylistTransfer.exe.config, next to the .exe, lets it. CI proves
    it for real on the packaged .exe (with a control without the file); this test keeps the pieces in place."""
    config = (ROOT / "packaging" / "PlaylistTransfer.exe.config").read_text(encoding="utf-8")
    assert '<loadFromRemoteSources enabled="true"/>' in config
    build = (ROOT / "packaging" / "build.py").read_text(encoding="utf-8")
    assert 'app_dir / "PlaylistTransfer.exe.config"' in build
    workflow = (ROOT / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")
    assert "Marked as downloaded from the internet, the .exe still opens" in workflow


def test_ci_checks_in_a_real_window_that_no_other_page_reaches_the_api():
    """tools/navigation_check.py opens windows, so it runs on GitHub Actions, with its negative control."""
    build = _workflow_job("build")
    assert "run: python tools/navigation_check.py" in build
    tool = (ROOT / "tools" / "navigation_check.py").read_text(encoding="utf-8")
    assert "guard=False" in tool and "must be True" in tool and "from app.main import guard_navigation" in tool
