"""Publish a staged MeshTor OS draft only after verifying the exact uploaded image."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


def validate(draft, iso, digest):
    tag = draft["tag_name"]
    if (not draft["draft"] or draft["prerelease"] or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag)
            or iso.name != f"meshtor-os-{tag[1:]}-amd64.iso"):
        raise ValueError("Expected a matching stable MeshTor OS release draft")
    assets = draft["assets"]
    images = [a["name"] for a in assets if a["name"].lower().endswith(".iso")]
    if images != [iso.name] or any(a["state"] != "uploaded" for a in assets):
        raise ValueError("Expected exactly one ISO and completed uploads")
    checksums = (digest + "  " + iso.name + "\n").encode()
    remote = {a["name"]: a["digest"] for a in assets}
    if (remote.get(iso.name) != "sha256:" + digest
            or remote.get("SHA256SUMS") != "sha256:" + hashlib.sha256(checksums).hexdigest()):
        raise ValueError("Uploaded ISO or SHA256SUMS does not match the verified image")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("draft_id", type=int)
    parser.add_argument("iso", type=Path)
    parser.add_argument("--gh", default="gh", help="GitHub CLI executable")
    args = parser.parse_args()
    endpoint = f"repos/gary23w/meshtor/releases/{args.draft_id}"
    api = [args.gh, "api", endpoint]
    draft = json.loads(subprocess.check_output(api))
    with args.iso.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    validate(draft, args.iso, digest)
    subprocess.run([sys.executable, "-I", "-B", Path(__file__).with_name("garrett_release.py"),
                    "verify", args.iso], check=True)
    subprocess.run([sys.executable, "-I", "-B", Path(__file__).with_name("verify_runtime.py"),
                    args.iso, "--commit", draft["tag_name"]], check=True)
    # Recheck the draft after the network and image checks. Never publish a changed upload.
    with args.iso.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError("The local ISO changed during verification")
    current = json.loads(subprocess.check_output(api))
    validate(current, args.iso, digest)
    if current["target_commitish"] != draft["target_commitish"]:
        raise ValueError("The release target changed during verification")
    published = json.loads(subprocess.check_output(
        api + ["--method", "PATCH", "-F", "draft=false", "-f", "make_latest=true"]))
    print(published["html_url"])


if __name__ == "__main__":
    main()
