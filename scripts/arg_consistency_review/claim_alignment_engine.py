"""Five-voice framing disambiguation, cross-section alignment, citation boundary, and PRISMA/RoB 2/GRADE engine."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .manuscript_indexer import IndexedCorpus, SentenceSpan


@dataclass
class QuantToken:
    kind: str
    raw: str
    value: float | None
    secondary_value: float | None
    unit: str
    operator: str
    context_cues: list[str]
    anchor_id: str
    section_key: str
    source_file: str
    framing: str
    quote: str


@dataclass
class AlignmentAlert:
    alert_id: str
    alert_type: str
    severity_hint: str
    category_hint: str
    verdict_class: str
    summary: str
    anchor_a: str
    quote_a: str
    anchor_b: str = ""
    quote_b: str = ""
    facet_hint: str = ""
    impacts_core_conclusion: bool = False
    remediable_by_text_edit: bool = True
    impacts_reproducibility: bool = False
    evidence_detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class FalsePositiveRecord:
    anchor_id: str
    section_key: str
    voice: str
    quote: str
    rationale: str


@dataclass
class CitationCheckRecord:
    citation_marker: str
    anchor_id: str
    section_key: str
    availability: str
    verdict: str
    quote: str
    note: str


@dataclass
class ConsistentPairRecord:
    pair_id: str
    facet: str
    anchor_a: str
    anchor_b: str
    quote_a: str
    quote_b: str
    summary: str


@dataclass
class AlignmentReport:
    framing_counts: dict[str, int]
    quant_token_count: int
    author_claim_count: int
    alerts: list[AlignmentAlert] = field(default_factory=list)
    false_positive_exclusions: list[FalsePositiveRecord] = field(default_factory=list)
    citation_checks: list[CitationCheckRecord] = field(default_factory=list)
    consistent_pairs: list[ConsistentPairRecord] = field(default_factory=list)
    numeric_snapshots: list[dict[str, Any]] = field(default_factory=list)
    prisma_summary: dict[str, Any] = field(default_factory=dict)
    rob2_summary: dict[str, Any] = field(default_factory=dict)
    grade_summary: dict[str, Any] = field(default_factory=dict)
    section_snapshots: dict[str, list[dict[str, Any]]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "framing_counts": self.framing_counts,
            "quant_token_count": self.quant_token_count,
            "author_claim_count": self.author_claim_count,
            "alert_count": len(self.alerts),
            "alerts": [asdict(a) for a in self.alerts],
            "false_positive_exclusions": [asdict(x) for x in self.false_positive_exclusions],
            "citation_checks": [asdict(c) for c in self.citation_checks],
            "consistent_pairs": [asdict(p) for p in self.consistent_pairs],
            "numeric_snapshots": self.numeric_snapshots,
            "prisma_summary": self.prisma_summary,
            "rob2_summary": self.rob2_summary,
            "grade_summary": self.grade_summary,
            "section_snapshots": self.section_snapshots,
        }


ATTRIBUTED_CITATION_RE = re.compile(
    r"(?:"
    r"\b[A-Z][a-z]+(?:\s+et\s+al\.?|\s+and\s+[A-Z][a-z]+)\s*\(\d{4}[a-z]?\)\s*(?:reported|found|showed|observed|suggested|estimated|demonstrated|argued|claimed)"
    r"|(?:previous|prior|earlier)\s+(?:studies|work|literature|reports)\s*(?:by\s+[A-Z][a-z]+(?:\s+et\s+al\.?)?\s*\(\d{4}[a-z]?\)|\[\d+(?:[,\-–]\d+)*\]|\([^)]*\d{4}[^)]*\))?\s*(?:reported|found|showed|suggested|observed|estimated|claimed)"
    r"|(?:another|other)\s+(?:study|synthesis|meta-analysis|review|report)\s+(?:claimed|reported|found|estimated)"
    r"|according\s+to\s+(?:[A-Z][a-z]+|\[\d+\])"
    r"|前人研究|已有研究|既往研究|据文献|文献\s*\[\d+\]\s*(?:报道|指出|表明|发现)"
    r")",
    re.IGNORECASE,
)

HYPOTHETICAL_RE = re.compile(
    r"(?:"
    r"\b(?:we\s+hypothesize\s+that|under\s+a\s+hypothetical|hypothetically|assuming\s+that|suppose\s+that|if\s+[^,.]{3,55}\s+(?:were|control|controlled)|could\s+plausibly|might\s+exceed|counterfactual|thought\s+experiment|projection\s+scenario|simulated\s+scenario|future\s+controlled\s+incubations?)\b"
    r"|假设情形|我们假设|假定条件下|在假设|若假定|理论情景下|反事实情景|模拟情景下|理论推测"
    r")",
    re.IGNORECASE,
)

CONTROL_SENSITIVITY_RE = re.compile(
    r"(?:"
    r"\b(?:control\s+group|negative\s+control|positive\s+control|abiotic\s+negative\s+control|inactive\s+control|sham\s+group|placebo\s+group|unexposed\s+control|baseline\s+control|baseline\s+comparator|ablation\s+(?:study|experiment)|leave-one-out)\b"
    r"|对照组|阴性对照|阳性对照|空白对照|安慰剂组|假手术组|未暴露对照|消融实验"
    r")",
    re.IGNORECASE,
)

EXPLICIT_LIMITATION_RE = re.compile(
    r"(?:"
    r"\b(?:remain(?:s)?\s+(?:an?\s+)?important\s+limitations?|a\s+key\s+limitation|limitation\s+of\s+this\s+study|we\s+did\s+not\s+perform|was\s+not\s+reported|were\s+not\s+reported|cannot\s+establish\s+causality|does\s+not\s+establish\s+causality|lack\s+of\s+[^,.]{2,40}resampling)\b"
    r"|本研究局限|局限性在于|未能开展|未报告该|无法确立因果"
    r")",
    re.IGNORECASE,
)

OBSERVATIONAL_DESIGN_RE = re.compile(
    r"(?:"
    r"\b(?:observational|cross-sectional|retrospective|case-control|ecological\s+study|correlational\s+(?:design|analysis|study)|survey-based|without\s+(?:experimental|randomization)|non-randomized)\b"
    r"|观察性研究|横断面|回顾性队列|回顾性研究|病例对照|相关性分析|生态学研究|非随机"
    r")",
    re.IGNORECASE,
)

EXPERIMENTAL_DESIGN_RE = re.compile(
    r"(?:"
    r"\b(?:randomized\s+controlled\s+trial|\bRCT\b|double-blind\s+randomized|interventional\s+trial|causal\s+perturbation|knockout\s+experiment|random\s+assignment)\b"
    r"|随机对照试验|双盲随机|干预试验|基因敲除实验|随机分组干预"
    r")",
    re.IGNORECASE,
)

STRONG_CAUSAL_RE = re.compile(
    r"(?:"
    r"\b(?:proves?\s+(?:that|a\s+causal|causal)|directly\s+(?:causes?|drives?|leads?\s+to)|causally\s+(?:drives?|increases?|reduces?|boosts?|determines?)|confirms?\s+(?:a\s+)?causal|establishes?\s+causality|definitively\s+demonstrates?\s+causal|determines?\s+the\s+decline)\b"
    r"|证明了.*因果|直接导致|证实了.*因果关系|直接驱动|因果驱动|确证因果"
    r")",
    re.IGNORECASE,
)

CAUSAL_NEGATION_RE = re.compile(
    r"\b(?:cannot|could\s+not|does\s+not|do\s+not|did\s+not|fail(?:s|ed)?\s+to|not\s+sufficient\s+to)\s+(?:prove|establish|confirm|demonstrate)\b|不能证明|无法确立",
    re.IGNORECASE,
)

SIGNIFICANT_CLAIM_RE = re.compile(
    r"\b(?:statistically\s+significant(?:ly)?|significantly\s+(?:and\s+[a-z]+\s+)?(?:higher|lower|increased|increases|reduced|reduces|boosts|improves|elevated|greater)|significant\s+(?:increase|gain|reduction|surge|improvement))\b|统计显著|显著(?:提高|增加|下降|改善)",
    re.IGNORECASE,
)

NONSIG_PHRASE_RE = re.compile(
    r"\b(?:not\s+statistically\s+significant|non-significant|not\s+significant|no\s+significant\s+difference|did\s+not\s+differ)\b|无显著差异|不具统计学显著|非显著",
    re.IGNORECASE,
)

INTRO_PROMISE_RE = re.compile(
    r"(?:"
    r"\b(?:we\s+(?:aim|seek|propose|intend)\s+to|promise\s+to\s+(?:evaluate|analyze|examine|deliver|test|assess)|(?:specifically\s+)?commit\s+to\s+(?:delivering|evaluating|analyzing|reporting|testing)|we\s+(?:additionally|also|specifically|further)\s+(?:evaluate|analyze|examine|investigate|quantify|assess|test|model)|this\s+study\s+(?:investigates|evaluates|examines|quantifies)|our\s+(?:second|third|final)\s+objective\s+is\s+to)\b"
    r"|本文旨在|本研究拟|承诺在结果中|我们进一步(?:分析|评估|考察|检验|量化)|本工作重点(?:考察|分析|验证)"
    r")",
    re.IGNORECASE,
)

OMISSION_ADMISSION_RE = re.compile(
    r"\b(?:were\s+not\s+reported|was\s+not\s+reported|did\s+not\s+perform|was\s+not\s+performed|were\s+not\s+conducted|not\s+available\s+in\s+this\s+dataset|omitted\s+from\s+results)\b|未在结果中报告|未能实施|未开展该",
    re.IGNORECASE,
)

ATTRITION_EXPLAIN_RE = re.compile(
    r"\b(?:screened|initially\s+collected|discarded|excluded|inactive\s+control|abiotic\s+negative\s+control|attrition|removed\s+prior)\b|初筛|剔除|排除|空白对照",
    re.IGNORECASE,
)

UNIT_MEASURE_RE = re.compile(
    r"(?<!\w)([-+]?\d+(?:\.\d+)?)\s*(?:±\s*\d+(?:\.\d+)?)?\s*"
    r"(mmol(?:\s*m-?2\s*d-?1)?|g\s*C\s*m-?2\s*yr-?1|μmol|umol|mg/L|mg/kg|ug/mL|μg/mL|mM|μM|uM|um|μm|kg|km|mL|ms|Hz|°C|K|MPa|GPa|mAh|eV|fold)\b"
)

IN_TEXT_BRACKET_CITE_RE = re.compile(r"\[(\d{1,3}(?:\s*[,;\-–]\s*\d{1,3})*)\]")

METRIC_CUE_WORDS = {
    "reduction", "decline", "decrease", "increase", "increased", "increases", "growth", "gain", "surge",
    "higher", "lower", "change", "difference", "effect", "runoff", "discharge", "flux", "burial",
    "carbon", "oxidation", "methane", "sulfide", "sequestration", "storage", "canopy", "diversity",
    "shannon", "accuracy", "precision", "recall", "auc", "rmse", "mae", "r2", "mortality", "survival",
    "incidence", "prevalence", "efficiency", "yield", "concentration", "temperature", "mass",
    "melt", "ablation", "retention", "sensitivity", "specificity", "error", "bias", "latency",
    "下降", "减少", "增加", "上升", "增幅", "径流", "通量", "碳", "埋藏", "氧化", "准确率", "精度", "死亡率", "效率", "浓度", "消融", "误差",
}

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "were", "was", "are", "into", "their",
    "have", "been", "also", "more", "than", "between", "across", "during", "using", "based",
    "study", "paper", "analysis", "results", "methods", "section", "table", "figure", "data",
    "model", "values", "showed", "found", "observed", "reported", "significant", "significantly",
    "statistically", "synthetic", "demo", "survey", "field", "measurements", "these", "which",
    "after", "prior", "under", "elevated", "compared", "within", "total", "mean", "across",
}


class ClaimAlignmentEngine:
    """Runs 5-voice framing filter, quantitative/statistical reconciliation, citation boundary, and PRISMA/RoB 2/GRADE checks."""

    def analyze(self, corpus: IndexedCorpus) -> AlignmentReport:
        framing_counts = {
            "author_claim": 0,
            "attributed_citation": 0,
            "explicit_hypothesis": 0,
            "control_or_sensitivity": 0,
            "explicit_limitation": 0,
        }
        tokens: list[QuantToken] = []
        alerts: list[AlignmentAlert] = []
        fp_exclusions: list[FalsePositiveRecord] = []
        section_snapshots: dict[str, list[dict[str, Any]]] = {}
        numeric_snapshots: list[dict[str, Any]] = []

        sentence_framings: dict[str, str] = {}
        for sp in corpus.all_sentences:
            if sp.section_key == "references":
                sentence_framings[sp.anchor_id] = "reference_entry"
                continue
            framing = self.classify_framing(sp.text, sp.section_key)
            sentence_framings[sp.anchor_id] = framing
            framing_counts[framing] = framing_counts.get(framing, 0) + 1
            if framing != "author_claim":
                fp_exclusions.append(
                    FalsePositiveRecord(
                        anchor_id=sp.anchor_id,
                        section_key=sp.section_key,
                        voice=framing,
                        quote=sp.text[:220],
                        rationale=self._exclusion_rationale(framing),
                    )
                )
            extracted = self.extract_quant_tokens(sp, framing)
            tokens.extend(extracted)
            if extracted:
                section_snapshots.setdefault(sp.section_key, []).append(
                    {
                        "anchor_id": sp.anchor_id,
                        "framing": framing,
                        "tokens": [f"{t.kind}:{t.raw}" for t in extracted[:6]],
                    }
                )
                for t in extracted:
                    numeric_snapshots.append(
                        {
                            "anchor_id": t.anchor_id,
                            "section": t.section_key,
                            "source_file": t.source_file,
                            "metric_kind": t.kind,
                            "raw_token": t.raw,
                            "numeric_val": "" if t.value is None else t.value,
                            "unit": t.unit,
                            "voice": t.framing,
                            "excerpt": t.quote[:140],
                        }
                    )

        alert_seq = 0

        def next_id(prefix: str) -> str:
            nonlocal alert_seq
            alert_seq += 1
            return f"{prefix}-{alert_seq:02d}"

        alerts.extend(self._check_sample_size_reconciliation(corpus, tokens, next_id))
        alerts.extend(self._check_percentage_and_metric_alignment(tokens, next_id))
        alerts.extend(self._check_significance_spin(corpus, tokens, sentence_framings, next_id))
        alerts.extend(self._check_ci_arithmetic(tokens, next_id))
        alerts.extend(self._check_causal_overclaim(corpus, sentence_framings, next_id))
        alerts.extend(self._check_intro_promise_delivery(corpus, sentence_framings, next_id))
        citation_alerts, citation_checks = self._check_citations(corpus, next_id)
        alerts.extend(citation_alerts)
        alerts.extend(self._check_sampl_reporting(corpus, sentence_framings, next_id))

        prisma_alerts, prisma_summary = self._check_prisma_flow(corpus, next_id)
        alerts.extend(prisma_alerts)

        rob2_alerts, rob2_summary = self._check_rob2_floor(corpus, next_id)
        alerts.extend(rob2_alerts)

        grade_alerts, grade_summary = self._check_grade_logic(corpus, next_id)
        alerts.extend(grade_alerts)

        consistent_pairs = self._discover_consistent_pairs(corpus, tokens, sentence_framings, alerts)

        return AlignmentReport(
            framing_counts=framing_counts,
            quant_token_count=len(tokens),
            author_claim_count=framing_counts["author_claim"],
            alerts=alerts,
            false_positive_exclusions=fp_exclusions[:16],
            citation_checks=citation_checks[:20],
            consistent_pairs=consistent_pairs[:10],
            numeric_snapshots=numeric_snapshots,
            prisma_summary=prisma_summary,
            rob2_summary=rob2_summary,
            grade_summary=grade_summary,
            section_snapshots=section_snapshots,
        )

    def write_work_artifacts(self, corpus: IndexedCorpus, report: AlignmentReport, work_dir: Path) -> dict[str, str]:
        work_dir.mkdir(parents=True, exist_ok=True)
        alerts_path = work_dir / "alignment_alerts.json"
        brief_path = work_dir / "audit_brief.md"
        alerts_path.write_text(
            json.dumps(report.to_dict(), ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        brief_path.write_text(self.render_audit_brief(corpus, report), encoding="utf-8")
        return {
            "alignment_alerts_json": str(alerts_path),
            "audit_brief_md": str(brief_path),
        }

    @staticmethod
    def classify_framing(text: str, section_key: str = "") -> str:
        if ATTRIBUTED_CITATION_RE.search(text):
            return "attributed_citation"
        if HYPOTHETICAL_RE.search(text):
            return "explicit_hypothesis"
        if CONTROL_SENSITIVITY_RE.search(text):
            return "control_or_sensitivity"
        if section_key == "limitations" or EXPLICIT_LIMITATION_RE.search(text):
            return "explicit_limitation"
        return "author_claim"

    @staticmethod
    def _exclusion_rationale(voice: str) -> str:
        mapping = {
            "attributed_citation": "Attributed third-party literature statement; not an internal contradiction by the authors.",
            "explicit_hypothesis": "Explicitly framed hypothetical or counterfactual scenario; must not be conflated with observed results.",
            "control_or_sensitivity": "Intentional negative/baseline control or sensitivity comparator; expected contrast rather than inconsistency.",
            "explicit_limitation": "Author-acknowledged study limitation or disclosed missing measurement; evaluate conclusion alignment rather than accusing concealment.",
        }
        return mapping.get(voice, "Contextual non-claim framing excluded from internal contradiction alerts.")

    @staticmethod
    def _content_terms(text: str) -> set[str]:
        en = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9_]{3,}", text) if w.lower() not in STOPWORDS}
        zh = set(re.findall(r"[\u4e00-\u9fff]{2,4}", text))
        return en | zh

    @staticmethod
    def _extract_context_cues(text: str, start: int, end: int) -> list[str]:
        win = text[max(0, start - 65) : min(len(text), end + 65)].lower()
        words = re.findall(r"[a-z][a-z0-9_]{2,}|[\u4e00-\u9fff]{2,4}", win)
        cues = [w for w in words if w in METRIC_CUE_WORDS]
        if not cues:
            cues = [w for w in words if w not in STOPWORDS and len(w) >= 4][:4]
        return list(dict.fromkeys(cues))[:5]

    def extract_quant_tokens(self, sp: SentenceSpan, framing: str) -> list[QuantToken]:
        out: list[QuantToken] = []
        txt = sp.text

        for m in re.finditer(r"(?:\b[nN]\s*=\s*(\d{1,6})\b|样本量\s*[为=:：]?\s*(\d{1,6}))", txt):
            raw_num = m.group(1) or m.group(2)
            out.append(
                QuantToken(
                    kind="sample_n",
                    raw=m.group(0),
                    value=float(raw_num),
                    secondary_value=None,
                    unit="count",
                    operator="=",
                    context_cues=self._extract_context_cues(txt, m.start(), m.end()),
                    anchor_id=sp.anchor_id,
                    section_key=sp.section_key,
                    source_file=sp.source_file,
                    framing=framing,
                    quote=txt[:260],
                )
            )

        for m in re.finditer(r"([-+]?\d+(?:\.\d+)?)\s*%(?!\s*(?:CI\b|confidence|credible))", txt, re.IGNORECASE):
            val = float(m.group(1))
            if abs(val) in {90.0, 95.0, 99.0} and re.search(r"CI\b|confidence", txt[m.end() : m.end() + 16], re.IGNORECASE):
                continue
            out.append(
                QuantToken(
                    kind="percentage",
                    raw=m.group(0),
                    value=abs(val),
                    secondary_value=val,
                    unit="%",
                    operator="",
                    context_cues=self._extract_context_cues(txt, m.start(), m.end()),
                    anchor_id=sp.anchor_id,
                    section_key=sp.section_key,
                    source_file=sp.source_file,
                    framing=framing,
                    quote=txt[:260],
                )
            )

        for m in re.finditer(r"\b[pP]\s*([<>=≤≥])\s*(0?\.\d+(?:e[-+]?\d+)?|\d+(?:\.\d+)?e[-+]?\d+)", txt):
            try:
                val = float(m.group(2))
            except ValueError:
                val = None
            out.append(
                QuantToken(
                    kind="p_value",
                    raw=m.group(0),
                    value=val,
                    secondary_value=None,
                    unit="p",
                    operator=m.group(1),
                    context_cues=[m.group(1)] + self._extract_context_cues(txt, m.start(), m.end()),
                    anchor_id=sp.anchor_id,
                    section_key=sp.section_key,
                    source_file=sp.source_file,
                    framing=framing,
                    quote=txt[:260],
                )
            )

        # Also extract CSV p_value: 0.084 / exact_p_value: 0.003 style tokens
        if sp.section_key == "tables_figures":
            for m in re.finditer(r"(?:exact_)?p_value\s*[:=]\s*(0?\.\d+(?:e[-+]?\d+)?|1\.0+)", txt, re.IGNORECASE):
                try:
                    val = float(m.group(1))
                except ValueError:
                    continue
                out.append(
                    QuantToken(
                        kind="p_value",
                        raw=m.group(0),
                        value=val,
                        secondary_value=None,
                        unit="p",
                        operator="=",
                        context_cues=self._extract_context_cues(txt, m.start(), m.end()),
                        anchor_id=sp.anchor_id,
                        section_key=sp.section_key,
                        source_file=sp.source_file,
                        framing=framing,
                        quote=txt[:260],
                    )
                )

        for m in re.finditer(
            r"\b(OR|HR|RR|SMD|MD|AUC|RMSE|MAE|R\^?2|r|beta|β|d|g|I\^?2)\s*=\s*([-+]?\d+(?:\.\d+)?)",
            txt,
        ):
            out.append(
                QuantToken(
                    kind=f"effect:{m.group(1).lower().replace('^', '')}",
                    raw=m.group(0),
                    value=float(m.group(2)),
                    secondary_value=None,
                    unit=m.group(1),
                    operator="=",
                    context_cues=self._extract_context_cues(txt, m.start(), m.end()),
                    anchor_id=sp.anchor_id,
                    section_key=sp.section_key,
                    source_file=sp.source_file,
                    framing=framing,
                    quote=txt[:260],
                )
            )

        for m in re.finditer(
            r"(?:(OR|HR|RR)\s*=\s*)?(?:([-+]?\d+(?:\.\d+)?)\s*(?:\(|,)?\s*)?(?:95%|90%|99%)\s*CI[:\s\[\(]+([-+]?\d+(?:\.\d+)?)\s*(?:to|–|-|,|—)\s*([-+]?\d+(?:\.\d+)?)",
            txt,
            re.IGNORECASE,
        ):
            ratio_kind = (m.group(1) or "").upper()
            point_est = float(m.group(2)) if m.group(2) else None
            lo = float(m.group(3))
            hi = float(m.group(4))
            cues = [f"pt={point_est}"] if point_est is not None else []
            if ratio_kind:
                cues.append(f"ratio={ratio_kind}")
            out.append(
                QuantToken(
                    kind="ci_bound",
                    raw=m.group(0),
                    value=lo,
                    secondary_value=hi,
                    unit=f"[{lo},{hi}]",
                    operator="CI",
                    context_cues=cues,
                    anchor_id=sp.anchor_id,
                    section_key=sp.section_key,
                    source_file=sp.source_file,
                    framing=framing,
                    quote=txt[:260],
                )
            )

        for m in UNIT_MEASURE_RE.finditer(txt):
            out.append(
                QuantToken(
                    kind="unit_measure",
                    raw=m.group(0),
                    value=float(m.group(1)),
                    secondary_value=None,
                    unit=re.sub(r"\s+", " ", m.group(2)).strip(),
                    operator="",
                    context_cues=self._extract_context_cues(txt, m.start(), m.end()),
                    anchor_id=sp.anchor_id,
                    section_key=sp.section_key,
                    source_file=sp.source_file,
                    framing=framing,
                    quote=txt[:260],
                )
            )

        return out

    def _check_sample_size_reconciliation(
        self, corpus: IndexedCorpus, tokens: list[QuantToken], next_id: Any
    ) -> list[AlignmentAlert]:
        alerts: list[AlignmentAlert] = []
        author_ns = [t for t in tokens if t.kind == "sample_n" and t.framing == "author_claim" and t.value is not None]
        if len(author_ns) < 2:
            return alerts

        by_sec: dict[str, list[QuantToken]] = {}
        for t in author_ns:
            by_sec.setdefault(t.section_key, []).append(t)

        abs_ns = by_sec.get("abstract", [])
        # Prefer explicit analytic sample size in Results or Methods over subgroup counts
        res_ns = by_sec.get("results", [])
        mth_ns = by_sec.get("methods", [])
        body_candidates = res_ns if res_ns else mth_ns
        if not abs_ns or not body_candidates:
            return alerts

        abs_main = max(abs_ns, key=lambda x: x.value or 0.0)
        # Look for analytic total in Results first, else primary total in Methods
        tgt_main = max(body_candidates, key=lambda x: x.value or 0.0)
        if abs_main.value and tgt_main.value and abs(abs_main.value - tgt_main.value) >= 1.0:
            if abs_main.anchor_id != tgt_main.anchor_id:
                ratio = max(abs_main.value, tgt_main.value) / max(min(abs_main.value, tgt_main.value), 1.0)
                if ratio <= 2.5:
                    methods_txt = " ".join(s.text for s in corpus.sections.get("methods", []))
                    attrition_explained = bool(ATTRITION_EXPLAIN_RE.search(methods_txt))
                    sev = "medium" if attrition_explained else "high"
                    alerts.append(
                        AlignmentAlert(
                            alert_id=next_id("NUM-N"),
                            alert_type="sample_size_mismatch",
                            severity_hint=sev,
                            category_hint="cross_section_inconsistency",
                            verdict_class="verified_inconsistency",
                            summary=(
                                f"Sample size differs between {abs_main.section_key} ({abs_main.raw}) "
                                f"and {tgt_main.section_key} ({tgt_main.raw}); "
                                + ("verify screened/control pooling vs analytic cohort." if attrition_explained else "unexplained cohort discrepancy.")
                            ),
                            anchor_a=abs_main.anchor_id,
                            quote_a=abs_main.quote,
                            anchor_b=tgt_main.anchor_id,
                            quote_b=tgt_main.quote,
                            facet_hint="cohort_sample_consistency",
                            impacts_core_conclusion=not attrition_explained,
                            remediable_by_text_edit=True,
                            impacts_reproducibility=True,
                            evidence_detail={"abstract_n": abs_main.value, "body_n": tgt_main.value, "attrition_explained": attrition_explained},
                        )
                    )
        return alerts

    def _check_percentage_and_metric_alignment(
        self, tokens: list[QuantToken], next_id: Any
    ) -> list[AlignmentAlert]:
        alerts: list[AlignmentAlert] = []
        author_tokens = [
            t
            for t in tokens
            if t.framing == "author_claim"
            and t.value is not None
            and (t.kind in {"percentage", "unit_measure"} or t.kind.startswith("effect:"))
        ]
        summary_secs = {"abstract", "conclusion", "discussion"}
        body_secs = {"results", "tables_figures", "methods"}

        summary_toks = [t for t in author_tokens if t.section_key in summary_secs]
        body_toks = [t for t in author_tokens if t.section_key in body_secs]
        seen_pairs: set[tuple[str, str]] = set()

        for st in summary_toks:
            if st.value is None:
                continue
            st_tol = 0.5 if st.kind == "percentage" else 0.05
            # Skip if exact summary figure already matches a Results/Tables/Methods value
            if any(
                bt.kind == st.kind
                and bt.unit.lower() == st.unit.lower()
                and bt.value is not None
                and abs(st.value - bt.value) <= st_tol
                for bt in body_toks
            ):
                continue

            st_terms = self._content_terms(st.quote)
            best_match: tuple[int, QuantToken, str] | None = None
            for bt in body_toks:
                if st.kind != bt.kind or st.unit.lower() != bt.unit.lower():
                    continue
                if st.anchor_id == bt.anchor_id or bt.value is None:
                    continue
                diff = abs(st.value - bt.value)
                if diff <= st_tol or diff >= max(abs(st.value), abs(bt.value), 1.0) * 0.92:
                    continue
                shared_cues = [c for c in st.context_cues if c in bt.context_cues and c in METRIC_CUE_WORDS]
                bt_terms = self._content_terms(bt.quote)
                shared_terms = sorted(st_terms & bt_terms)
                score = len(shared_cues) * 2 + len(shared_terms)
                if shared_cues or len(shared_terms) >= 2:
                    cue_lbl = shared_cues[0] if shared_cues else shared_terms[0]
                    if best_match is None or score > best_match[0] or (score == best_match[0] and bt.section_key == "results"):
                        best_match = (score, bt, cue_lbl)

            if best_match is not None:
                _, bt, cue_lbl = best_match
                pair_key = (st.anchor_id, bt.anchor_id)
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)
                diff = abs(st.value - (bt.value or 0.0))
                alerts.append(
                    AlignmentAlert(
                        alert_id=next_id("NUM-XSEC"),
                        alert_type="cross_section_numeric_mismatch",
                        severity_hint="high",
                        category_hint="cross_section_inconsistency",
                        verdict_class="verified_inconsistency",
                        summary=(
                            f"Primary metric ('{cue_lbl}') reports {st.raw} in {st.section_key} "
                            f"versus {bt.raw} in {bt.section_key}."
                        ),
                        anchor_a=st.anchor_id,
                        quote_a=st.quote,
                        anchor_b=bt.anchor_id,
                        quote_b=bt.quote,
                        facet_hint="table_to_text_accuracy",
                        impacts_core_conclusion=True,
                        remediable_by_text_edit=True,
                        impacts_reproducibility=True,
                        evidence_detail={
                            "cue": cue_lbl,
                            "summary_val": st.value,
                            "body_val": bt.value,
                            "delta": round(diff, 4),
                        },
                    )
                )
        return alerts[:10]

    def _check_significance_spin(
        self,
        corpus: IndexedCorpus,
        tokens: list[QuantToken],
        framings: dict[str, str],
        next_id: Any,
    ) -> list[AlignmentAlert]:
        alerts: list[AlignmentAlert] = []
        span_by_id = {sp.anchor_id: sp for sp in corpus.all_sentences}
        nonsig_anchors: list[tuple[SentenceSpan, str]] = []
        seen_nonsig: set[str] = set()

        for t in tokens:
            if t.section_key not in {"results", "tables_figures"} or t.framing != "author_claim":
                continue
            sp = span_by_id.get(t.anchor_id)
            if sp is None or sp.anchor_id in seen_nonsig:
                continue
            if t.kind == "p_value" and t.value is not None and t.value >= 0.05 and "<" not in t.operator:
                seen_nonsig.add(sp.anchor_id)
                nonsig_anchors.append((sp, t.raw))
            elif t.kind == "ci_bound" and t.value is not None and t.secondary_value is not None:
                is_ratio = any(c.startswith("ratio=") for c in t.context_cues)
                crosses = (t.value < 1.0 < t.secondary_value) if is_ratio else (t.value < 0.0 < t.secondary_value)
                if crosses and NONSIG_PHRASE_RE.search(sp.text):
                    seen_nonsig.add(sp.anchor_id)
                    nonsig_anchors.append((sp, t.raw))

        if not nonsig_anchors:
            return alerts

        summary_spans = [
            sp
            for sp in corpus.all_sentences
            if sp.section_key in {"abstract", "discussion", "conclusion"}
            and framings.get(sp.anchor_id) == "author_claim"
            and not NONSIG_PHRASE_RE.search(sp.text)
        ]

        seen_pairs: set[tuple[str, str]] = set()
        for res_sp, evidence_tok in nonsig_anchors:
            res_terms = self._content_terms(res_sp.text)
            for sum_sp in summary_spans:
                if res_sp.anchor_id == sum_sp.anchor_id:
                    continue
                claims_sig = bool(SIGNIFICANT_CLAIM_RE.search(sum_sp.text))
                contradicts_p = bool(re.search(r"\b[pP]\s*<\s*0\.0[15]\b", sum_sp.text))
                if not (claims_sig or contradicts_p):
                    continue
                sum_terms = self._content_terms(sum_sp.text)
                if len(res_terms & sum_terms) < 2:
                    continue
                pk = (sum_sp.anchor_id, res_sp.anchor_id)
                if pk in seen_pairs:
                    continue
                seen_pairs.add(pk)
                alerts.append(
                    AlignmentAlert(
                        alert_id=next_id("SIG-SPIN"),
                        alert_type="significance_spin_contradiction",
                        severity_hint="high",
                        category_hint="factual_error",
                        verdict_class="verified_inconsistency",
                        summary=(
                            f"{sum_sp.section_key.title()} asserts statistical significance while "
                            f"{res_sp.section_key.title()} reports non-significant evidence ({evidence_tok})."
                        ),
                        anchor_a=sum_sp.anchor_id,
                        quote_a=sum_sp.text[:260],
                        anchor_b=res_sp.anchor_id,
                        quote_b=res_sp.text[:260],
                        facet_hint="statistical_reporting",
                        impacts_core_conclusion=True,
                        remediable_by_text_edit=True,
                        impacts_reproducibility=True,
                        evidence_detail={"non_significant_token": evidence_tok},
                    )
                )
        return alerts[:6]

    def _check_ci_arithmetic(self, tokens: list[QuantToken], next_id: Any) -> list[AlignmentAlert]:
        alerts: list[AlignmentAlert] = []
        for t in tokens:
            if t.kind != "ci_bound" or t.value is None or t.secondary_value is None:
                continue
            lo, hi = t.value, t.secondary_value
            if lo > hi:
                alerts.append(
                    AlignmentAlert(
                        alert_id=next_id("CI-ORD"),
                        alert_type="ci_bound_inverted",
                        severity_hint="high",
                        category_hint="factual_error",
                        verdict_class="verified_inconsistency",
                        summary=f"Confidence interval lower bound ({lo}) exceeds upper bound ({hi}).",
                        anchor_a=t.anchor_id,
                        quote_a=t.quote,
                        facet_hint="statistical_reporting",
                        impacts_core_conclusion=True,
                        remediable_by_text_edit=True,
                        impacts_reproducibility=True,
                        evidence_detail={"lower": lo, "upper": hi},
                    )
                )
            elif t.context_cues and t.context_cues[0].startswith("pt="):
                pt = float(t.context_cues[0].split("=", 1)[1])
                if pt < lo - 1e-6 or pt > hi + 1e-6:
                    alerts.append(
                        AlignmentAlert(
                            alert_id=next_id("CI-PT"),
                            alert_type="point_estimate_outside_ci",
                            severity_hint="high",
                            category_hint="factual_error",
                            verdict_class="verified_inconsistency",
                            summary=f"Point estimate ({pt}) falls outside its reported CI [{lo}, {hi}].",
                            anchor_a=t.anchor_id,
                            quote_a=t.quote,
                            facet_hint="statistical_reporting",
                            impacts_core_conclusion=True,
                            remediable_by_text_edit=True,
                            impacts_reproducibility=True,
                            evidence_detail={"point": pt, "lower": lo, "upper": hi},
                        )
                    )
        return alerts

    def _check_causal_overclaim(
        self, corpus: IndexedCorpus, framings: dict[str, str], next_id: Any
    ) -> list[AlignmentAlert]:
        alerts: list[AlignmentAlert] = []
        # Prefer Methods observational declaration over Abstract/Intro so dual anchors are always distinct
        sec_priority = {"methods": 0, "introduction": 1, "abstract": 2, "body": 3}
        design_spans = sorted(
            [
                sp
                for sp in corpus.all_sentences
                if sp.section_key in sec_priority and framings.get(sp.anchor_id) == "author_claim"
            ],
            key=lambda s: sec_priority.get(s.section_key, 9),
        )
        obs_span = next((sp for sp in design_spans if OBSERVATIONAL_DESIGN_RE.search(sp.text)), None)
        exp_span = next((sp for sp in design_spans if EXPERIMENTAL_DESIGN_RE.search(sp.text)), None)
        if obs_span is None or exp_span is not None:
            return alerts

        for sp in corpus.all_sentences:
            if sp.section_key not in {"abstract", "discussion", "conclusion", "results", "body"}:
                continue
            if sp.anchor_id == obs_span.anchor_id:
                continue
            if framings.get(sp.anchor_id) != "author_claim":
                continue
            if CAUSAL_NEGATION_RE.search(sp.text):
                continue
            if STRONG_CAUSAL_RE.search(sp.text):
                alerts.append(
                    AlignmentAlert(
                        alert_id=next_id("CAUSAL"),
                        alert_type="causal_overclaim_on_observational_design",
                        severity_hint="high",
                        category_hint="methodology_evidence_mismatch",
                        verdict_class="verified_inconsistency",
                        summary=(
                            f"Causal language in {sp.section_key} exceeds observational/non-randomized study design "
                            f"declared at {obs_span.anchor_id}."
                        ),
                        anchor_a=obs_span.anchor_id,
                        quote_a=obs_span.text[:260],
                        anchor_b=sp.anchor_id,
                        quote_b=sp.text[:260],
                        facet_hint="causal_strength_alignment",
                        impacts_core_conclusion=True,
                        remediable_by_text_edit=True,
                        impacts_reproducibility=False,
                    )
                )
        return alerts[:6]

    def _check_intro_promise_delivery(
        self, corpus: IndexedCorpus, framings: dict[str, str], next_id: Any
    ) -> list[AlignmentAlert]:
        alerts: list[AlignmentAlert] = []
        intro_spans = corpus.sections.get("introduction", [])
        if not intro_spans:
            return alerts
        results_text = " ".join(
            sp.text.lower()
            for sec in ("results", "tables_figures")
            for sp in corpus.sections.get(sec, [])
        )
        if len(results_text) < 40:
            return alerts

        admission_spans = [
            sp
            for sec in ("discussion", "limitations", "results")
            for sp in corpus.sections.get(sec, [])
            if OMISSION_ADMISSION_RE.search(sp.text)
        ]

        for sp in intro_spans:
            if framings.get(sp.anchor_id) != "author_claim":
                continue
            m = INTRO_PROMISE_RE.search(sp.text)
            if not m:
                continue
            tail = sp.text[m.end() :]
            en_terms = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z\-]{5,}", tail) if w.lower() not in STOPWORDS]
            zh_terms = [w for w in re.findall(r"[\u4e00-\u9fff]{3,6}", tail)]
            candidate_terms = list(dict.fromkeys(en_terms + zh_terms))
            if len(candidate_terms) < 2:
                continue
            matched = [t for t in candidate_terms if t[:5] in results_text]
            if len(matched) == 0:
                admitted_sp = next(
                    (
                        asp
                        for asp in admission_spans
                        if asp.anchor_id != sp.anchor_id
                        and any(t[:5] in asp.text.lower() for t in candidate_terms)
                    ),
                    None,
                )
                verdict_cls = "verified_inconsistency" if admitted_sp else "reporting_omission_unverifiable"
                alerts.append(
                    AlignmentAlert(
                        alert_id=next_id("PROMISE"),
                        alert_type="unfulfilled_intro_promise",
                        severity_hint="medium",
                        category_hint="cross_section_inconsistency",
                        verdict_class=verdict_cls,
                        summary=(
                            f"Promised analysis in Introduction ({', '.join(candidate_terms[:3])}) "
                            + (
                                f"is absent in Results and explicitly admitted omitted at {admitted_sp.anchor_id}."
                                if admitted_sp
                                else "shows no delivery in Results/Tables."
                            )
                        ),
                        anchor_a=sp.anchor_id,
                        quote_a=sp.text[:260],
                        anchor_b=admitted_sp.anchor_id if admitted_sp else "",
                        quote_b=admitted_sp.text[:260] if admitted_sp else "",
                        facet_hint="intro_promise_delivery",
                        impacts_core_conclusion=False,
                        remediable_by_text_edit=True,
                        impacts_reproducibility=True,
                        evidence_detail={"unmatched_terms": candidate_terms[:5], "admitted_in_discussion": bool(admitted_sp)},
                    )
                )
        return alerts[:4]

    def _check_citations(
        self, corpus: IndexedCorpus, next_id: Any
    ) -> tuple[list[AlignmentAlert], list[CitationCheckRecord]]:
        alerts: list[AlignmentAlert] = []
        checks: list[CitationCheckRecord] = []
        defined_refs = set(corpus.reference_entries.keys())
        seen_markers: set[tuple[str, str]] = set()

        for sp in corpus.all_sentences:
            if sp.section_key in {"references", "tables_figures"}:
                continue
            for m in IN_TEXT_BRACKET_CITE_RE.finditer(sp.text):
                raw_grp = m.group(1)
                nums: list[str] = []
                for part in re.split(r"[,;]", raw_grp):
                    part = part.strip()
                    rm = re.match(r"^(\d{1,3})\s*[-–]\s*(\d{1,3})$", part)
                    if rm:
                        lo, hi = int(rm.group(1)), int(rm.group(2))
                        if lo <= hi and (hi - lo) <= 15:
                            nums.extend(str(k) for k in range(lo, hi + 1))
                    elif part.isdigit():
                        nums.append(part)

                for num in nums:
                    key = (num, sp.anchor_id)
                    if key in seen_markers:
                        continue
                    seen_markers.add(key)
                    if defined_refs and num not in defined_refs:
                        checks.append(
                            CitationCheckRecord(
                                citation_marker=f"[{num}]",
                                anchor_id=sp.anchor_id,
                                section_key=sp.section_key,
                                availability="dangling_citation",
                                verdict="verified_inconsistency",
                                quote=sp.text[:220],
                                note=f"In-text citation [{num}] has no matching entry in References (defined: {sorted(defined_refs, key=int)}).",
                            )
                        )
                        alerts.append(
                            AlignmentAlert(
                                alert_id=next_id("CITE-DNG"),
                                alert_type="dangling_citation",
                                severity_hint="low",
                                category_hint="factual_error",
                                verdict_class="verified_inconsistency",
                                summary=f"Dangling citation [{num}] at {sp.anchor_id} is absent from the References list.",
                                anchor_a=sp.anchor_id,
                                quote_a=sp.text[:260],
                                facet_hint="citation_support",
                                impacts_core_conclusion=False,
                                remediable_by_text_edit=True,
                                impacts_reproducibility=True,
                                evidence_detail={"missing_ref": num, "defined_refs": sorted(defined_refs, key=int)},
                            )
                        )
                    elif defined_refs and num in defined_refs:
                        checks.append(
                            CitationCheckRecord(
                                citation_marker=f"[{num}]",
                                anchor_id=sp.anchor_id,
                                section_key=sp.section_key,
                                availability="reference_entry_only_no_fulltext",
                                verdict="reporting_omission_unverifiable",
                                quote=sp.text[:220],
                                note="Reference entry exists in manuscript, but external full text is not bundled in /input; do not assert non-support.",
                            )
                        )
        return alerts[:6], checks

    def _discover_consistent_pairs(
        self,
        corpus: IndexedCorpus,
        tokens: list[QuantToken],
        framings: dict[str, str],
        alerts: list[AlignmentAlert],
    ) -> list[ConsistentPairRecord]:
        pairs: list[ConsistentPairRecord] = []
        seen: set[tuple[str, str]] = set()
        seq = 0

        # 1. Negative control / comparator agreement between Methods/Results and Tables
        ctrl_body = [t for t in tokens if t.framing == "control_or_sensitivity" and t.section_key in {"methods", "results"} and t.value is not None]
        tbl_spans = corpus.sections.get("tables_figures", [])
        for cb in ctrl_body:
            if cb.value is None or cb.kind not in {"unit_measure", "percentage", "sample_n", "p_value"}:
                continue
            for tsp in tbl_spans:
                if cb.anchor_id == tsp.anchor_id:
                    continue
                if not re.search(r"control|inactive|quartz|baseline|placebo|sham", tsp.text, re.IGNORECASE):
                    continue
                row_nums = [float(x) for x in re.findall(r"(?<![A-Za-z0-9_])(\d+(?:\.\d+)?)(?![A-Za-z0-9_])", tsp.text)]
                if any(abs(cb.value - rn) < 0.05 for rn in row_nums):
                    pk = (cb.anchor_id, tsp.anchor_id)
                    if pk in seen:
                        continue
                    seen.add(pk)
                    seq += 1
                    pairs.append(
                        ConsistentPairRecord(
                            pair_id=f"CONS-{seq:02d}",
                            facet="table_to_text_accuracy",
                            anchor_a=cb.anchor_id,
                            anchor_b=tsp.anchor_id,
                            quote_a=cb.quote[:175],
                            quote_b=tsp.text[:175],
                            summary=f"Control comparator measurement ({cb.raw}) matches Table entry consistently across {cb.section_key} and tables_figures.",
                        )
                    )
                    break

        # 2. Consistent sample_n or percentage across Abstract/Methods/Results/Conclusion when no alert hits those anchors
        alert_anchors = {a.anchor_a for a in alerts} | {a.anchor_b for a in alerts if a.anchor_b}
        author_ns = [t for t in tokens if t.kind == "sample_n" and t.framing == "author_claim" and t.value is not None]
        for i, ta in enumerate(author_ns):
            if ta.section_key not in {"abstract", "methods"}:
                continue
            for tb in author_ns[i + 1 :]:
                if tb.section_key == ta.section_key or tb.anchor_id == ta.anchor_id:
                    continue
                if abs((ta.value or 0.0) - (tb.value or 0.0)) < 0.01:
                    pk = (ta.anchor_id, tb.anchor_id)
                    if pk not in seen:
                        seen.add(pk)
                        seq += 1
                        pairs.append(
                            ConsistentPairRecord(
                                pair_id=f"CONS-{seq:02d}",
                                facet="cohort_sample_consistency",
                                anchor_a=ta.anchor_id,
                                anchor_b=tb.anchor_id,
                                quote_a=ta.quote[:200],
                                quote_b=tb.quote[:200],
                                summary=f"Analytic sample size ({ta.raw}) is verified consistent between {ta.section_key} and {tb.section_key}.",
                            )
                        )
                        break

        author_pcts = [t for t in tokens if t.kind == "percentage" and t.framing == "author_claim" and t.value is not None]
        for ta in author_pcts:
            if ta.section_key not in {"abstract", "conclusion", "discussion"} or ta.anchor_id in alert_anchors:
                continue
            for tb in author_pcts:
                if tb.section_key not in {"results", "tables_figures"} or tb.anchor_id == ta.anchor_id:
                    continue
                if abs((ta.value or 0.0) - (tb.value or 0.0)) <= 0.05:
                    pk = (ta.anchor_id, tb.anchor_id)
                    if pk not in seen:
                        seen.add(pk)
                        seq += 1
                        pairs.append(
                            ConsistentPairRecord(
                                pair_id=f"CONS-{seq:02d}",
                                facet="table_to_text_accuracy",
                                anchor_a=ta.anchor_id,
                                anchor_b=tb.anchor_id,
                                quote_a=ta.quote[:200],
                                quote_b=tb.quote[:200],
                                summary=f"Reported magnitude ({ta.raw}) aligns cleanly between {ta.section_key} and {tb.section_key}.",
                            )
                        )
                        break
        return pairs

    def _check_sampl_reporting(
        self, corpus: IndexedCorpus, framings: dict[str, str], next_id: Any
    ) -> list[AlignmentAlert]:
        alerts: list[AlignmentAlert] = []
        for sp in corpus.all_sentences:
            if sp.section_key not in {"results", "abstract", "tables_figures"}:
                continue
            if framings.get(sp.anchor_id) != "author_claim":
                continue
            m_ns = re.search(r"\b(?:NS|n\.s\.|p\s*>\s*0\.05)\b", sp.text)
            if m_ns:
                local_win = sp.text[max(0, m_ns.start() - 20) : min(len(sp.text), m_ns.end() + 20)]
                if not re.search(r"\b[pP]\s*=\s*0?\.\d+", local_win):
                    alerts.append(
                        AlignmentAlert(
                            alert_id=next_id("SAMPL"),
                            alert_type="sampl_nonexact_pvalue",
                            severity_hint="low",
                            category_hint="advisory_suggestion",
                            verdict_class="verified_inconsistency",
                            summary="Non-exact p-value ('NS' or 'p > 0.05') reported without exact p-value per SAMPL guidelines.",
                            anchor_a=sp.anchor_id,
                            quote_a=sp.text[:260],
                            facet_hint="statistical_reporting",
                            impacts_core_conclusion=False,
                            remediable_by_text_edit=True,
                            impacts_reproducibility=False,
                        )
                    )
        return alerts[:4]

    def _check_prisma_flow(
        self, corpus: IndexedCorpus, next_id: Any
    ) -> tuple[list[AlignmentAlert], dict[str, Any]]:
        full = corpus.full_clean_text
        if not re.search(r"\bPRISMA\b|records?\s+identified|full-text\s+articles?\s+assessed|纳入.*篇|筛选.*文献", full, re.IGNORECASE):
            return [], {"triggered": False}

        counts: dict[str, tuple[int, SentenceSpan]] = {}
        patterns = {
            "identified": r"(?:records?\s+identified[^0-9\n]{0,65}(\d+)|(\d+)\s+records?\s+(?:were\s+)?identified|检索获得\D{0,15}(\d+))",
            "duplicates_removed": r"(?:(\d+)\s+duplicates?\s+(?:were\s+)?removed|duplicates?\s+removed[^0-9\n]{0,35}(\d+)|去除重复\D{0,12}(\d+))",
            "screened": r"(?:(\d+)\s+records?\s+(?:were\s+)?screened|records?\s+screened[^0-9\n]{0,35}(\d+)|初筛\D{0,12}(\d+))",
            "excluded_screening": r"(?:(\d+)\s+records?\s+(?:were\s+)?excluded(?:\s+(?:at|during)\s+(?:title|abstract|screening))?|excluded\s+(?:at|after)\s+screening[^0-9\n]{0,35}(\d+))",
            "assessed": r"(?:(\d+)\s+(?:full-text\s+)?(?:articles?|reports?)\s+(?:were\s+)?assessed(?:\s+for\s+eligibility)?|assessed\s+for\s+eligibility[^0-9\n]{0,35}(\d+)|全文评估\D{0,12}(\d+))",
            "excluded_fulltext": r"(?:(\d+)\s+(?:full-text\s+)?(?:articles?|reports?)\s+(?:were\s+)?excluded(?:\s+with\s+reasons|\s+after\s+full-text)?|full-text\s+excluded[^0-9\n]{0,35}(\d+)|全文排除\D{0,12}(\d+))",
            "included": r"(?:(\d+)\s+studies?\s+(?:were\s+)?included|studies?\s+included\s+in\s+(?:qualitative|quantitative|review|meta-analysis)[^0-9\n]{0,35}(\d+)|最终纳入\D{0,12}(\d+))",
        }
        reason_items: list[tuple[int, str, SentenceSpan]] = []

        for sp in corpus.all_sentences:
            for field_name, pat in patterns.items():
                if field_name in counts:
                    continue
                m = re.search(pat, sp.text, re.IGNORECASE)
                if m:
                    num = next((int(g) for g in m.groups() if g and g.isdigit()), None)
                    if num is not None:
                        counts[field_name] = (num, sp)
            if re.search(r"exclud|reason|排除原因", sp.text, re.IGNORECASE):
                sub_ns = re.findall(r"(?:n\s*=\s*(\d+)|\(\s*(\d+)\s*\))", sp.text, re.IGNORECASE)
                vals = [int(a or b) for a, b in sub_ns if (a or b)]
                if len(vals) >= 2:
                    for v in vals:
                        reason_items.append((v, sp.anchor_id, sp))

        alerts: list[AlignmentAlert] = []
        equations_checked: list[dict[str, Any]] = []

        def check_diff(lhs_a: str, lhs_b: str, rhs: str, label: str) -> None:
            if lhs_a in counts and lhs_b in counts and rhs in counts:
                va, spa = counts[lhs_a]
                vb, _ = counts[lhs_b]
                vr, spr = counts[rhs]
                expected = va - vb
                ok = expected == vr
                equations_checked.append({"equation": label, "expected": expected, "reported": vr, "ok": ok})
                if not ok:
                    alerts.append(
                        AlignmentAlert(
                            alert_id=next_id("PRISMA"),
                            alert_type="prisma_flow_arithmetic_error",
                            severity_hint="high",
                            category_hint="factual_error",
                            verdict_class="verified_inconsistency",
                            summary=f"PRISMA 2020 flow arithmetic mismatch: {lhs_a}({va}) - {lhs_b}({vb}) = {expected}, but {rhs} reports {vr}.",
                            anchor_a=spa.anchor_id,
                            quote_a=spa.text[:260],
                            anchor_b="" if spa.anchor_id == spr.anchor_id else spr.anchor_id,
                            quote_b="" if spa.anchor_id == spr.anchor_id else spr.text[:260],
                            facet_hint="factual_verification",
                            impacts_core_conclusion=True,
                            remediable_by_text_edit=True,
                            impacts_reproducibility=True,
                            evidence_detail={"equation": label, "expected": expected, "reported": vr},
                        )
                    )

        check_diff("identified", "duplicates_removed", "screened", "identified - duplicates_removed = screened")
        check_diff("screened", "excluded_screening", "assessed", "screened - excluded_screening = assessed")
        check_diff("assessed", "excluded_fulltext", "included", "assessed - excluded_fulltext = included")

        if "excluded_fulltext" in counts and reason_items:
            rep_ex, sp_ex = counts["excluded_fulltext"]
            reason_by_anchor: dict[str, list[int]] = {}
            for val, anc, _ in reason_items:
                reason_by_anchor.setdefault(anc, []).append(val)
            best_anc = sp_ex.anchor_id if sp_ex.anchor_id in reason_by_anchor else next(iter(reason_by_anchor))
            sum_reasons = sum(reason_by_anchor[best_anc])
            ok = sum_reasons == rep_ex
            equations_checked.append({"equation": "sum(exclusion_reasons) = excluded_fulltext", "expected": rep_ex, "reported": sum_reasons, "ok": ok})
            if not ok:
                sp_r = next(sp for _, anc, sp in reason_items if anc == best_anc)
                alerts.append(
                    AlignmentAlert(
                        alert_id=next_id("PRISMA-RSN"),
                        alert_type="prisma_exclusion_reason_sum_error",
                        severity_hint="high",
                        category_hint="factual_error",
                        verdict_class="verified_inconsistency",
                        summary=f"PRISMA 2020 itemized full-text exclusion reasons sum to {sum_reasons}, conflicting with excluded_fulltext={rep_ex}.",
                        anchor_a=sp_ex.anchor_id,
                        quote_a=sp_ex.text[:260],
                        anchor_b="" if sp_ex.anchor_id == sp_r.anchor_id else sp_r.anchor_id,
                        quote_b="" if sp_ex.anchor_id == sp_r.anchor_id else sp_r.text[:260],
                        facet_hint="factual_verification",
                        impacts_core_conclusion=True,
                        remediable_by_text_edit=True,
                        impacts_reproducibility=True,
                        evidence_detail={"reason_counts": reason_by_anchor[best_anc], "sum_reasons": sum_reasons, "excluded_fulltext": rep_ex},
                    )
                )

        summary = {
            "triggered": True,
            "extracted_counts": {k: v[0] for k, v in counts.items()},
            "equations_checked": equations_checked,
        }
        return alerts, summary

    def _check_rob2_floor(
        self, corpus: IndexedCorpus, next_id: Any
    ) -> tuple[list[AlignmentAlert], dict[str, Any]]:
        full = corpus.full_clean_text
        if not re.search(r"\bRoB\s*2\b|risk\s+of\s+bias\s+2|Cochrane\s+RoB|偏倚风险", full, re.IGNORECASE):
            return [], {"triggered": False}

        alerts: list[AlignmentAlert] = []
        rank = {"low": 0, "some concerns": 1, "some_concerns": 1, "high": 2}
        violations = 0

        for sp in corpus.all_sentences:
            low_txt = sp.text.lower()
            if re.search(r"(?:total\s+rob\s*2\s+score|rob\s*2\s+(?:sum|total)\s*(?:score)?\s*[=:]\s*\d+|偏倚风险总分)", low_txt):
                violations += 1
                alerts.append(
                    AlignmentAlert(
                        alert_id=next_id("ROB2-SUM"),
                        alert_type="rob2_forbidden_sum_scoring",
                        severity_hint="high",
                        category_hint="methodology_evidence_mismatch",
                        verdict_class="verified_inconsistency",
                        summary="Cochrane RoB 2 prohibits arithmetic sum scoring across bias domains; overall risk must follow worst-domain floor.",
                        anchor_a=sp.anchor_id,
                        quote_a=sp.text[:260],
                        facet_hint="methodological_design",
                        impacts_core_conclusion=True,
                        remediable_by_text_edit=True,
                        impacts_reproducibility=True,
                    )
                )

            dom_ratings = re.findall(
                r"\b(?:d[1-5]|domain\s*[1-5])\s*[=:\(\-]\s*(low|some\s+concerns|some_concerns|high)\b",
                low_txt,
                re.IGNORECASE,
            )
            ov_match = re.search(
                r"\boverall(?:\s+rob\s*2|\s+risk(?:\s+of\s+bias)?)?\s*[=:\(\-]\s*(low|some\s+concerns|some_concerns|high)\b",
                low_txt,
                re.IGNORECASE,
            )
            if dom_ratings and ov_match:
                worst = max(rank[d.replace("  ", " ")] for d in dom_ratings)
                stated = rank[ov_match.group(1).replace("  ", " ")]
                if stated < worst:
                    violations += 1
                    alerts.append(
                        AlignmentAlert(
                            alert_id=next_id("ROB2-FLR"),
                            alert_type="rob2_worst_domain_floor_violation",
                            severity_hint="high",
                            category_hint="factual_error",
                            verdict_class="verified_inconsistency",
                            summary=(
                                f"Cochrane RoB 2 worst-domain floor violated: domain ratings {dom_ratings} imply "
                                f"at least '{['low','some concerns','high'][worst]}', but overall is rated '{ov_match.group(1)}'."
                            ),
                            anchor_a=sp.anchor_id,
                            quote_a=sp.text[:260],
                            facet_hint="methodological_design",
                            impacts_core_conclusion=True,
                            remediable_by_text_edit=True,
                            impacts_reproducibility=True,
                            evidence_detail={"domains": dom_ratings, "stated_overall": ov_match.group(1), "required_floor": ["low", "some concerns", "high"][worst]},
                        )
                    )

        return alerts, {"triggered": True, "violations": violations}

    def _check_grade_logic(
        self, corpus: IndexedCorpus, next_id: Any
    ) -> tuple[list[AlignmentAlert], dict[str, Any]]:
        full = corpus.full_clean_text
        if not re.search(r"\bGRADE\b|certainty\s+of\s+evidence|证据质量等级", full, re.IGNORECASE):
            return [], {"triggered": False}

        alerts: list[AlignmentAlert] = []
        levels = {"very low": 0, "low": 1, "moderate": 2, "high": 3}
        checked = 0

        for sp in corpus.all_sentences:
            low_txt = sp.text.lower()
            if "grade" not in low_txt and "certainty" not in low_txt:
                continue
            is_obs = bool(re.search(r"\bobservational|cohort|case-control\b", low_txt))
            is_rct = bool(re.search(r"\brct|randomized\b", low_txt))
            if not (is_obs or is_rct):
                continue
            m_final = re.search(r"(?:rated|certainty|grade)[^.\n]{0,25}\b(very low|moderate|high|low)\b", low_txt)
            if not m_final:
                continue
            checked += 1
            start_lvl = 3 if is_rct else 1
            m_down = re.search(r"downgrad\w*\s+(?:by\s+)?(\d+)", low_txt)
            m_up = re.search(r"upgrad\w*\s+(?:by\s+)?(\d+)", low_txt)
            downs = int(m_down.group(1)) if m_down else 0
            ups = int(m_up.group(1)) if m_up else 0

            if is_rct and ups > 0:
                alerts.append(
                    AlignmentAlert(
                        alert_id=next_id("GRADE-UP"),
                        alert_type="grade_invalid_rct_upgrade",
                        severity_hint="medium",
                        category_hint="methodology_evidence_mismatch",
                        verdict_class="verified_inconsistency",
                        summary="GRADE upgrading domains (large effect, dose-response, confounding) apply only to observational studies, not RCTs.",
                        anchor_a=sp.anchor_id,
                        quote_a=sp.text[:260],
                        facet_hint="methodological_design",
                        impacts_core_conclusion=False,
                        remediable_by_text_edit=True,
                        impacts_reproducibility=True,
                    )
                )

            expected_lvl = max(0, min(3, start_lvl - downs + (ups if is_obs else 0)))
            stated_lvl = levels[m_final.group(1)]
            if (downs > 0 or ups > 0 or (is_obs and stated_lvl > 1 and ups == 0)) and stated_lvl != expected_lvl:
                alerts.append(
                    AlignmentAlert(
                        alert_id=next_id("GRADE-LVL"),
                        alert_type="grade_certainty_arithmetic_mismatch",
                        severity_hint="medium",
                        category_hint="logical_leap",
                        verdict_class="verified_inconsistency",
                        summary=(
                            f"GRADE certainty mismatch: baseline={'High' if is_rct else 'Low'} - {downs} down + {ups} up "
                            f"yields '{['Very low','Low','Moderate','High'][expected_lvl]}', but text states '{m_final.group(1)}'."
                        ),
                        anchor_a=sp.anchor_id,
                        quote_a=sp.text[:260],
                        facet_hint="methodological_design",
                        impacts_core_conclusion=False,
                        remediable_by_text_edit=True,
                        impacts_reproducibility=True,
                        evidence_detail={"baseline": start_lvl, "downgrades": downs, "upgrades": ups, "expected": expected_lvl, "stated": stated_lvl},
                    )
                )

        return alerts, {"triggered": True, "checked_statements": checked}

    def render_audit_brief(self, corpus: IndexedCorpus, report: AlignmentReport) -> str:
        lines: list[str] = [
            f"# Manuscript Audit Brief (`case_id`: `{corpus.case_id}`)",
            "",
            f"- `input_state`: `{corpus.input_state}` | docs=`{len(corpus.documents)}` | sentences=`{len(corpus.all_sentences)}` | tables=`{len(corpus.tables)}` | refs=`{len(corpus.reference_entries)}`",
            f"- `recommended_status`: `{corpus.contract_spec.recommended_complete_status}` | `read_targets`: `{json.dumps(corpus.read_targets or ['indexed_manuscript.md'], ensure_ascii=False)}`",
            f"- `framing_counts`: `{json.dumps(report.framing_counts, ensure_ascii=False)}`",
            f"- `alerts`: `{len(report.alerts)}` | `consistent_pairs`: `{len(report.consistent_pairs)}` | `citation_checks`: `{len(report.citation_checks)}` (PRISMA={report.prisma_summary.get('triggered', False)}, RoB2={report.rob2_summary.get('triggered', False)}, GRADE={report.grade_summary.get('triggered', False)})",
        ]
        if corpus.parse_warnings:
            lines.append("- `parse_warnings`: " + "; ".join(corpus.parse_warnings[:5]))

        lines.append("")
        lines.append("## 1. Dynamic `output_contract` & Review Facets")
        lines.append(f"- Required root keys ({len(corpus.contract_keys)}): `{json.dumps(corpus.contract_keys, ensure_ascii=False)}`")
        if corpus.review_facets:
            lines.append(f"- Declared `review_facets` ({len(corpus.review_facets)}): `{json.dumps(corpus.review_facets, ensure_ascii=False)}`")
        contract_preview = json.dumps(corpus.output_contract, ensure_ascii=False)
        if len(contract_preview) > 1300:
            contract_preview = contract_preview[:1297] + "..."
        lines.append(f"- Verbatim contract: `{contract_preview}`")

        lines.append("")
        lines.append("## 2. Deterministic Cross-Section & Citation Alerts (Verify Against Full Text)")
        if not report.alerts:
            lines.append("- No deterministic numeric/causal/citation clash detected; still verify all facets honestly and output `findings: []` if fully sound.")
        else:
            for al in report.alerts[:10]:
                pair = f"{al.anchor_a} <-> {al.anchor_b}" if al.anchor_b else al.anchor_a
                lines.append(f"- `[{al.alert_id}]` **{al.alert_type}** (`{al.severity_hint}`, `{al.category_hint}`, `{pair}`): {al.summary}")

        if report.consistent_pairs:
            lines.append("")
            lines.append("## 3. Positive Consistent Pairs & Anti-False-Positive Exclusions")
            for cp in report.consistent_pairs[:4]:
                lines.append(f"- `[{cp.pair_id}]` `{cp.anchor_a} <-> {cp.anchor_b}`: {cp.summary}")
        if report.false_positive_exclusions:
            for fp in report.false_positive_exclusions[:5]:
                lines.append(f"- FP-Exclude `[{fp.anchor_id}]` (`{fp.voice}`): \"{fp.quote[:110]}\"")

        lines.append("")
        lines.append("## 4. Round-Robin Copy-Ready Anchored Excerpts (ALL Sections)")
        base = "\n".join(lines) + "\n"
        cur_bytes = len(base.encode("utf-8"))
        max_bytes = 6450

        sec_order = ["abstract", "introduction", "methods", "results", "tables_figures", "discussion", "limitations", "conclusion", "references", "body"]
        chosen: list[SentenceSpan] = []
        seen_ids: set[str] = set()
        max_len = max((len(v) for v in corpus.sections.values()), default=0)
        for idx in range(max_len):
            for sec in sec_order:
                lst = corpus.sections.get(sec) or []
                if idx < len(lst) and lst[idx].anchor_id not in seen_ids:
                    seen_ids.add(lst[idx].anchor_id)
                    chosen.append(lst[idx])

        extra: list[str] = []
        for sp in chosen:
            entry = f"- `[{sp.anchor_id}]` ({sp.section_key}, `{sp.source_file}:L{sp.line_start}`): \"{sp.text[:125]}\"\n"
            eb = len(entry.encode("utf-8"))
            if cur_bytes + eb > max_bytes - 48:
                break
            extra.append(entry)
            cur_bytes += eb

        out = base + "".join(extra)
        if len(out.encode("utf-8")) > max_bytes:
            out = out.encode("utf-8")[: max_bytes - 32].decode("utf-8", errors="ignore").rstrip() + "\n*(brief capped)*\n"
        return out
