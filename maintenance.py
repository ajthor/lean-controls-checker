"""Poll the registry from an approved, direct workflow. Never print candidate content."""
import hashlib
import json
import os
import re
import urllib.error
import subprocess
import urllib.request
from pathlib import Path

from checker.problem import CheckerError, FILE_PART, VERSION, imports
from checker.statement import validate


def request(data):
    body = json.dumps(data).encode()
    aud = "lean-registry:" + hashlib.sha256(body).hexdigest()
    token_request = urllib.request.Request(
        os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"] + "&audience=" + aud,
        headers={"Authorization": "Bearer " + os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]})
    with urllib.request.urlopen(token_request, timeout=20) as response:
        token = json.load(response)["value"]
    req = urllib.request.Request(os.environ["REGISTRY"] + "/api/maintenance", body, headers={
        "Authorization": "Bearer " + token, "Content-Type": "application/json",
        "User-Agent": f"checker/{VERSION}"})
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.load(response)


def available(repository, commit):
    """Treat only an explicit missing commit as unavailable. A rate limit is inconclusive."""
    if (not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", repository) or
            not re.fullmatch(r"[a-f0-9]{40}", commit)):
        raise ValueError("Invalid certificate source")
    url = f"https://api.github.com/repos/{repository}/commits/{commit}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=15):
            return True
    except urllib.error.HTTPError as error:
        return error.code not in (404, 410)
    except OSError:
        return True


def main():
    job = request({"task": "next"})
    if not job:
        return
    if "certificate" in job:
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            if not re.fullmatch("CERT-[A-Z0-9]+v[0-9]+", job["certificate"]):
                raise ValueError("Unexpected certificate ID")
            if not available(job["repository"], job["commit"]):
                request({"task": "unavailable", "certificate": job["certificate"]})
                return
            print("certificate=" + job["certificate"], file=output)
        return
    if job["lean"] != job["mathlib"] or job["lean"] != "v4.37.1":
        raise ValueError("Unsupported release")
    modules = sorted({m for m in imports(job["source"]) if m.split(".")[0] == "Mathlib"
                      and all(FILE_PART.fullmatch(p) for p in m.split("."))})
    # No GitHub credentials reach toolchain setup or Lean.
    clean = {k: os.environ[k] for k in ("PATH", "HOME")}
    subprocess.run(["bash", "scripts/sandbox.sh"], env=clean, check=True, stdout=subprocess.DEVNULL)
    setup = subprocess.run(["scripts/workspace.sh", job["lean"], job["mathlib"],
                            *(modules or ["Mathlib.Tactic.NormNum"])],
                           env=clean,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if setup.returncode:
        raise RuntimeError("Could not prepare the requested Mathlib modules")
    result = dict(task="statement", id=job["id"], hash=job["hash"], passed=True, message="")
    try:
        validate(job["source"], Path("workspace"), job["parts"], job["namespace"],
                 job["lean"], isolated=True)
    except ValueError as error:
        result.update(passed=False, message=str(error)[:3000])
    except CheckerError:
        raise RuntimeError("Statement checker unavailable") from None
    request(result)


if __name__ == "__main__":
    main()
