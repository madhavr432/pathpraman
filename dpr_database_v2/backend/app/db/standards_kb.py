"""Offline curated IRC / MoRTH / NHAI / Platform reference knowledge base.

Note: Contains structured engineering reference summaries, curated parameter thresholds,
and platform guidance only — never reproduces copyrighted full codebooks verbatim.
"""
from __future__ import annotations

import re
from typing import Any

STANDARDS_KB_ENTRIES: tuple[dict[str, Any], ...] = (
    {
        "entry_id": "IRC-SP84-OVERVIEW",
        "body": "IRC",
        "standard_id": "IRC:SP:84-2019",
        "standard_title": "Manual of Specifications & Standards for Four Laning of Highways (IRC:SP:84-2019)",
        "edition": "2019",
        "clause_ref": "IRC:SP:84-2019 Section 2",
        "domain": "Geometric Design",
        "topic": "4-Laning Geometric Design Standards Overview",
        "keywords": ["irc sp 84", "four laning", "4-lane", "geometric", "design speed", "cross section", "nhai"],
        "key_values": {
            "ruling_design_speed_plain_kmph": 100,
            "min_design_speed_plain_kmph": 80,
            "carriageway_width_per_side_m": 7.0,
            "paved_shoulder_width_m": 1.5,
            "crossfall_bituminous_pct": 2.5,
        },
        "summary_en": (
            "Primary NHAI baseline manual for 4-lane highways. Establishes ruling/minimum design speeds "
            "(100/80 km/h in plain/rolling terrain unless relaxed in Schedule D), 7.0 m dual carriageway per direction, "
            "1.5 m paved shoulder, median geometry, curve radii, sight distance, service roads, and structures."
        ),
        "summary_hi": (
            "चार-लेन राष्ट्रीय राजमार्गों (4-Laning) के लिए मुख्य IRC मानक: मैदानी क्षेत्र में सामान्यतः 100/80 किमी/घंटा डिजाइन गति, "
            "प्रत्येक दिशा में 7.0 मीटर कैरिजवे, 1.5 मीटर पेव्ड शोल्डर, मोड़ त्रिज्या व Schedule D विचलन नियम।"
        ),
        "mvp_check_status": "automated",
        "source_type": "curated_summary",
    },
    {
        "entry_id": "IRC-SP84-HCR-RADIUS",
        "body": "IRC",
        "standard_id": "IRC:SP:84-2019",
        "standard_title": "Horizontal Curve Radii & Superelevation (IRC:SP:84-2019)",
        "edition": "2019",
        "clause_ref": "IRC:SP:84-2019 Cl. 2.9.2",
        "domain": "Geometric Design",
        "topic": "Minimum Horizontal Curve Radius vs Design Speed",
        "keywords": ["hcr", "horizontal curve", "radius", "400", "250", "155", "superelevation", "schedule d", "2.9.2"],
        "key_values": {
            "100_kmph_desirable_min_radius_m": 400,
            "80_kmph_absolute_min_radius_m": 250,
            "65_kmph_min_radius_m": 155,
            "max_superelevation_plain_pct": 7.0,
        },
        "summary_en": (
            "Minimum horizontal curve radii verified in Design chainage: >= 400 m for 100 km/h ruling speed, "
            ">= 250 m for 80 km/h constrained zones, and >= 155 m for 65 km/h sharp turns. "
            "Sub-400 m curves at 80 km/h require verified Schedule D exception traceability."
        ),
        "summary_hi": (
            "हॉरिजॉन्टल कर्व (HCR) न्यूनतम त्रिज्या: 100 किमी/घंटा पर >= 400 मी, 80 किमी/घंटा पर >= 250 मी, "
            "और 65 किमी/घंटा पर >= 155 मी। यदि 80 किमी/घंटा या कम त्रिज्या है तो Schedule D अनुमोदन जांचें।"
        ),
        "mvp_check_status": "automated",
        "source_type": "curated_summary",
    },
    {
        "entry_id": "IRC-SP84-TCS-WIDTHS",
        "body": "IRC",
        "standard_id": "IRC:SP:84-2019",
        "standard_title": "Typical Cross Section (TCS) Carriageway, Shoulder & Median Widths",
        "edition": "2019",
        "clause_ref": "IRC:SP:84-2019 Cl. 2.4, 2.6, 2.7",
        "domain": "Typical Cross Sections",
        "topic": "Carriageway, Paved Shoulder, Earthen Shoulder & Median Widths",
        "keywords": ["tcs", "carriageway", "paved shoulder", "earthen shoulder", "median", "width", "7.0", "1.5", "2.4", "2.6"],
        "key_values": {
            "min_carriageway_per_direction_m": 7.0,
            "min_paved_shoulder_m": 1.5,
            "typical_earthen_shoulder_m": 2.0,
            "camber_bituminous_pct": 2.5,
        },
        "summary_en": (
            "Standard 4-lane cross-section per direction requires at least 7.0 m carriageway width (Cl. 2.4) "
            "and 1.5 m paved shoulder width (Cl. 2.6), typically bordered by 2.0 m earthen shoulder in open rural stretches. "
            "Median width depends on raised/flush/depressed configuration and structure approaches (Cl. 2.7)."
        ),
        "summary_hi": (
            "मानक TCS में प्रत्येक दिशा में न्यूनतम 7.0 मीटर कैरिजवे (Cl. 2.4) और 1.5 मीटर पेव्ड शोल्डर (Cl. 2.6) आवश्यक है। "
            "मीडियन की चौड़ाई शहरी/ग्रामीण और संरचना (structure) एप्रोच के अनुसार बदलती है।"
        ),
        "mvp_check_status": "automated",
        "source_type": "curated_summary",
    },
    {
        "entry_id": "IRC-SP84-SERVICE-ROAD",
        "body": "IRC",
        "standard_id": "IRC:SP:84-2019",
        "standard_title": "Service Roads, Slip Roads & Grade Separators (VUP/LVUP/PUP)",
        "edition": "2019",
        "clause_ref": "IRC:SP:84-2019 Cl. 2.12 / Sec. 7",
        "domain": "Typical Cross Sections",
        "topic": "Service Road Widths, Slip Roads & Crossings",
        "keywords": ["service road", "slip road", "vup", "lvup", "pup", "flyover", "rob", "rub", "underpass"],
        "key_values": {
            "typical_service_road_carriageway_m": 7.0,
            "min_slip_road_width_m": 5.5,
        },
        "summary_en": (
            "Service and slip roads carry local traffic near built-up settlements, junctions, and VUP/LVUP approaches. "
            "Verify consistency of service/slip road chainages and widths (e.g. 5.5 m / 7.0 m LHS vs RHS) across TCS drawings, "
            "TCS schedules, Schedule B, and the Main DPR."
        ),
        "summary_hi": (
            "बस्तियों, जंक्शन और VUP/LVUP के पास सर्विस/स्लिप रोड की चौड़ाई (जैसे 5.5 मी / 7.0 मी LHS/RHS) व चैनेज "
            "को TCS ड्राइंग, TCS शेड्यूल और Schedule B में समान होना चाहिए।"
        ),
        "mvp_check_status": "partial_tier2",
        "source_type": "curated_summary",
    },
    {
        "entry_id": "IRC-SP73-2018",
        "body": "IRC",
        "standard_id": "IRC:SP:73-2018",
        "standard_title": "Manual of Specifications & Standards for Two Laning of Highways with Paved Shoulder (IRC:SP:73-2018)",
        "edition": "2018",
        "clause_ref": "IRC:SP:73-2018 Section 2",
        "domain": "Geometric Design",
        "topic": "2-Lane with Paved Shoulder Baseline",
        "keywords": ["irc sp 73", "two lane", "2-lane", "existing road", "widening", "paved shoulder"],
        "key_values": {
            "carriageway_width_m": 7.0,
            "paved_shoulder_each_side_m": 1.5,
        },
        "summary_en": (
            "Applies to 2-lane highways with paved shoulders (7.0 m carriageway + 1.5 m paved shoulder each side). "
            "Useful when reviewing Schedule A existing road configuration prior to 2-lane to 4-lane upgradation."
        ),
        "summary_hi": (
            "2-लेन पेव्ड शोल्डर हाइवे मानक (7.0 मी कैरिजवे + दोनों ओर 1.5 मी पेव्ड शोल्डर)। 2-लेन से 4-लेन चौड़ीकरण में "
            "Schedule A की मौजूदा सड़क जांचने में उपयोगी।"
        ),
        "mvp_check_status": "reference_only",
        "source_type": "curated_summary",
    },
    {
        "entry_id": "IRC-SP23-1983",
        "body": "IRC",
        "standard_id": "IRC:SP:23-1983",
        "standard_title": "Vertical Curves for Highways (IRC:SP:23-1983)",
        "edition": "1983",
        "clause_ref": "IRC:SP:23-1983 / IRC:SP:84 Cl. 2.9.5",
        "domain": "Vertical Alignment",
        "topic": "Vertical Curves, Gradients & K-Values (VCR)",
        "keywords": ["vcr", "vertical curve", "k value", "k-value", "summit", "valley", "gradient", "irc sp 23", "ssd"],
        "key_values": {
            "ruling_gradient_plain_pct": 3.3,
            "limiting_gradient_plain_pct": 5.0,
        },
        "summary_en": (
            "Governs summit and valley vertical curve length using K = L / A (algebraic grade difference A) tied to stopping/headlight "
            "sight distance. Automated VCR K-value compliance requires verified design speed, K column, and grade context "
            "(currently surfaced in Pending Verification Rules + officer curve checks)."
        ),
        "summary_hi": (
            "सड़क की ऊर्ध्वाधर गोलाई (VCR - समिट और वैली कर्व) व ढलान (gradient) के लिए K = L / A नियम। "
            "स्वचालित K-वैल्यू जांच के लिए सत्यापित ग्रेड व डिजाइन गति आवश्यक है।"
        ),
        "mvp_check_status": "partial_tier2",
        "source_type": "curated_summary",
    },
    {
        "entry_id": "IRC-37-2018",
        "body": "IRC",
        "standard_id": "IRC:37-2018",
        "standard_title": "Guidelines for the Design of Flexible Pavements (IRC:37-2018)",
        "edition": "2018",
        "clause_ref": "IRC:37-2018 (4th Revision)",
        "domain": "Pavement",
        "topic": "Flexible Pavement Crust Design (CBR, MSA, IITPAVE)",
        "keywords": ["irc 37", "pavement", "cbr", "msa", "iitpave", "bc", "dbm", "wmm", "gsb", "vdf", "ldf", "axle load", "flexible"],
        "key_values": {
            "typical_layers": ["BC (Bituminous Concrete)", "DBM (Dense Bituminous Macadam)", "WMM (Wet Mix Macadam)", "GSB (Granular Sub-Base)"],
            "design_life_years_typical": 20,
        },
        "summary_en": (
            "Mechanistic-empirical design method for flexible pavements. Inputs include subgrade effective CBR (%), "
            "commercial vehicle traffic (CVPD), growth rate, VDF, LDF, and cumulative design traffic (MSA), checked via IITPAVE "
            "horizontal tensile strain (fatigue) and vertical compressive strain (rutting). Platform cross-checks BC/DBM/WMM/GSB "
            "thicknesses and traffic/CBR figures across Pavement Report, Draft DPR, and PATSC PPT."
        ),
        "summary_hi": (
            "फ्लेक्सिबल पेवमेंट डिजाइन (IRC:37-2018): सबग्रेड CBR%, CVPD, VDF, LDF और कुल MSA के आधार पर BC, DBM, WMM, GSB "
            "परतों की मोटाई और IITPAVE स्ट्रेन जांच की जाती है।"
        ),
        "mvp_check_status": "partial_tier2",
        "source_type": "curated_summary",
    },
    {
        "entry_id": "IRC-58-2015",
        "body": "IRC",
        "standard_id": "IRC:58-2015",
        "standard_title": "Guidelines for the Design of Plain Jointed Rigid Pavements for Highways (IRC:58-2015)",
        "edition": "2015",
        "clause_ref": "IRC:58-2015",
        "domain": "Pavement",
        "topic": "Rigid / Concrete Pavement (PQC & DLC)",
        "keywords": ["irc 58", "rigid", "pqc", "dlc", "concrete pavement", "dowel", "tie bar", "toll plaza"],
        "key_values": {
            "typical_layers": ["PQC (Pavement Quality Concrete)", "Separation Membrane", "DLC (Dry Lean Concrete)", "GSB"],
        },
        "summary_en": (
            "Applies to concrete pavements (PQC over DLC + GSB), commonly used at toll plazas, built-up stretches, or main "
            "carriageways. Covers flexural fatigue, dowel bars at transverse joints, tie bars at longitudinal joints, and reinforcement details."
        ),
        "summary_hi": (
            "रिजिड (कंक्रीट) पेवमेंट (PQC, DLC, डॉवेल बार व टाई बार) के लिए मानक — विशेषकर टोल प्लाजा या कंक्रीट खंडों हेतु।"
        ),
        "mvp_check_status": "reference_only",
        "source_type": "curated_summary",
    },
    {
        "entry_id": "IRC-67-35-FURNITURE",
        "body": "IRC",
        "standard_id": "IRC:67-2022 / IRC:35-2015",
        "standard_title": "Road Signs, Pavement Markings & Safety Furniture (IRC:67, IRC:35, IRC:SP:84 Sec. 9)",
        "edition": "2022 / 2015",
        "clause_ref": "IRC:67 / IRC:35 / Schedule B Annexure-II",
        "domain": "Road Safety & Furniture",
        "topic": "Signage, Road Markings & Metal Beam Crash Barriers",
        "keywords": ["irc 67", "irc 35", "road furniture", "signage", "marking", "crash barrier", "thrie beam", "w beam", "safety"],
        "key_values": {
            "crash_barrier_types": ["W-Beam", "Thrie-Beam (Schedule B Annexure-II)"],
        },
        "summary_en": (
            "Covers mandatory, cautionary, and informatory road signs (IRC:67), thermoplastic pavement markings & studs (IRC:35), "
            "and W-beam/Thrie-beam crash barriers on high embankments, sharp curves, and bridge approaches."
        ),
        "summary_hi": (
            "रोड साइन (IRC:67), थर्मोप्लास्टिक रोड मार्किंग (IRC:35) तथा ऊँचे तटबंध व पुल एप्रोच पर W-बीम / थ्री-बीम क्रैश बैरियर नियम।"
        ),
        "mvp_check_status": "reference_only",
        "source_type": "curated_summary",
    },
    {
        "entry_id": "MORTH-REV5-OVERVIEW",
        "body": "MoRTH",
        "standard_id": "MoRTH 5th Revision (2013)",
        "standard_title": "MoRTH Specifications for Road and Bridge Works (5th Revision)",
        "edition": "2013",
        "clause_ref": "MoRTH Sec. 100–3000",
        "domain": "Cost & Specifications",
        "topic": "MoRTH Specification Sections & BOQ Rate Audit Structure",
        "keywords": ["morth", "5th revision", "specification", "sec 300", "sec 400", "sec 500", "sec 600", "sec 800", "boq", "sor", "non-sor"],
        "key_values": {
            "sec_300": "Earthwork, Erosion Control & Drainage (97% MDD subgrade)",
            "sec_400": "Sub-Bases, Bases (Non-Bituminous): GSB & WMM",
            "sec_500": "Bases & Surface Courses (Bituminous): Prime/Tack/DBM/BC",
            "sec_600": "Concrete Pavement (DLC & PQC)",
            "sec_800": "Traffic Signs, Markings & Appurtenances",
        },
        "summary_en": (
            "Standard specification baseline for NHAI road/bridge BOQ items: Sec 100 General, Sec 200 Clearing, "
            "Sec 300 Earthwork/Subgrade, Sec 400 GSB/WMM, Sec 500 Bituminous (DBM/BC), Sec 600 Rigid Pavement, Sec 800 Furniture. "
            "Platform automates BOQ arithmetic, cached Excel error detection, and RECAP totals; Non-SOR rate justification "
            "and lab quality compliance require Tier-3 officer review."
        ),
        "summary_hi": (
            "MoRTH (5वां संशोधन) सड़क व पुल निर्माण विनिर्देश: Sec 300 मिट्टी कार्य, Sec 400 GSB/WMM, Sec 500 DBM/BC, "
            "Sec 600 PQC, Sec 800 रोड फर्नीचर। Non-SOR दरों का औचित्य अधिकारी द्वारा Tier-3 में जांचा जाता है।"
        ),
        "mvp_check_status": "partial_tier2",
        "source_type": "curated_summary",
    },
    {
        "entry_id": "NHAI-SCHEDULES-ABCD",
        "body": "NHAI",
        "standard_id": "NHAI Concession Schedules",
        "standard_title": "NHAI Model Concession / Contract Schedules (Schedule A, B, C, D)",
        "edition": "Project Specific",
        "clause_ref": "Schedules A, B, C & D (Appendix A-I to A-IV)",
        "domain": "Completeness & Schedules",
        "topic": "Structure of Schedule A, B, C, D & Appendix A-IV Mapping",
        "keywords": ["schedule a", "schedule b", "schedule c", "schedule d", "appendix a-iv", "appendix a-i", "concession", "chainage basis", "existing", "design"],
        "key_values": {
            "schedule_a": "Site of the Project, Existing Road, ROW, Structures & Appendix A-I to A-IV",
            "schedule_b": "Development of the Project Highway (4-laning scope, TCS chainages, bypasses, structures)",
            "schedule_c": "Project Facilities (Toll Plaza, Wayside Amenities, Truck Lay-byes, Highway Lighting, ATMS)",
            "schedule_d": "Specifications & Standards + Authorized Deviations/Exceptions (e.g., 80 km/h stretches)",
        },
        "summary_en": (
            "Schedule A defines Existing site/ROW/structures (Existing Chainage); Schedule B specifies Design 4-laning scope & TCS; "
            "Schedule C covers project facilities; Schedule D states standards and authorized design deviations. "
            "Existing vs Design chainages cannot be compared directly unless Appendix A-IV station equations map them."
        ),
        "summary_hi": (
            "Schedule A में मौजूदा सड़क (Existing Chainage) व ROW विवरण, Schedule B में प्रस्तावित 4-लेन कार्य (Design Chainage), "
            "Schedule C में टोल प्लाजा/सुविधाएं और Schedule D में मानक व स्वीकृत छूट होती हैं। Appendix A-IV के बिना Existing व Design चैनेज की सीधी तुलना नहीं हो सकती।"
        ),
        "mvp_check_status": "automated",
        "source_type": "curated_summary",
    },
    {
        "entry_id": "NHAI-HAM-VS-EPC-COSTS",
        "body": "NHAI",
        "standard_id": "NHAI Cost & Appraisal",
        "standard_title": "HAM vs. EPC Cost Recapitulation & PATSC Consistency Rules",
        "edition": "NHAI Appraisal",
        "clause_ref": "RECAP (HAM) / RECAP (EPC) / PATSC PPT",
        "domain": "Cost & BOQ",
        "topic": "HAM vs EPC Total Project Cost, GST, Centages & PATSC Comparison",
        "keywords": ["ham", "epc", "recap", "civil cost", "total project cost", "gst", "labour cess", "centages", "patsc", "utility shifting", "la cost"],
        "key_values": {
            "ham_includes": "Civil Cost + Utility Shifting + GST + Centages + IDC/Financing (as applicable) -> HAM TPC",
            "epc_includes": "Civil Cost + Utility Shifting + GST + Centages -> EPC TPC",
            "never_mix": ["Net Civil Cost vs GST @ 18% on Civil Cost", "HAM TPC vs EPC TPC", "BPC vs TPC"],
        },
        "summary_en": (
            "Project cost estimates often contain parallel RECAP (HAM) and RECAP (EPC) tabs. Net Civil Cost, GST, Labour Cess, "
            "Utility Shifting, Land Acquisition (LA), and HAM vs EPC Total Project Cost (TPC) must only be compared within the same scope "
            "against the Main DPR and PATSC Executive PPTX."
        ),
        "summary_hi": (
            "लागत अनुमान में RECAP (HAM) और RECAP (EPC) अलग शीट होती हैं। शुद्ध Civil Cost, GST, Utility Shifting, LA व कुल परियोजना लागत "
            "(HAM/EPC TPC) की तुलना PATSC PPT और DPR से केवल समान श्रेणी में ही की जानी चाहिए।"
        ),
        "mvp_check_status": "automated",
        "source_type": "curated_summary",
    },
    {
        "entry_id": "PLATFORM-WORKFLOW-3TIER",
        "body": "Platform",
        "standard_id": "PathPraman Platform",
        "standard_title": "AI-Assisted Highway DPR Review Platform — 3-Tier Officer Workflow & Help",
        "edition": "v2",
        "clause_ref": "Tier 1 / Tier 2 / Tier 3 Human-in-the-Loop",
        "domain": "Platform Guide",
        "topic": "How This Platform Works, Review Tiers, HITL Decisions & No Auto-Approval",
        "keywords": ["how it works", "tier 1", "tier 2", "tier 3", "edit_digit", "confirm", "dismiss", "approval", "upload", "zip", "offline", "chatbot"],
        "key_values": {
            "severities": ["critical", "major", "minor", "advisory"],
            "officer_decisions": ["confirm", "dismiss", "edit_digit", "needs_info"],
            "supported_uploads": [".pdf", ".xlsx", ".pptx", ".kmz", ".kml", ".tif", ".tiff", ".zip"],
        },
        "summary_en": (
            "This offline platform assists NHAI officers in 3 tiers without replacing engineering judgement or auto-approving DPRs: "
            "Tier 1 runs deterministic SQL/Excel/KMZ/Schedule comparisons; Tier 2 runs RapidOCR, Docling, and local Qwen2.5-VL "
            "with cropped PNG proof images and edit_digit revalidation; Tier 3 preserves human-only checklists (Hydrology, Sanctuary, Non-SOR). "
            "Every finding cites exact file + page/sheet/cell/slide locators and exports to reviewed JSON + PDF."
        ),
        "summary_hi": (
            "यह ऑफलाइन प्लेटफॉर्म NHAI अधिकारी की सहायता हेतु 3 स्तरों पर काम करता है (स्वतः स्वीकृति नहीं देता): "
            "Tier 1 निश्चित गणना/क्रॉस-चेक, Tier 2 OCR/VLM दृश्य जांच व edit_digit पुनः सत्यापन, और Tier 3 केवल अधिकारी निर्णय सूची।"
        ),
        "mvp_check_status": "automated",
        "source_type": "curated_summary",
    },
)


