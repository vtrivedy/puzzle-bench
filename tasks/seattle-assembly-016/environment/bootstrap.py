"""Install pinned public sfw and stock Codex binaries during the image build."""
import hashlib
import io
from pathlib import Path
import platform
import tarfile
import urllib.request

arch = platform.machine()
releases = {
    "x86_64": ("x86_64", "8898d0667c2165aecd695ca797473ec3a429d2ed807d4d0bf9e67c45817ea809", "84091ae20c65fcc7d4120db97d1bd57d7ff8df9c7609fb781c78c2ebbd4f5a28"),
    "aarch64": ("arm64", "4d02d1c1f5d6b6444721b0a67bd0e80aab182fe7f22d692570d1c14797602c47", "b9f8ef5f98e46ced4dbbd3756a4223e3ee299a457ff488a3305bea455da8b5b8"),
}
sfw_arch, sfw_hash, codex_hash = releases[arch]

def download(url, digest):
    with urllib.request.urlopen(url, timeout=180) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != digest:
        raise RuntimeError("Release hash does not match: " + url)
    return data

sfw = download("https://github.com/SocketDev/sfw-free/releases/download/v1.15.1/sfw-free-linux-" + sfw_arch, sfw_hash)
Path("/usr/local/bin/sfw").write_bytes(sfw)
Path("/usr/local/bin/sfw").chmod(0o755)
name = "codex-" + arch + "-unknown-linux-musl"
archive = download("https://github.com/openai/codex/releases/download/rust-v0.144.1/" + name + ".tar.gz", codex_hash)
with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as handle:
    with handle.extractfile(name) as binary:
        Path("/usr/local/bin/codex").write_bytes(binary.read())
Path("/usr/local/bin/codex").chmod(0o755)
