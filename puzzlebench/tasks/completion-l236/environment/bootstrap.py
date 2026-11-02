"""Install the pinned public sfw binary used to vet packages during the image build."""
import hashlib
from pathlib import Path
import platform
import urllib.request

arch = platform.machine()
releases = {
    "x86_64": ("x86_64", "8898d0667c2165aecd695ca797473ec3a429d2ed807d4d0bf9e67c45817ea809"),
    "aarch64": ("arm64", "4d02d1c1f5d6b6444721b0a67bd0e80aab182fe7f22d692570d1c14797602c47"),
}
sfw_arch, sfw_hash = releases[arch]

def download(url, digest):
    with urllib.request.urlopen(url, timeout=180) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != digest:
        raise RuntimeError("Release hash does not match: " + url)
    return data

sfw = download("https://github.com/SocketDev/sfw-free/releases/download/v1.15.1/sfw-free-linux-" + sfw_arch, sfw_hash)
Path("/usr/local/bin/sfw").write_bytes(sfw)
Path("/usr/local/bin/sfw").chmod(0o755)
