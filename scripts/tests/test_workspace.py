import importlib

import pytest


@pytest.mark.parametrize(
    "package",
    [
        "aiagenthub_api",
        "aiagenthub_approvals",
        "aiagenthub_console",
        "aiagenthub_harness",
        "expense_ledger",
        "aiagenthub_db",
        "aiagenthub_evals",
        "aiagenthub_context",
        "aiagenthub_contract_check",
        "aiagenthub_contract_check.ext_mcp_pb2_grpc",
    ],
)
def test_package_can_be_imported(package: str) -> None:
    importlib.import_module(package)
