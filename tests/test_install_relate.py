import concurrent.futures
import hashlib
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "install_relate.sh"
KEY = ROOT / "distribution" / "release-signing-key.pub"
TAG = "v1.6.0"
ASSET = "relate-linux-amd64"
BASE = "https://github.com/relatedb/relate/releases/download"
CACHE = Path("/tmp/relatetrace-release-cache")
EXPECTED_ASSET_SHA256 = "b4c5e0884d93d4ecc4af15e4e618dc3750814c7861f021aa60dcf13b7ff90c93"


def run_install(env_extra, timeout=180):
    env = os.environ.copy()
    env.update(env_extra)
    return subprocess.run(
        ["bash", str(SCRIPT)],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_part(url, start, end, target):
    subprocess.run(
        ["curl", "-fsSL", "--range", f"{start}-{end}", "-o", str(target), url],
        check=True,
        timeout=180,
    )


def download_asset_parallel(url, target):
    head = subprocess.run(
        ["curl", "-fsSIL", url], text=True, capture_output=True, check=True, timeout=60
    ).stdout
    lengths = [
        int(line.split(":", 1)[1].strip())
        for line in head.splitlines()
        if line.lower().startswith("content-length:")
    ]
    assert lengths
    size = lengths[-1]
    parts = 16
    chunk = (size + parts - 1) // parts
    jobs = []
    for index in range(parts):
        start = index * chunk
        end = min(start + chunk - 1, size - 1)
        if start <= end:
            jobs.append((index, start, end, target.with_suffix(f".part{index}")))
    with concurrent.futures.ThreadPoolExecutor(max_workers=parts) as pool:
        list(pool.map(lambda job: download_part(url, job[1], job[2], job[3]), jobs))
    assembling = target.with_suffix(".downloading")
    with assembling.open("wb") as output:
        for _, _, _, part in jobs:
            output.write(part.read_bytes())
    assert assembling.stat().st_size == size
    assert sha256(assembling) == EXPECTED_ASSET_SHA256
    assembling.replace(target)


def fetch_upstream():
    assert SCRIPT.exists()
    CACHE.mkdir(parents=True, exist_ok=True)
    for name in ["SHA256SUMS", "SHA256SUMS.sig"]:
        target = CACHE / name
        if not target.exists():
            subprocess.run(
                ["curl", "-fsSL", "-o", str(target), f"{BASE}/{TAG}/{name}"],
                check=True,
                timeout=60,
            )
    asset = CACHE / ASSET
    if asset.exists() and sha256(asset) != EXPECTED_ASSET_SHA256:
        asset.unlink()
    if not asset.exists():
        download_asset_parallel(f"{BASE}/{TAG}/{ASSET}", asset)
    return {name: (CACHE / name).read_bytes() for name in [ASSET, "SHA256SUMS", "SHA256SUMS.sig"]}


def write_layout(root, files):
    release = root / TAG
    release.mkdir(parents=True)
    for name, data in files.items():
        (release / name).write_bytes(data)
    return "file://" + str(root)


def fresh_dest(tmp_path, existing=False):
    dest = tmp_path / "missing-parent" / "bin"
    if existing:
        dest.mkdir(parents=True)
        (dest / "sentinel").write_text("keep me")
        (dest / "relate").write_bytes(b"old binary")
    return dest


def assert_missing_or_unchanged(dest, existed):
    if not existed:
        assert not dest.exists()
        return
    assert (dest / "sentinel").read_text() == "keep me"
    assert (dest / "relate").read_bytes() == b"old binary"


def test_key_fingerprint_is_pinned():
    result = subprocess.run(
        ["ssh-keygen", "-lf", str(KEY)], text=True, capture_output=True, check=False
    )
    assert result.returncode == 0
    assert "SHA256:BfnIA0YD0h+ldihdq8V1k/xFY91lm8mRCuVS21+3kzA" in result.stdout


def test_a_unreachable_release_base_is_refused_without_writing_destination(tmp_path):
    assert SCRIPT.exists()
    for existing in [False, True]:
        dest = fresh_dest(tmp_path / ("existing" if existing else "missing"), existing)
        base = "file://" + str(tmp_path / "no-such-release-base")
        result = run_install({"RELATE_RELEASE_BASE": base, "RELATE_BIN_DIR": str(dest)})
        assert result.returncode != 0
        assert base in result.stderr + result.stdout
        assert TAG in result.stderr + result.stdout
        assert_missing_or_unchanged(dest, existing)


def test_b_truncated_binary_is_refused_by_checksum_without_writing_destination(tmp_path):
    assert SCRIPT.exists()
    upstream = fetch_upstream()
    files = {
        "SHA256SUMS": upstream["SHA256SUMS"],
        "SHA256SUMS.sig": upstream["SHA256SUMS.sig"],
        ASSET: b"truncated\n",
    }
    base = write_layout(tmp_path / "release", files)
    for existing in [False, True]:
        dest = fresh_dest(tmp_path / ("existing" if existing else "missing"), existing)
        result = run_install({"RELATE_RELEASE_BASE": base, "RELATE_BIN_DIR": str(dest)})
        assert result.returncode != 0
        assert_missing_or_unchanged(dest, existing)


def test_c_changed_manifest_is_refused_by_signature_without_writing_destination(tmp_path):
    assert SCRIPT.exists()
    upstream = fetch_upstream()
    changed = upstream["SHA256SUMS"].replace(b"b4c5", b"b4c6", 1)
    files = {
        "SHA256SUMS": changed,
        "SHA256SUMS.sig": upstream["SHA256SUMS.sig"],
        ASSET: upstream[ASSET],
    }
    base = write_layout(tmp_path / "release", files)
    for existing in [False, True]:
        dest = fresh_dest(tmp_path / ("existing" if existing else "missing"), existing)
        result = run_install({"RELATE_RELEASE_BASE": base, "RELATE_BIN_DIR": str(dest)})
        assert result.returncode != 0
        assert_missing_or_unchanged(dest, existing)


def test_e_multi_asset_manifest_checks_only_selected_asset_and_installs(tmp_path):
    assert SCRIPT.exists()
    upstream = fetch_upstream()
    base = write_layout(tmp_path / "release", upstream)
    dest = fresh_dest(tmp_path / "dest", existing=False)
    result = run_install({"RELATE_RELEASE_BASE": base, "RELATE_BIN_DIR": str(dest)})
    assert result.returncode == 0, result.stdout + result.stderr
    assert (dest / "relate").exists()
    version = subprocess.run(
        [str(dest / "relate"), "--version"], text=True, capture_output=True, check=False
    )
    assert version.returncode == 0
    assert "Relate v1.6.0" in version.stdout + version.stderr


def test_d_live_release_installs_after_checks(tmp_path):
    assert SCRIPT.exists()
    dest = fresh_dest(tmp_path / "live-dest", existing=False)
    result = run_install({"RELATE_BIN_DIR": str(dest)}, timeout=240)
    assert result.returncode == 0, result.stdout + result.stderr
    version = subprocess.run(
        [str(dest / "relate"), "--version"], text=True, capture_output=True, check=False
    )
    assert version.returncode == 0
    assert "Relate v1.6.0" in version.stdout + version.stderr


def test_no_release_artifacts_are_left_in_repository():
    ignored = {"relate-linux-amd64", "SHA256SUMS", "SHA256SUMS.sig", "allowed_signers"}
    result = subprocess.run(
        ["git", "status", "--porcelain"], cwd=ROOT, text=True, capture_output=True, check=True
    )
    paths = [line[3:] for line in result.stdout.splitlines()]
    assert not any(Path(path).name in ignored for path in paths)
