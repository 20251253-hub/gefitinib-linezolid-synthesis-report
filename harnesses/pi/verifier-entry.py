"""Run one preapproved helper with sibling imports in isolated Python mode."""

from pathlib import Path
import runpy
import sys


if __name__ == "__main__":
    helper = Path(sys.argv[1]).resolve(strict=True)
    sys.argv = [str(helper), *sys.argv[2:]]
    sys.path.insert(0, str(helper.parent))
    runpy.run_path(str(helper), run_name="__main__")
