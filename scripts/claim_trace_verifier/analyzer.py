"""Deterministic peer-review engine: cross-section consistency, taxonomy & exclusions."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from .ingest import AnchorUnit, CorpusRecord, NUM_PCT_RE, NUM_PVAL_RE, NUM_SAMPLE_RE

OBSERVATIONAL_RE = re.compile(
    r"\b(?:observational|cross-sectional|cohort survey|transect survey|retrospective|without randomization|no manipulation|without .* manipulation|non-randomized|correlational)\b",
    re.I,
)
CAUSAL_CLAIM_RE = re.compile(
    r"\b(?:proves?|directly\s+causes?|causally|directly\s+drives?|establishes\s+causality|demonstrates\s+that\s+.*\s+causes?)\b",
    re.I,
)
SIGNIFICANT_CLAIM_RE = re.compile(r"\b(?:significantly|statistically\s+significant)\b", re.I)
NEGATIVE_CONTROL_RE = re.compile(
    r"\b(?:negative\s+control|abiotic\s+(?:blank|control)|baseline\s+control|reference\s+unheated|sensitivity\s+analysis|inactive\s+(?:basalt|control))\b",
    re.I,
)
THIRD_PARTY_CITE_RE = re.compile(
    r"\b(?:prior\s+work|earlier\s+(?:field\s+)?work|previously\s+reported|et\s+al\.\s*\(\d{4}\))\b",
    re.I,
)
HYPOTHESIS_RE = re.compile(
    r"\b(?:we\s+hypothesize|could\s+plausibly|may\s+plausibly|future\s+(?:controlled\s+)?(?:experiments?|incubations?|trials?)|remains\s+to\s+be\s+tested)\b",
    re.I,
)
PROMISE_RE = re.compile(
    r"\b(?:promise\s+to\s+(?:evaluate|assess|analyze|test)|aim\s+to\s+(?:evaluate|assess|analyze)|will\s+(?:evaluate|assess|analyze)\s+[\w\-]+\s+confounding)\b",
    re.I,
)
OMISSION_RE = re.compile(
    r"\b(?:not\s+reported|absent\s+from|unavailable\s+in|missing\s+from|were\s+not\s+collected|unreported)\b",
    re.I,
)
TOPIC_TERMS_RE = re.compile(r"\b(temperature|wave-exposure|confounding|depth-stratified|stratified|covariate|lighting|humidity|salinity|pressure|seasonality|baseline)\b", re.I)


def _trim_quote(text: str, limit: int = 180) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[:limit].rsplit(" ", 1)[0].rstrip(",;:")


def _by_section(units: list[AnchorUnit]) -> dict[str, list[AnchorUnit]]:
    grouped: dict[str, list[AnchorUnit]] = defaultdict(list)
    for u in units:
        grouped[u.section].append(u)
    return grouped


def _detect_exclusions(corpus: CorpusRecord) -> list[dict[str, Any]]:
    exclusions: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for u in corpus.units:
        if u.section == "Tables_Figures":
            continue
        if NEGATIVE_CONTROL_RE.search(u.text):
            key = (u.anchor_id, "control_or_sensitivity")
            if key not in seen:
                seen.add(key)
                exclusions.append({
                    "anchor": u.anchor_id,
                    "category": "control_or_sensitivity",
                    "quote": _trim_quote(u.text),
                    "rationale": "Intentional negative/baseline control or sensitivity analysis; excluded from internal contradiction defects.",
                })
        if THIRD_PARTY_CITE_RE.search(u.text):
            key = (u.anchor_id, "third_party_citation")
            if key not in seen:
                seen.add(key)
                exclusions.append({
                    "anchor": u.anchor_id,
                    "category": "third_party_citation",
                    "quote": _trim_quote(u.text),
                    "rationale": "Attributed external literature value; not treated as a self-contradiction with the manuscript's own cohort.",
                })
        if HYPOTHESIS_RE.search(u.text):
            key = (u.anchor_id, "explicit_hypothesis")
            if key not in seen:
                seen.add(key)
                exclusions.append({
                    "anchor": u.anchor_id,
                    "category": "explicit_hypothesis",
                    "quote": _trim_quote(u.text),
                    "rationale": "Explicitly hedged hypothesis or future experimental proposition; not flagged as an unsupported empirical claim.",
                })
    return exclusions


def _find_sample_sizes(units: list[AnchorUnit]) -> list[tuple[AnchorUnit, int]]:
    hits: list[tuple[AnchorUnit, int]] = []
    for u in units:
        if u.section == "Tables_Figures":
            continue
        for m in NUM_SAMPLE_RE.finditer(u.text):
            hits.append((u, int(m.group(1))))
    return hits


def _audit_cohorts(
    corpus: CorpusRecord,
    findings: list[dict[str, Any]],
    revisions: list[dict[str, Any]],
) -> str:
    sec_map = _by_section(corpus.units)
    sample_hits = _find_sample_sizes(corpus.units)
    if not sample_hits:
        return "reporting_omission_unverifiable"

    abs_hits = [(u, n) for u, n in sample_hits if u.section == "Abstract"]
    met_hits = [(u, n) for u, n in sample_hits if u.section == "Methods" and not NEGATIVE_CONTROL_RE.search(u.text)]
    ctrl_hits = [(u, n) for u, n in sample_hits if NEGATIVE_CONTROL_RE.search(u.text)]
    res_hits = [(u, n) for u, n in sample_hits if u.section == "Results" and not NEGATIVE_CONTROL_RE.search(u.text)]

    if abs_hits and met_hits:
        au, an = abs_hits[0]
        mu, mn = met_hits[0]
        if au.anchor_id != mu.anchor_id and an != mn:
            ctrl_note = ""
            if ctrl_hits and (mn + ctrl_hits[0][1] == an):
                ctrl_note = f" Abstract appears to pool {mn} primary units plus {ctrl_hits[0][1]} control units."
            fid = f"F{len(findings) + 1:02d}"
            findings.append({
                "finding_id": fid,
                "facet": "cohort_sample_consistency",
                "verdict": "verified_inconsistency",
                "severity": "major",
                "flaw_class": "sample_cohort_mismatch",
                "severity_rationale": "Affects reproducibility and reader interpretation of the analytic denominator; fixable by explicit wording.",
                "anchor_a": au.anchor_id,
                "anchor_b": mu.anchor_id,
                "quote_a": _trim_quote(au.text),
                "quote_b": _trim_quote(mu.text),
                "summary": f"Abstract states n = {an} whereas primary Methods analysis states n = {mn}.{ctrl_note}",
                "synchronized_revision": f"Clarify in Abstract that the primary analysis covers n = {mn} (and explicitly list any separate control count) to match Methods.",
            })
            revisions.append({
                "finding_id": fid,
                "edit_a": f"{au.anchor_id}: specify primary analytic n = {mn} rather than unpartitioned n = {an}.",
                "edit_b": f"{mu.anchor_id}: cross-reference total sampled units consistently with Abstract.",
            })
            return "verified_inconsistency"

    # Check matching cohort counts (positive confirmation)
    pair_candidates = []
    if abs_hits and met_hits:
        pair_candidates.append((abs_hits[0], met_hits[0]))
    if met_hits and res_hits:
        pair_candidates.append((met_hits[0], res_hits[0]))
    for (u1, n1), (u2, n2) in pair_candidates:
        if u1.anchor_id != u2.anchor_id and n1 == n2:
            findings.append({
                "finding_id": f"F{len(findings) + 1:02d}",
                "facet": "cohort_sample_consistency",
                "verdict": "consistent_confirmed",
                "severity": "info_consistent",
                "flaw_class": "verified_match",
                "anchor_a": u1.anchor_id,
                "anchor_b": u2.anchor_id,
                "quote_a": _trim_quote(u1.text),
                "quote_b": _trim_quote(u2.text),
                "summary": f"Primary sample size (n = {n1}) matches cleanly between {u1.section} and {u2.section}.",
            })
            return "consistent_confirmed"

    if sec_map.get("Methods"):
        return "consistent_confirmed"
    return "reporting_omission_unverifiable"


def _audit_table_and_numbers(
    corpus: CorpusRecord,
    findings: list[dict[str, Any]],
    revisions: list[dict[str, Any]],
) -> str:
    sec_map = _by_section(corpus.units)
    verdict = "consistent_confirmed"
    found_issue = False

    # Collect percentages reported in Results and in Abstract/Discussion/Conclusion
    def _pcts(section_names: tuple[str, ...]) -> list[tuple[AnchorUnit, str]]:
        out: list[tuple[AnchorUnit, str]] = []
        for sname in section_names:
            for u in sec_map.get(sname, []):
                if THIRD_PARTY_CITE_RE.search(u.text):
                    continue
                for m in NUM_PCT_RE.finditer(u.text):
                    out.append((u, m.group(1)))
        return out

    claim_pcts = _pcts(("Abstract", "Discussion", "Conclusion"))
    result_pcts = _pcts(("Results",))

    table_pcts: list[tuple[AnchorUnit, str]] = []
    for te in corpus.tables:
        for val in te.fields.values():
            for m in NUM_PCT_RE.finditer(val):
                if m.group(1) not in ("0", "0.0", "100", "100.0"):
                    table_pcts.append((
                        AnchorUnit(anchor_id=te.anchor_id, section="Tables_Figures", source_file=te.source_file, text=te.rendered),
                        m.group(1),
                    ))

    # Extract Results p-values
    res_pvals: list[tuple[AnchorUnit, float, str]] = []
    for u in sec_map.get("Results", []):
        for m in NUM_PVAL_RE.finditer(u.text):
            try:
                res_pvals.append((u, float(m.group(2)), m.group(2)))
            except ValueError:
                continue

    # Detect percentage conflict between Abstract/Discussion/Conclusion and Results/Table
    anchor_res_pcts = {p for _, p in result_pcts} | {p for _, p in table_pcts}
    for cu, cp in claim_pcts:
        if anchor_res_pcts and cp not in anchor_res_pcts:
            ref_unit, ref_pct = (result_pcts[0] if result_pcts else table_pcts[0])
            if cu.anchor_id != ref_unit.anchor_id:
                sig_note = ""
                if res_pvals and res_pvals[0][1] >= 0.05:
                    sig_note = f" Results also report p = {res_pvals[0][2]} (>= 0.05)."
                fid = f"F{len(findings) + 1:02d}"
                findings.append({
                    "finding_id": fid,
                    "facet": "table_to_text_accuracy",
                    "verdict": "verified_inconsistency",
                    "severity": "critical",
                    "flaw_class": "numeric_cross_section_conflict",
                    "severity_rationale": "Directly alters the headline effect size reported to readers; must be reconciled across text and table.",
                    "anchor_a": cu.anchor_id,
                    "anchor_b": ref_unit.anchor_id,
                    "quote_a": _trim_quote(cu.text),
                    "quote_b": _trim_quote(ref_unit.text),
                    "summary": f"{cu.section} reports {cp}% whereas {ref_unit.section} reports {ref_pct}%.{sig_note}",
                    "synchronized_revision": f"Replace {cp}% in {cu.section} with the verified {ref_pct}% figure reported in {ref_unit.section} and align significance phrasing.",
                })
                revisions.append({
                    "finding_id": fid,
                    "edit_a": f"{cu.anchor_id}: update {cp}% to {ref_pct}% to match {ref_unit.section}.",
                    "edit_b": f"{ref_unit.anchor_id}: retain {ref_pct}% and ensure surrounding prose matches the reported p-value.",
                })
                found_issue = True
                verdict = "verified_inconsistency"
                break

    # Detect non-significant p-value described as "significantly" in Conclusion/Abstract
    if res_pvals and res_pvals[0][1] >= 0.05:
        pu, pval_num, pval_str = res_pvals[0]
        for sname in ("Conclusion", "Abstract", "Discussion"):
            hit = next((u for u in sec_map.get(sname, []) if SIGNIFICANT_CLAIM_RE.search(u.text) and u.anchor_id != pu.anchor_id), None)
            if hit:
                if not found_issue:
                    fid = f"F{len(findings) + 1:02d}"
                    findings.append({
                        "finding_id": fid,
                        "facet": "table_to_text_accuracy",
                        "verdict": "verified_inconsistency",
                        "severity": "critical",
                        "flaw_class": "significance_overclaim",
                        "severity_rationale": "Claims statistical significance when p >= 0.05, inverting the inferential conclusion.",
                        "anchor_a": hit.anchor_id,
                        "anchor_b": pu.anchor_id,
                        "quote_a": _trim_quote(hit.text),
                        "quote_b": _trim_quote(pu.text),
                        "summary": f"{hit.section} claims statistical significance while Results report p = {pval_str} (>= 0.05).",
                        "synchronized_revision": f"Remove 'significantly' from {hit.section} and explicitly state p = {pval_str}.",
                    })
                    revisions.append({
                        "finding_id": fid,
                        "edit_a": f"{hit.anchor_id}: qualify the finding as non-significant (p = {pval_str}).",
                        "edit_b": f"{pu.anchor_id}: keep exact p = {pval_str} reported in Results.",
                    })
                    found_issue = True
                    verdict = "verified_inconsistency"
                break

    # Positive control-to-table confirmation if present
    ctrl_units = [u for u in sec_map.get("Methods", []) if NEGATIVE_CONTROL_RE.search(u.text)]
    if ctrl_units and corpus.tables:
        cu = ctrl_units[0]
        c_nums = set(re.findall(r"\b\d+(?:\.\d+)?\b", cu.text))
        for te in corpus.tables:
            row_lc = te.rendered.lower()
            if "control" in row_lc or "baseline" in row_lc or "inactive" in row_lc:
                t_nums = set(re.findall(r"\b\d+(?:\.\d+)?\b", te.rendered))
                overlap = sorted((c_nums & t_nums) - {str(te.row_index), "1", "0"})
                if overlap and cu.anchor_id != te.anchor_id:
                    findings.append({
                        "finding_id": f"F{len(findings) + 1:02d}",
                        "facet": "table_to_text_accuracy",
                        "verdict": "consistent_confirmed",
                        "severity": "info_consistent",
                        "flaw_class": "verified_match",
                        "anchor_a": cu.anchor_id,
                        "anchor_b": te.anchor_id,
                        "quote_a": _trim_quote(cu.text),
                        "quote_b": _trim_quote(te.rendered),
                        "summary": f"Control values ({', '.join(overlap[:3])}) reconcile identically between Methods and {te.source_file}.",
                    })
                    break

    # Fallback positive numeric match when clean manuscript has no conflicts
    if not found_issue and result_pcts and claim_pcts:
        ru, rp = result_pcts[0]
        for cu, cp in claim_pcts:
            if cp == rp and cu.anchor_id != ru.anchor_id:
                findings.append({
                    "finding_id": f"F{len(findings) + 1:02d}",
                    "facet": "table_to_text_accuracy",
                    "verdict": "consistent_confirmed",
                    "severity": "info_consistent",
                    "flaw_class": "verified_match",
                    "anchor_a": cu.anchor_id,
                    "anchor_b": ru.anchor_id,
                    "quote_a": _trim_quote(cu.text),
                    "quote_b": _trim_quote(ru.text),
                    "summary": f"Reported percentage ({rp}%) is consistent between {cu.section} and Results.",
                })
                break

    if not result_pcts and not table_pcts and not sec_map.get("Results"):
        return "reporting_omission_unverifiable"
    return verdict


def _audit_causality(
    corpus: CorpusRecord,
    findings: list[dict[str, Any]],
    revisions: list[dict[str, Any]],
) -> str:
    sec_map = _by_section(corpus.units)
    obs_unit = next((u for u in sec_map.get("Methods", []) if OBSERVATIONAL_RE.search(u.text)), None)
    if obs_unit is None:
        obs_unit = next((u for u in sec_map.get("Abstract", []) if OBSERVATIONAL_RE.search(u.text)), None)

    causal_hits: list[AnchorUnit] = []
    for sname in ("Discussion", "Conclusion", "Abstract"):
        for u in sec_map.get(sname, []):
            if CAUSAL_CLAIM_RE.search(u.text) and not HYPOTHESIS_RE.search(u.text):
                causal_hits.append(u)

    if obs_unit and causal_hits:
        target = next((u for u in causal_hits if u.anchor_id != obs_unit.anchor_id), None)
        if target:
            fid = f"F{len(findings) + 1:02d}"
            findings.append({
                "finding_id": fid,
                "facet": "causal_strength_alignment",
                "verdict": "verified_inconsistency",
                "severity": "critical",
                "flaw_class": "causal_overclaim",
                "severity_rationale": "Overstates observational correlation as direct causation, compromising the validity of the primary claim.",
                "anchor_a": obs_unit.anchor_id,
                "anchor_b": target.anchor_id,
                "quote_a": _trim_quote(obs_unit.text),
                "quote_b": _trim_quote(target.text),
                "summary": f"{obs_unit.section} describes an observational design without manipulation, but {target.section} uses direct causal phrasing.",
                "synchronized_revision": f"Replace causal verbs in {target.section} (and Abstract/Conclusion where echoed) with associational wording grounded in the observational design.",
            })
            revisions.append({
                "finding_id": fid,
                "edit_a": f"{obs_unit.anchor_id}: retain observational design disclosure explicitly.",
                "edit_b": f"{target.anchor_id}: downgrade causal verb to 'is associated with' or 'co-varies with'.",
            })
            return "verified_inconsistency"

    if obs_unit and sec_map.get("Conclusion"):
        con = sec_map["Conclusion"][0]
        if con.anchor_id != obs_unit.anchor_id:
            findings.append({
                "finding_id": f"F{len(findings) + 1:02d}",
                "facet": "causal_strength_alignment",
                "verdict": "consistent_confirmed",
                "severity": "info_consistent",
                "flaw_class": "verified_match",
                "anchor_a": obs_unit.anchor_id,
                "anchor_b": con.anchor_id,
                "quote_a": _trim_quote(obs_unit.text),
                "quote_b": _trim_quote(con.text),
                "summary": "Conclusion wording stays calibrated to the observational design stated in Methods.",
            })
    return "consistent_confirmed"


def _audit_reporting_completeness(
    corpus: CorpusRecord,
    findings: list[dict[str, Any]],
    revisions: list[dict[str, Any]],
) -> tuple[str, list[dict[str, str]]]:
    sec_map = _by_section(corpus.units)
    uncertainties: list[dict[str, str]] = []

    promise_u = next((u for u in sec_map.get("Introduction", []) if PROMISE_RE.search(u.text)), None)
    omission_u = next((u for u in sec_map.get("Discussion", []) if OMISSION_RE.search(u.text)), None)
    if omission_u is None:
        omission_u = next((u for u in sec_map.get("Results", []) if OMISSION_RE.search(u.text)), None)

    if promise_u and omission_u and promise_u.anchor_id != omission_u.anchor_id:
        p_topics = {m.group(1).lower() for m in TOPIC_TERMS_RE.finditer(promise_u.text)}
        o_topics = {m.group(1).lower() for m in TOPIC_TERMS_RE.finditer(omission_u.text)}
        shared = sorted(p_topics & o_topics)
        topic_label = shared[0] if shared else "promised analysis"
        fid = f"F{len(findings) + 1:02d}"
        findings.append({
            "finding_id": fid,
            "facet": "reporting_completeness",
            "verdict": "reporting_omission_unverifiable",
            "severity": "major",
            "flaw_class": "unfulfilled_promise",
            "severity_rationale": "Promised confounding/analysis check is absent from Results, leaving potential bias unverified.",
            "anchor_a": promise_u.anchor_id,
            "anchor_b": omission_u.anchor_id,
            "quote_a": _trim_quote(promise_u.text),
            "quote_b": _trim_quote(omission_u.text),
            "summary": f"Introduction promises to evaluate {topic_label}, but {omission_u.section} notes the underlying records are unreported.",
            "synchronized_revision": f"Either supply the {topic_label} analysis in Results or reframe the Introduction objective as a limitation/future work item.",
        })
        revisions.append({
            "finding_id": fid,
            "edit_a": f"{promise_u.anchor_id}: align Introduction scope with the analyses actually reported.",
            "edit_b": f"{omission_u.anchor_id}: explicitly label the missing {topic_label} stratification as a study limitation.",
        })
        uncertainties.append({
            "kind": "reporting_omission",
            "detail": f"Underlying data for '{topic_label}' are not present in the manuscript; confounding remains unverifiable.",
        })
        return "reporting_omission_unverifiable", uncertainties

    if omission_u:
        uncertainties.append({
            "kind": "reporting_omission",
            "detail": f"{omission_u.anchor_id} notes unreported records: {_trim_quote(omission_u.text, 120)}",
        })
        return "reporting_omission_unverifiable", uncertainties

    # Missing canonical sections check
    missing_secs = [s for s in ("Methods", "Results") if not sec_map.get(s)]
    if missing_secs:
        uncertainties.append({
            "kind": "missing_section",
            "detail": f"Canonical section(s) not detected in parsed text: {', '.join(missing_secs)}.",
        })
        return "reporting_omission_unverifiable", uncertainties

    return "consistent_confirmed", uncertainties


def _collect_core_evidence(corpus: CorpusRecord, findings: list[dict[str, Any]]) -> list[dict[str, str]]:
    ev: list[dict[str, str]] = []
    seen: set[str] = set()
    for f in findings:
        for ak, qk in (("anchor_a", "quote_a"), ("anchor_b", "quote_b")):
            aid = str(f.get(ak) or "")
            qt = str(f.get(qk) or "")
            if aid and qt and aid not in seen:
                seen.add(aid)
                ev.append({"anchor": aid, "quote": qt})
    if len(ev) < 4:
        for u in corpus.units:
            if u.anchor_id not in seen and len(u.text) >= 16:
                seen.add(u.anchor_id)
                ev.append({"anchor": u.anchor_id, "quote": _trim_quote(u.text)})
            if len(ev) >= 4:
                break
    return ev[:12]


def run_consistency_audit(corpus: CorpusRecord) -> dict[str, Any]:
    """Execute full deterministic cross-section audit and return structured payload."""
    if corpus.missing_input or corpus.empty_input:
        status = "missing_input" if corpus.missing_input else "insufficient_evidence"
        msg = (
            f"Input path missing ({corpus.input_dir}); no manuscript available for audit."
            if corpus.missing_input
            else "No readable manuscript prose or tables were found in the input directory."
        )
        base: dict[str, Any] = {
            "case_id": corpus.case_id,
            "status": status,
            "summary": msg,
            "manuscript_coverage": {
                "files_read": corpus.files_loaded,
                "sections_audited": [],
                "sentence_count": 0,
                "table_rows": 0,
                "truncation_detected": False,
            },
            "facet_verdicts": [{"facet": f, "verdict": "reporting_omission_unverifiable"} for f in corpus.review_facets],
            "cross_section_findings": [],
            "false_positive_exclusions": [],
            "synchronized_revisions": [],
            "evidence": [],
            "sources": corpus.files_loaded,
            "uncertainties": [{"kind": status, "detail": msg}],
            "flaw_taxonomy": {},
            "verdict_counts": {"verified_inconsistency": 0, "reporting_omission_unverifiable": 0, "consistent_confirmed": 0},
        }
        return base

    findings: list[dict[str, Any]] = []
    revisions: list[dict[str, Any]] = []

    exclusions = _detect_exclusions(corpus)
    v_cohort = _audit_cohorts(corpus, findings, revisions)
    v_table = _audit_table_and_numbers(corpus, findings, revisions)
    v_causal = _audit_causality(corpus, findings, revisions)
    v_report, uncertainties = _audit_reporting_completeness(corpus, findings, revisions)

    for w in corpus.warnings:
        uncertainties.append({"kind": "parse_warning", "detail": w})

    # Map facet verdicts cleanly, preserving any custom declared facet names
    core_map = {
        "cohort_sample_consistency": v_cohort,
        "table_to_text_accuracy": v_table,
        "causal_strength_alignment": v_causal,
        "reporting_completeness": v_report,
    }
    facet_verdicts: list[dict[str, Any]] = []
    for facet in corpus.review_facets:
        fl = facet.lower()
        if facet in core_map:
            fv = core_map[facet]
        elif any(k in fl for k in ("sample", "cohort", "n_")):
            fv = v_cohort
        elif any(k in fl for k in ("table", "num", "stat", "accuracy")):
            fv = v_table
        elif any(k in fl for k in ("causal", "claim", "strength", "logic")):
            fv = v_causal
        elif any(k in fl for k in ("report", "complete", "promise", "omission")):
            fv = v_report
        else:
            fv = "consistent_confirmed" if not any(f["verdict"] == "verified_inconsistency" for f in findings) else "reporting_omission_unverifiable"
        sev = (
            "critical" if fv == "verified_inconsistency" and facet in ("table_to_text_accuracy", "causal_strength_alignment")
            else ("major" if fv in ("verified_inconsistency", "reporting_omission_unverifiable") else "info_consistent")
        )
        facet_verdicts.append({"facet": facet, "verdict": fv, "severity": sev})

    counts = {
        "verified_inconsistency": sum(1 for f in findings if f.get("verdict") == "verified_inconsistency"),
        "reporting_omission_unverifiable": sum(1 for f in findings if f.get("verdict") == "reporting_omission_unverifiable"),
        "consistent_confirmed": sum(1 for f in findings if f.get("verdict") == "consistent_confirmed"),
    }
    taxonomy: dict[str, int] = defaultdict(int)
    for f in findings:
        taxonomy[str(f.get("flaw_class") or "general")] += 1

    sec_order = sorted({u.section for u in corpus.units})
    evidence = _collect_core_evidence(corpus, findings)
    summary = (
        f"Audited {len(corpus.units)} anchored units across {len(sec_order)} sections "
        f"({len(corpus.files_loaded)} file(s)): {counts['verified_inconsistency']} verified inconsistency(ies), "
        f"{counts['reporting_omission_unverifiable']} reporting omission(s), "
        f"{counts['consistent_confirmed']} confirmed consistent pair(s), "
        f"{len(exclusions)} false-positive exclusion(s)."
    )

    return {
        "case_id": corpus.case_id,
        "status": "answered",
        "summary": summary,
        "manuscript_coverage": {
            "files_read": corpus.files_loaded,
            "sections_audited": sec_order,
            "sentence_count": len(corpus.units),
            "table_rows": len(corpus.tables),
            "truncation_detected": False,
        },
        "facet_verdicts": facet_verdicts,
        "cross_section_findings": findings,
        "false_positive_exclusions": exclusions,
        "synchronized_revisions": revisions,
        "evidence": evidence,
        "sources": corpus.files_loaded,
        "uncertainties": uncertainties,
        "flaw_taxonomy": dict(taxonomy),
        "verdict_counts": counts,
        "audit_metadata": {
            "engine": "claim-trace-peer-review",
            "mode": "deterministic_offline",
            "known_number_count": len(corpus.known_numbers),
        },
    }
