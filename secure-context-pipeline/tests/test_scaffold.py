"""P0-T1: smoke tests — the scaffold imports and the async harness runs."""
import asyncio
import importlib

import pytest

PACKAGES = [
    "core",
    "store",
    "detection",
    "obfuscation",
    "obfuscation.strategies",
    "obfuscation.engine",
    "vault",
    "pipeline",
    "deobfuscation",
    "audit",
    "observability",
]


@pytest.mark.parametrize("pkg", PACKAGES)
def test_package_importable(pkg: str) -> None:
    assert importlib.import_module(pkg) is not None


async def test_async_harness_runs() -> None:
    await asyncio.sleep(0)
    assert True
