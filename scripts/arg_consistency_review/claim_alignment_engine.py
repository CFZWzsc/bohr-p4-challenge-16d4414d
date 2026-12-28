"""Framing-aware cross-section consistency, claim alignment, and PRISMA/RoB 2/GRADE invariant engine."""

from __future__ import annotations

import json
import math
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
    context_cues: list[str]
    anchor_id: str
    section_key: str
    framing: str
    quote: str


@dataclass
class AlignmentAlert:
    alert_id: str
    alert_type: str
    severity_hint: str
    category_hint: str
    summary: str
    anchor_a: str
    quote_a: str
    anchor_b: str = ""
    quote_b: str = ""
    evidence_detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class AlignmentReport:
    framing_counts: dict[str, int]
    quant_token_count: int
    author_claim_count: int
    alerts: list[AlignmentAlert] = field(default_factory=list)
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
            "prisma_summary": self.prisma_summary,
            "rob2_summary": self.rob2_summary,
            "grade_summary": self.grade_summary,
            "section_snapshots": self.section_snapshots,
        }


ATTRIBUTED_CITATION_RE = re.compile(
    r"(?:"
    r"\b[A-Z][a-z]+(?:\s+et\s+al\.?|\s+and\s+[A-Z][a-z]+)\s*\(\d{4}[a-z]?\)\s*(?:reported|found|showed|observed|suggested|estimated|demonstrated|argued)"
    r"|(?:previous|prior|earlier)\s+(?:studies|work|literature|reports)\s*(?:\[\d+(?:[,\-–]\d+)*\]|\([^)]*\d{4}[^)]*\))?\s*(?:reported|found|showed|suggested|observed)"
    r"|according\s+to\s+(?:[A-Z][a-z]+|\[\d+\])"
    r"|前人研究|已有研究|既往研究|据文献|文献\s*\[\d+\]\s*(?:报道|指出|表明|发现)"
    r")",
    re.IGNORECASE,
)

HYPOTHETICAL_RE = re.compile(
    r"(?:"
    r"\b(?:under\s+a\s+hypothetical|hypothetically|assuming\s+that|suppose\s+that|if\s+[^,.]{3,40}\s+were|counterfactual|thought\s+experiment|projection\s+scenario|simulated\s+scenario)\b"
    r"|假设情形|假定条件下|在假设|若假定|理论情景下|反事实情景|模拟情景下"
    r")",
    re.IGNORECASE,
)

CONTROL_SENSITIVITY_RE = re.compile(
    r"(?:"
    r"\b(?:control\s+group|negative\s+control|positive\s+control|sham\s+group|placebo\s+group|unexposed\s+control|baseline\s+control|sensitivity\s+analysis|ablation\s+(?:study|experiment)|subgroup\s+analysis|leave-one-out)\b"
    r"|对照组|阴性对照|阳性对照|安慰剂组|假手术组|未暴露对照|敏感性分析|消融实验|亚组分析"
    r")",
    re.IGNORECASE,
)

OBSERVATIONAL_DESIGN_RE = re.compile(
    r"(?:"
    r"\b(?:observational|cross-sectional|retrospective|case-control|ecological\s+study|correlational\s+(?:design|analysis|study)|survey-based)\b"
    r"|观察性研究|横断面|回顾性队列|回顾性研究|病例对照|相关性分析|生态学研究"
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
    r"\b(?:proves?\s+that|directly\s+causes?|causally\s+drives?|confirms?\s+(?:a\s+)?causal|establishes?\s+causality|directly\s+leads?\s+to|determines?\s+the\s+decline)\b"
    r"|证明了.*因果|直接导致了|证实了.*因果关系|直接驱动了|确立了因果"
    r")",
    re.IGNORECASE,
)

INTRO_PROMISE_RE = re.compile(
    r"(?:"
    r"\b(?:we\s+(?:aim|seek|propose|intend)\s+to|we\s+(?:additionally|also|specifically|further)\s+(?:evaluate|analyze|examine|investigate|quantify|assess|test|model)|this\s+study\s+(?:investigates|evaluates|examines|quantifies)|our\s+(?:second|third|final)\s+objective\s+is\s+to)\b"
    r"|本文旨在|本研究拟|我们进一步(?:分析|评估|考察|检验|量化)|本工作重点(?:考察|分析|验证)"
    r")",
    re.IGNORECASE,
)

