"""Poll the registry from an approved, direct workflow. Never print candidate content."""
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

from checker.problem import CheckerError, FILE_PART, VERSION, imports
from checker.statement import validate


SEALED = Path("statement/job.enc")
VERDICT = Path("verdict/verdict.enc")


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


def crypt(data, *mode):
    """AES with the key in STATEMENT_KEY. Whatever leaves a job may be public."""
    return subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-pass", "env:STATEMENT_KEY", *mode],
                          input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True).stdout


def seal(path, data):
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(crypt(json.dumps(data).encode()))


def unseal(path):
    return json.loads(crypt(path.read_bytes(), "-d"))


def output(**values):
    with open(os.environ["GITHUB_OUTPUT"], "a") as file:
        for name, value in values.items():
            print(f"{name}={value}", file=file)


def pick():
    """Take the next task. Runs with a token and never with Lean."""
    job = request({"task": "next"})
    if not job:
        print("Nothing is waiting.")
        return
    if "certificate" in job:
        if not re.fullmatch("CERT-[A-Z0-9]+v[0-9]+", job["certificate"]):
            raise ValueError("Unexpected certificate ID")
        if available(job["repository"], job["commit"]):
            output(certificate=job["certificate"])
        else:
            request({"task": "unavailable", "certificate": job["certificate"]})
        return
    if type(job["id"]) is not int or not re.fullmatch("[a-f0-9]{64}", job["hash"]):
        raise ValueError("Unexpected statement")
    os.environ["STATEMENT_KEY"] = key = secrets.token_hex(32)
    seal(SEALED, job)
    output(statement=job["id"], hash=job["hash"], key=key)


def compile_statement():
    """Compile a statement. Runs without a token."""
    job = unseal(SEALED)
    if job["lean"] != job["mathlib"] or job["lean"] != "v4.37.1":
        raise ValueError("Unsupported release")
    modules = sorted({m for m in imports(job["source"]) if m.split(".")[0] == "Mathlib"
                      and all(FILE_PART.fullmatch(p) for p in m.split("."))})
    # Neither the key nor GitHub's variables reach toolchain setup or Lean.
    clean = {k: os.environ[k] for k in ("PATH", "HOME")}
    subprocess.run(["bash", "scripts/sandbox.sh"], env=clean, check=True, stdout=subprocess.DEVNULL)
    setup = subprocess.run(["scripts/workspace.sh", job["lean"], job["mathlib"],
                            *(modules or ["Mathlib.Tactic.NormNum"])],
                           env=clean,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if setup.returncode:
        raise RuntimeError("Could not prepare the requested Mathlib modules")
    verdict = {"passed": True, "message": ""}
    try:
        validate(job["source"], Path("workspace"), job["parts"], job["namespace"],
                 job["lean"], isolated=True)
    except ValueError as error:
        verdict = {"passed": False, "message": str(error)[:3000]}
    except CheckerError:
        raise RuntimeError("Statement checker unavailable") from None
    seal(VERDICT, verdict)


def report():
    """Send the verdict. Only the verdict comes from the job that ran Lean."""
    verdict = unseal(VERDICT)
    if type(verdict["passed"]) is not bool or type(verdict["message"]) is not str:
        raise ValueError("Unexpected verdict")
    request({"task": "statement", "id": int(os.environ["STATEMENT_ID"]), "hash": os.environ["STATEMENT_HASH"],
             "passed": verdict["passed"], "message": verdict["message"][:3000]})
    print("Reported.")


if __name__ == "__main__":
    {"pick": pick, "compile": compile_statement, "report": report}[sys.argv[1]]()
