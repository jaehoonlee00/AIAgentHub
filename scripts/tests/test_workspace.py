import importlib

import pytest


@pytest.mark.parametrize(
    "package",
    ["aiagenthub_api", "aiagenthub_harness", "expense_ledger", "aiagenthub_db", "aiagenthub_evals"],
)
def test_package_can_be_imported(package: str) -> None:
    importlib.import_module(package)