METRIC_CUE_WORDS = {
    "reduction", "decline", "decrease", "increase", "growth", "runoff", "discharge", "flux",
    "accuracy", "precision", "recall", "auc", "rmse", "mae", "r2", "mortality", "survival",
    "incidence", "prevalence", "efficiency", "yield", "concentration", "temperature", "mass",
    "melt", "ablation", "retention", "sensitivity", "specificity", "error", "bias", "latency",
    "下降", "减少", "增加", "上升", "径流", "通量", "准确率", "精度", "死亡率", "效率", "浓度", "消融", "误差",
}

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "were", "was", "are", "into", "their",
    "have", "been", "also", "more", "than", "between", "across", "during", "using", "based",
    "study", "paper", "analysis", "results", "methods", "section", "table", "figure", "data",
    "model", "values", "showed", "found", "observed", "reported", "significant", "significantly",
}


class ClaimAlignmentEngine:
    """Runs framing-aware quantitative, logical, promise-delivery, and PRISMA/RoB 2/GRADE checks."""

    def analyze(self, corpus: IndexedCorpus) -> AlignmentReport:
        framing_counts = {
            "author_claim": 0,
            "attributed_citation": 0,
            "hypothetical_or_scenario": 0,
            "control_or_sensitivity": 0,
        }
        tokens: list[QuantToken] = []
        alerts: list[AlignmentAlert] = []
        section_snapshots: dict[str, list[dict[str, Any]]] = {}

        sentence_framings: dict[str, str] = {}
        for sp in corpus.all_sentences:
            framing = self.classify_framing(sp.text)
            sentence_framings[sp.anchor_id] = framing
            framing_counts[framing] = framing_counts.get(framing, 0) + 1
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

        alert_seq = 0

        def next_id(prefix: str) -> str:
            nonlocal alert_seq
            alert_seq += 1
            return f"{prefix}-{alert_seq:02d}"

        alerts.extend(self._check_sample_size_reconciliation(tokens, next_id))
        alerts.extend(self._check_percentage_and_metric_alignment(tokens, next_id))
        alerts.extend(self._check_ci_arithmetic(tokens, next_id))
        alerts.extend(self._check_causal_overclaim(corpus, sentence_framings, next_id))
        alerts.extend(self._check_intro_promise_delivery(corpus, sentence_framings, next_id))
        alerts.extend(self._check_sampl_reporting(corpus, sentence_framings, next_id))

        prisma_alerts, prisma_summary = self._check_prisma_flow(corpus, next_id)
        alerts.extend(prisma_alerts)

        rob2_alerts, rob2_summary = self._check_rob2_floor(corpus, next_id)
        alerts.extend(rob2_alerts)

        grade_alerts, grade_summary = self._check_grade_logic(corpus, next_id)
        alerts.extend(grade_alerts)

        return AlignmentReport(
            framing_counts=framing_counts,
            quant_token_count=len(tokens),
            author_claim_count=framing_counts["author_claim"],
            alerts=alerts,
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
    def classify_framing(text: str) -> str:
        if ATTRIBUTED_CITATION_RE.search(text):
            return "attributed_citation"
        if HYPOTHETICAL_RE.search(text):
            return "hypothetical_or_scenario"
        if CONTROL_SENSITIVITY_RE.search(text):
            return "control_or_sensitivity"
        return "author_claim"

    @staticmethod
    def _extract_context_cues(text: str, start: int, end: int) -> list[str]:
        win = text[max(0, start - 55) : min(len(text), end + 55)].lower()
        words = re.findall(r"[a-z][a-z0-9_]{2,}|[\u4e00-\u9fff]{2,4}", win)
        cues = [w for w in words if w in METRIC_CUE_WORDS]
        if not cues:
            cues = [w for w in words if w not in STOPWORDS and len(w) >= 4][:3]
        return list(dict.fromkeys(cues))[:4]

    def extract_quant_tokens(self, sp: SentenceSpan, framing: str) -> list[QuantToken]:
        out: list[QuantToken] = []
        txt = sp.text

        # Sample size n/N
        for m in re.finditer(r"(?:\b[nN]\s*=\s*(\d{1,6})\b|样本量\s*[为=:：]?\s*(\d{1,6}))", txt):
            raw_num = m.group(1) or m.group(2)
            out.append(
                QuantToken(
                    kind="sample_n",
                    raw=m.group(0),
                    value=float(raw_num),
                    secondary_value=None,
                    context_cues=self._extract_context_cues(txt, m.start(), m.end()),
                    anchor_id=sp.anchor_id,
                    section_key=sp.section_key,
                    framing=framing,
                    quote=txt[:260],
                )
            )

        # Percentages
        for m in re.finditer(r"([-+]?\d+(?:\.\d+)?)\s*%", txt):
            out.append(
                QuantToken(
                    kind="percentage",
                    raw=m.group(0),
                    value=float(m.group(1)),
                    secondary_value=None,
                    context_cues=self._extract_context_cues(txt, m.start(), m.end()),
                    anchor_id=sp.anchor_id,
                    section_key=sp.section_key,
                    framing=framing,
                    quote=txt[:260],
                )
            )

        # p-values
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
                    context_cues=[m.group(1)] + self._extract_context_cues(txt, m.start(), m.end()),
                    anchor_id=sp.anchor_id,
                    section_key=sp.section_key,
                    framing=framing,
                    quote=txt[:260],
                )
            )

        # Effect sizes & correlations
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
                    context_cues=self._extract_context_cues(txt, m.start(), m.end()),
                    anchor_id=sp.anchor_id,
                    section_key=sp.section_key,
                    framing=framing,
                    quote=txt[:260],
                )
            )

        # Confidence intervals (optionally preceded by point estimate)
        for m in re.finditer(
            r"(?:([-+]?\d+(?:\.\d+)?)\s*(?:\(|,)?\s*)?(?:95%|90%|99%)\s*CI[:\s\[\(]+([-+]?\d+(?:\.\d+)?)\s*(?:to|–|-|,|—)\s*([-+]?\d+(?:\.\d+)?)",
            txt,
            re.IGNORECASE,
        ):
            point_est = float(m.group(1)) if m.group(1) else None
            lo = float(m.group(2))
            hi = float(m.group(3))
            out.append(
                QuantToken(
                    kind="ci_bound",
                    raw=m.group(0),
                    value=lo,
                    secondary_value=hi,
                    context_cues=[f"pt={point_est}"] if point_est is not None else [],
                    anchor_id=sp.anchor_id,
                    section_key=sp.section_key,
                    framing=framing,
                    quote=txt[:260],
                )
            )

        return out

    def _check_sample_size_reconciliation(
        self, tokens: list[QuantToken], next_id: Any
    ) -> list[AlignmentAlert]:
        alerts: list[AlignmentAlert] = []
        author_ns = [t for t in tokens if t.kind == "sample_n" and t.framing == "author_claim" and t.value is not None]
        if len(author_ns) < 2:
            return alerts

        by_sec: dict[str, list[QuantToken]] = {}
        for t in author_ns:
            by_sec.setdefault(t.section_key, []).append(t)

        # Compare primary (largest non-subgroup) total cohort n in Abstract vs Methods/Results/Tables
        abs_ns = by_sec.get("abstract", [])
        target_ns = by_sec.get("methods", []) + by_sec.get("results", []) + by_sec.get("tables_figures", [])
        if abs_ns and target_ns:
            abs_max = max(abs_ns, key=lambda x: x.value or 0.0)
            tgt_max = max(target_ns, key=lambda x: x.value or 0.0)
            if abs_max.value and tgt_max.value and abs(abs_max.value - tgt_max.value) >= 1.0:
                if abs_max.anchor_id != tgt_max.anchor_id:
                    # Only alert if ratios suggest same cohort discrepancy rather than 100x different entity counts
                    ratio = max(abs_max.value, tgt_max.value) / max(min(abs_max.value, tgt_max.value), 1.0)
                    if ratio <= 2.5:
                        alerts.append(
                            AlignmentAlert(
                                alert_id=next_id("NUM-N"),
                                alert_type="sample_size_mismatch",
                                severity_hint="high",
                                category_hint="cross_section_inconsistency",
                                summary=(
                                    f"Primary sample size differs between {abs_max.section_key} ({abs_max.raw}) "
                                    f"and {tgt_max.section_key} ({tgt_max.raw})."
                                ),
                                anchor_a=abs_max.anchor_id,
                                quote_a=abs_max.quote,
                                anchor_b=tgt_max.anchor_id,
                                quote_b=tgt_max.quote,
                                evidence_detail={"abstract_n": abs_max.value, "body_n": tgt_max.value},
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
            and (t.kind == "percentage" or t.kind.startswith("effect:"))
        ]
        summary_secs = {"abstract", "conclusion", "discussion"}
        body_secs = {"results", "tables_figures", "methods"}

        summary_toks = [t for t in author_tokens if t.section_key in summary_secs]
        body_toks = [t for t in author_tokens if t.section_key in body_secs]
        seen_pairs: set[tuple[str, str]] = set()

        for st in summary_toks:
            if st.value is None:
                continue
            # If this summary value is ALREADY matched verbatim (within tolerance) in Results/Tables/Methods, skip subgroup mismatches!
            st_tol = 0.5 if st.kind == "percentage" else 0.02
            if any(
                bt.kind == st.kind and bt.value is not None and abs(st.value - bt.value) <= st_tol
                for bt in body_toks
            ):
                continue
            for bt in body_toks:
                if st.kind != bt.kind:
                    continue
                if st.anchor_id == bt.anchor_id:
                    continue
                if bt.value is None:
                    continue
                # Skip confidence level literal 95% / 90% / 99%
                if st.kind == "percentage" and st.value in {90.0, 95.0, 99.0} and "ci" in st.quote.lower():
                    continue
                if bt.kind == "percentage" and bt.value in {90.0, 95.0, 99.0} and "ci" in bt.quote.lower():
                    continue
                shared_cues = [c for c in st.context_cues if c in bt.context_cues and c in METRIC_CUE_WORDS]
                if not shared_cues:
                    continue
                diff = abs(st.value - bt.value)
                if diff > st_tol and diff < max(abs(st.value), abs(bt.value), 1.0) * 0.85:
                    pair_key = (st.anchor_id, bt.anchor_id)
                    if pair_key in seen_pairs:
                        continue
                    seen_pairs.add(pair_key)
                    alerts.append(
                        AlignmentAlert(
                            alert_id=next_id("NUM-XSEC"),
                            alert_type="cross_section_numeric_mismatch",
                            severity_hint="high",
                            category_hint="cross_section_inconsistency",
                            summary=(
                                f"Metric cue '{shared_cues[0]}' reports {st.raw} in {st.section_key} "
                                f"but {bt.raw} in {bt.section_key}."
                            ),
                            anchor_a=st.anchor_id,
                            quote_a=st.quote,
                            anchor_b=bt.anchor_id,
                            quote_b=bt.quote,
                            evidence_detail={
                                "cue": shared_cues[0],
                                "summary_val": st.value,
                                "body_val": bt.value,
                                "delta": round(diff, 4),
                            },
                        )
                    )
        return alerts[:12]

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
                        summary=f"Confidence interval lower bound ({lo}) exceeds upper bound ({hi}).",
                        anchor_a=t.anchor_id,
                        quote_a=t.quote,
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
                            summary=f"Point estimate ({pt}) falls outside its reported CI [{lo}, {hi}].",
                            anchor_a=t.anchor_id,
                            quote_a=t.quote,
                            evidence_detail={"point": pt, "lower": lo, "upper": hi},
                        )
                    )
        return alerts

    def _check_causal_overclaim(
        self, corpus: IndexedCorpus, framings: dict[str, str], next_id: Any
    ) -> list[AlignmentAlert]:
        alerts: list[AlignmentAlert] = []
        design_spans = [
            sp
            for sp in corpus.all_sentences
            if sp.section_key in {"abstract", "methods", "introduction", "body"}
            and framings.get(sp.anchor_id) == "author_claim"
        ]
        obs_span = next((sp for sp in design_spans if OBSERVATIONAL_DESIGN_RE.search(sp.text)), None)
        exp_span = next((sp for sp in design_spans if EXPERIMENTAL_DESIGN_RE.search(sp.text)), None)
        if obs_span is None or exp_span is not None:
            return alerts

        for sp in corpus.all_sentences:
            if sp.section_key not in {"abstract", "discussion", "conclusion", "results", "body"}:
                continue
            if framings.get(sp.anchor_id) != "author_claim":
                continue
            if STRONG_CAUSAL_RE.search(sp.text):
                alerts.append(
                    AlignmentAlert(
                        alert_id=next_id("CAUSAL"),
                        alert_type="causal_overclaim_on_observational_design",
                        severity_hint="high",
                        category_hint="methodology_evidence_mismatch",
                        summary=(
                            f"Causal language in {sp.section_key} exceeds observational/correlational study design "
                            f"declared at {obs_span.anchor_id}."
                        ),
                        anchor_a=obs_span.anchor_id,
                        quote_a=obs_span.text[:260],
                        anchor_b=sp.anchor_id,
                        quote_b=sp.text[:260],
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
        delivery_text = " ".join(
            sp.text.lower()
            for sec in ("methods", "results", "tables_figures")
            for sp in corpus.sections.get(sec, [])
        )
        if len(delivery_text) < 80:
            return alerts

        for sp in intro_spans:
            if framings.get(sp.anchor_id) != "author_claim":
                continue
            m = INTRO_PROMISE_RE.search(sp.text)
            if not m:
                continue
            tail = sp.text[m.end() :]
            # Extract distinctive content tokens (>5 chars English or 2-4 char CJK)
            en_terms = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z\-]{5,}", tail) if w.lower() not in STOPWORDS]
            zh_terms = [w for w in re.findall(r"[\u4e00-\u9fff]{3,6}", tail)]
            candidate_terms = list(dict.fromkeys(en_terms + zh_terms))
            if len(candidate_terms) < 2:
                continue
            matched = [t for t in candidate_terms if t[:5] in delivery_text]
            if len(matched) == 0:
                alerts.append(
                    AlignmentAlert(
                        alert_id=next_id("PROMISE"),
                        alert_type="unfulfilled_intro_promise",
                        severity_hint="medium",
                        category_hint="cross_section_inconsistency",
                        summary=(
                            f"Objective promised in Introduction ({', '.join(candidate_terms[:3])}) "
                            "shows no lexical match in Methods/Results."
                        ),
                        anchor_a=sp.anchor_id,
                        quote_a=sp.text[:260],
                        evidence_detail={"unmatched_terms": candidate_terms[:5]},
                    )
                )
        return alerts[:4]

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
                            summary="Non-exact p-value ('NS' or 'p > 0.05') reported without exact p-value per SAMPL guidelines.",
                            anchor_a=sp.anchor_id,
                            quote_a=sp.text[:260],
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
            # Itemized full-text exclusion reasons like "(wrong outcome n=12, no control n=9, duplicate data n=8)"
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
                vb, spb = counts[lhs_b]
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
                            summary=f"PRISMA 2020 flow arithmetic mismatch: {lhs_a}({va}) - {lhs_b}({vb}) = {expected}, but {rhs} reports {vr}.",
                            anchor_a=spa.anchor_id,
                            quote_a=spa.text[:260],
                            anchor_b=spr.anchor_id,
                            quote_b=spr.text[:260],
                            evidence_detail={"equation": label, "expected": expected, "reported": vr},
                        )
                    )

        check_diff("identified", "duplicates_removed", "screened", "identified - duplicates_removed = screened")
        check_diff("screened", "excluded_screening", "assessed", "screened - excluded_screening = assessed")
        check_diff("assessed", "excluded_fulltext", "included", "assessed - excluded_fulltext = included")

        if "excluded_fulltext" in counts and reason_items:
            rep_ex, sp_ex = counts["excluded_fulltext"]
            # Group reason items from the sentence closest to excluded_fulltext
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
                        summary=f"PRISMA 2020 itemized full-text exclusion reasons sum to {sum_reasons}, conflicting with excluded_fulltext={rep_ex}.",
                        anchor_a=sp_ex.anchor_id,
                        quote_a=sp_ex.text[:260],
                        anchor_b=sp_r.anchor_id,
                        quote_b=sp_r.text[:260],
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
            # Forbidden arithmetic total score for RoB 2
            if re.search(r"(?:total\s+rob\s*2\s+score|rob\s*2\s+(?:sum|total)\s*(?:score)?\s*[=:]\s*\d+|偏倚风险总分)", low_txt):
                violations += 1
                alerts.append(
                    AlignmentAlert(
                        alert_id=next_id("ROB2-SUM"),
                        alert_type="rob2_forbidden_sum_scoring",
                        severity_hint="high",
                        category_hint="methodology_evidence_mismatch",
                        summary="Cochrane RoB 2 prohibits arithmetic sum scoring across bias domains; overall risk must follow worst-domain floor.",
                        anchor_a=sp.anchor_id,
                        quote_a=sp.text[:260],
                    )
                )

            # Domain ratings + overall rating in same sentence or table row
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
                            summary=(
                                f"Cochrane RoB 2 worst-domain floor violated: domain ratings {dom_ratings} imply "
                                f"at least '{['low','some concerns','high'][worst]}', but overall is rated '{ov_match.group(1)}'."
                            ),
                            anchor_a=sp.anchor_id,
                            quote_a=sp.text[:260],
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
                        summary="GRADE upgrading domains (large effect, dose-response, confounding) apply only to observational studies, not RCTs.",
                        anchor_a=sp.anchor_id,
                        quote_a=sp.text[:260],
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
                        summary=(
                            f"GRADE certainty mismatch: baseline={'High' if is_rct else 'Low'} - {downs} down + {ups} up "
                            f"yields '{['Very low','Low','Moderate','High'][expected_lvl]}', but text states '{m_final.group(1)}'."
                        ),
                        anchor_a=sp.anchor_id,
                        quote_a=sp.text[:260],
                        evidence_detail={"baseline": start_lvl, "downgrades": downs, "upgrades": ups, "expected": expected_lvl, "stated": stated_lvl},
                    )
                )

        return alerts, {"triggered": True, "checked_statements": checked}

    def render_audit_brief(self, corpus: IndexedCorpus, report: AlignmentReport) -> str:
        lines: list[str] = [
            f"# Manuscript Audit Brief (`case_id`: `{corpus.case_id}`)",
            "",
            f"- `input_state`: `{corpus.input_state}` | docs=`{len(corpus.documents)}` | sentences=`{len(corpus.all_sentences)}` | tables=`{len(corpus.tables)}` | figures=`{len(corpus.figures)}`",
            f"- `framing_counts`: `{json.dumps(report.framing_counts, ensure_ascii=False)}`",
            f"- `deterministic_alerts`: `{len(report.alerts)}` (PRISMA={report.prisma_summary.get('triggered', False)}, RoB2={report.rob2_summary.get('triggered', False)}, GRADE={report.grade_summary.get('triggered', False)})",
        ]
        if corpus.parse_warnings:
            lines.append("- `parse_warnings`: " + "; ".join(corpus.parse_warnings[:6]))

        lines.append("")
        lines.append("## Dynamic Output Contract")
        lines.append(f"- Required root keys: `{json.dumps(corpus.contract_keys, ensure_ascii=False)}`")
        if corpus.review_facets:
            lines.append(f"- Case review facets: `{json.dumps(corpus.review_facets, ensure_ascii=False)}`")
        contract_preview = json.dumps(corpus.output_contract, ensure_ascii=False)
        if len(contract_preview) > 1600:
            contract_preview = contract_preview[:1597] + "..."
        lines.append(f"- Contract spec: `{contract_preview}`")

        lines.append("")
        lines.append("## Section Coverage Map")
        for sec_key, spans in corpus.sections.items():
            first_a = spans[0].anchor_id
            last_a = spans[-1].anchor_id
            lines.append(f"- `{sec_key}`: {len(spans)} sentences (`{first_a}` .. `{last_a}`)")

        lines.append("")
        lines.append("## Deterministic Cross-Section & Domain-Invariant Alerts (Verify Against Full Text)")
        if not report.alerts:
            lines.append("- None triggered automatically. Proceed with full semantic, logical, and facet-level review; do NOT force defects if manuscript is sound.")
        else:
            for al in report.alerts[:16]:
                pair = f"{al.anchor_a} vs {al.anchor_b}" if al.anchor_b else al.anchor_a
                lines.append(f"- **[{al.alert_id}] {al.alert_type}** (`{al.severity_hint}`, `{al.category_hint}`, `{pair}`): {al.summary}")
                lines.append(f"  - Quote A (`{al.anchor_a}`): \"{al.quote_a[:160]}\"")
                if al.quote_b:
                    lines.append(f"  - Quote B (`{al.anchor_b}`): \"{al.quote_b[:160]}\"")

        text = "\n".join(lines) + "\n"
        if len(text.encode("utf-8")) > 6800:
            text = text[:6200] + "\n*(brief trimmed; see alignment_alerts.json and indexed_manuscript.md)*\n"
        return text
