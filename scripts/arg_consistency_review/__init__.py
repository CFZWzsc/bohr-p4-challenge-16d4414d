"""Clean-room full-text manuscript indexing, cross-section argument auditing, companion publishing, and contract verification."""

from __future__ import annotations

__version__ = "2.0.0"

from .claim_alignment_engine import ClaimAlignmentEngine
from .companion_exporter import CompanionArtifactPublisher
from .manuscript_indexer import IndexedCorpus, ManuscriptIndexer
from .review_contract_auditor import ReviewContractAuditor
from .selftest_suite import run_selftest_suite

__all__ = [
    "__version__",
    "ClaimAlignmentEngine",
    "CompanionArtifactPublisher",
    "IndexedCorpus",
    "ManuscriptIndexer",
    "ReviewContractAuditor",
    "run_selftest_suite",
]
