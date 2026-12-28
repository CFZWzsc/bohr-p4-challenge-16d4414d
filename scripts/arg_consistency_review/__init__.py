"""Clean-room full-text manuscript indexing, cross-section argument auditing, and contract verification."""

from __future__ import annotations

__version__ = "1.0.0"

from .claim_alignment_engine import ClaimAlignmentEngine
from .manuscript_indexer import IndexedCorpus, ManuscriptIndexer
from .review_contract_auditor import ReviewContractAuditor
from .selftest_suite import run_selftest_suite

__all__ = [
    "__version__",
    "ClaimAlignmentEngine",
    "IndexedCorpus",
    "ManuscriptIndexer",
    "ReviewContractAuditor",
    "run_selftest_suite",
]
