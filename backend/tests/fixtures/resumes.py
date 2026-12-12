"""The synthetic resume golden set now lives in the package, so `jobradar resume eval`
can use it on an installed copy (M3.5a). Tests keep importing it from here."""

from jobradar.infrastructure.resume.golden import TODAY, Golden, _docx, _pdf, golden_set

__all__ = ["TODAY", "Golden", "_docx", "_pdf", "golden_set"]
