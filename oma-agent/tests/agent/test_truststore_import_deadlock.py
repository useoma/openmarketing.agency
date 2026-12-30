"""``install_truststore`` racing another thread's first ``import requests`` or ``import urllib3``.

``truststore`` patches urllib3 through ``urllib3.util.ssl_``: that takes the submodule's import lock first and the
package's second. A thread importing the package takes them the other way round, and CPython fails one of the two with
``_DeadlockError``. The workspace hit it on every fresh install: the model catalog starts OpenRouter's background
refresh (which installs truststore) and then imports ``requests`` itself, so the setup page had no provider list.
When truststore lost instead, the whole process went without the operating system's certificates.

Runs in a subprocess for a pristine ``sys.modules``.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

_RACE = """
import importlib, sys, threading, time

importing = threading.Event()

class HoldUrllib3:
    # The importing thread pauses while it holds the lock of the urllib3 package.
    def find_spec(self, name, path=None, target=None):
        if name == "urllib3":
            importing.set()
            time.sleep(0.5)
        return None

failed = []
def load():
    try:
        importlib.import_module(sys.argv[1])
    except BaseException as error:
        failed.append(repr(error))

from agent import ssl_verify
sys.meta_path.insert(0, HoldUrllib3())
thread = threading.Thread(target=load)
thread.start()
importing.wait(30)
print("installed", ssl_verify.install_truststore())
thread.join(60)
print("failed", failed)
"""


@pytest.mark.parametrize("package", ["requests", "urllib3"])
def test_truststore_and_a_first_import_on_another_thread_both_succeed(package):
    done = subprocess.run([sys.executable, "-c", _RACE, package], capture_output=True, text=True, encoding="utf-8",
                          timeout=120, cwd=REPO_ROOT, env={**os.environ, "PYTHONPATH": str(REPO_ROOT)}, check=False)
    assert done.stdout.splitlines() == ["installed True", "failed []"], done.stderr