def list_standards_kb(
    *,
    body: str | None = None,
    domain: str | None = None,
) -> list[dict[str, Any]]:
    """Return curated standards KB entries filtered optionally by body or domain."""
    out: list[dict[str, Any]] = []
    body_low = body.strip().lower() if body else None
    domain_low = domain.strip().lower() if domain else None
    for item in STANDARDS_KB_ENTRIES:
        if body_low and item["body"].lower() != body_low:
            continue
        if domain_low and domain_low not in item["domain"].lower():
            continue
        out.append(dict(item))
    return out


def search_standards_kb(
    query: str,
    *,
    body: str | None = None,
    domain: str | None = None,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Score and rank curated IRC / MoRTH / NHAI / Platform KB entries locally."""
    if not isinstance(query, str) or not query.strip():
        return []
    k = max(1, min(int(top_k), 20))
    q_low = query.casefold().strip()
    tokens = [t for t in re.findall(r"[a-z0-9\.\-]+", q_low) if len(t) >= 2]
    candidates = list_standards_kb(body=body, domain=domain)
    scored: list[tuple[float, dict[str, Any]]] = []

    for entry in candidates:
        score = 0.0
        std_low = entry["standard_id"].lower()
        clause_low = entry["clause_ref"].lower()
        topic_low = entry["topic"].lower()
        title_low = entry["standard_title"].lower()
        summary_blob = f"{entry['summary_en']} {entry['summary_hi']}".lower()
        kw_list = [kw.lower() for kw in entry.get("keywords", [])]

        if std_low in q_low:
            score += 8.0
        if clause_low in q_low:
            score += 6.0
        for kw in kw_list:
            if kw in q_low:
                score += 4.5 if " " in kw else 3.0
        for tok in tokens:
            if tok in std_low or tok in clause_low:
                score += 2.5
            elif any(tok in kw for kw in kw_list):
                score += 2.0
            elif tok in topic_low or tok in title_low:
                score += 1.5
            elif tok in summary_blob:
                score += 0.75

        if score > 0:
            scored.append((score, entry))

    scored.sort(key=lambda pair: (-pair[0], pair[1]["entry_id"]))
    results: list[dict[str, Any]] = []
    for score, entry in scored[:k]:
        item = dict(entry)
        item["relevance_score"] = round(score, 3)
        results.append(item)
    return results
