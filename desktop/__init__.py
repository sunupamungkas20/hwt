"""Handwrite Studio - a native desktop front-end for the handwritten PDF overlay toolkit."""
from __future__ import annotations

import warnings

# PyMuPDF 2.x keeps the legacy ``fitz`` shim but prints a deprecation warning.
# The toolkit still supports PyMuPDF 1.x, so keep using the compatible import.
warnings.filterwarnings("ignore", message=r"The `fitz` API is deprecated.*", category=FutureWarning)

__version__ = "1.0.0"
