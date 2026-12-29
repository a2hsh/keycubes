"""Where the clone of nvaccess/nvda is, with its release tags."""
import os
from pathlib import Path

#: Next to the project folder, unless the environment variable NVDA_CLONE has another path.
NVDA = Path(os.environ.get("NVDA_CLONE") or Path(__file__).resolve().parents[3] / "nvda")
