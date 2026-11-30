import sys
from pathlib import Path

FUNCTIONS_DIR = Path(__file__).resolve().parents[2] / "functions"


def test_function_app_registers_triggers() -> None:
    sys.path.insert(0, str(FUNCTIONS_DIR))
    try:
        import function_app
    finally:
        sys.path.remove(str(FUNCTIONS_DIR))
    names = {f.get_function_name() for f in function_app.app.get_functions()}
    assert names == {"market_daily", "erp_extract_arrived"}
