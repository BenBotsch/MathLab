"""One BLAS thread without help from the caller, and a time limit for tests (F-26.27)."""

import os
import subprocess
import sys

import pytest

# Asks the OpenBLAS that NumPy bundles for its thread count. Other BLAS builds print nothing.
_PROBE = """
import ctypes
from pathlib import Path

import mathlab.training
import numpy

libs = Path(numpy.__file__).parent.parent / "numpy.libs"
for path in libs.glob("*openblas*"):
    print(ctypes.CDLL(str(path)).scipy_openblas_get_num_threads64_())
"""


def _threads(**variables: str) -> str:
    env = {
        name: value
        for name, value in os.environ.items()
        if name not in {"OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "GOTO_NUM_THREADS"}
    }
    result = subprocess.run(
        [sys.executable, "-c", _PROBE],
        env=env | variables,
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    if not result.stdout:
        pytest.skip("NumPy does not bundle OpenBLAS here")
    return result.stdout.strip()


def test_training_uses_one_blas_thread_without_a_variable_of_the_caller() -> None:
    assert _threads() == "1"


def test_a_thread_count_set_by_the_caller_wins() -> None:
    if (os.cpu_count() or 1) < 2:
        pytest.skip("OpenBLAS never uses more threads than there are cores")
    assert _threads(OPENBLAS_NUM_THREADS="2") == "2"


def test_a_slow_test_dumps_its_stack(pytestconfig: pytest.Config) -> None:
    assert float(pytestconfig.getini("faulthandler_timeout")) == 300
