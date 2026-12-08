#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kg_core.py — 文献知识图谱内核（确定性，零模型调用）。

职责链：
    语料装载 → 句子切分 → 实体提及（6 类） → 提及归并成概念（别名/缩写/同名）
    → 概念装配成双层图（concept 层 + 每篇论文的 instance 层）
    → 关系抽取（类型 + 方向 + 适用条件 + 归因） → 逐字证据绑定 → 质控

设计约束（与赛题要求一一对应）：
    抽得准 —— 只认词表与句法边界内的真实提及，surface 必须能在段落文本里 index 到；
    连得对 —— 每个关系要有明确的、落在两侧实体之间的线索词，两侧实体必须同句；
    对得齐 —— 缩写/大小写/单复数在篇内合并，跨篇只合并到 concept 层，instance 永远隔离；
    回得去 —— 每条证据存 quote + char_start/char_end + JATS 段落 id，quote 必须逐字相等。

只用标准库。Python 3.8+。
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import unicodedata

VERSION = "1.0.0"

# ---------------------------------------------------------------- 0. 词表

ENTITY_TYPES = ["researcher", "material", "method", "task", "metric", "conclusion"]
ENTITY_TYPE_ZH = {
    "researcher": "研究者",
    "material": "材料",
    "method": "方法",
    "task": "任务",
    "metric": "指标",
    "conclusion": "结论",
}

# 关系词表：domain/range 用于质控（KG006），symmetric 决定是否双向存一份
RELATION_VOCAB = {
    "uses": {"zh": "使用/采用", "domain": ["method", "material"], "range": ["material", "method"], "symmetric": False},
    "applied_to": {"zh": "作用于", "domain": ["method", "task"], "range": ["material", "task"], "symmetric": False},
    "measures": {"zh": "测量", "domain": ["method"], "range": ["metric"], "symmetric": False},
    "improves": {"zh": "提升", "domain": ["material", "method", "metric"], "range": ["metric"], "symmetric": False},
    "reduces": {"zh": "降低", "domain": ["material", "method", "metric"], "range": ["metric"], "symmetric": False},
    "outperforms": {"zh": "优于", "domain": ["material", "method"], "range": ["material", "method"], "symmetric": False},
    "compares_with": {"zh": "与…比较", "domain": ["*"], "range": ["*"], "symmetric": True},
    "has_value": {"zh": "有测量值", "domain": ["material", "method", "metric"], "range": ["metric"], "symmetric": False},
    "part_of": {"zh": "属于组成", "domain": ["material"], "range": ["material"], "symmetric": False},
    "reports": {"zh": "报告", "domain": ["researcher"], "range": ["conclusion"], "symmetric": False},
    "supports": {"zh": "支持", "domain": ["conclusion"], "range": ["conclusion"], "symmetric": False},
    "contradicts": {"zh": "矛盾", "domain": ["conclusion"], "range": ["conclusion"], "symmetric": False},
    "instance_of": {"zh": "是…的实例", "domain": ["*"], "range": ["*"], "symmetric": False},
    "aligned_with": {"zh": "概念对齐", "domain": ["*"], "range": ["*"], "symmetric": True},
    "distinct_from": {"zh": "判为不同对象", "domain": ["*"], "range": ["*"], "symmetric": True},
}

# 头词表：(词序列, 类型, 规范键)。长匹配优先。
_HEAD_RAW = [
    # ---- metric（指标）----
    ("transfection potency", "metric"), ("transfection efficiency", "metric"),
    ("transfection properties", "metric"), ("encapsulation efficiency", "metric"),
    ("mrna copy number", "metric"), ("copy number per lnp", "metric"),
    ("mrna loading", "metric"), ("median fluorescence intensity", "metric"),
    ("fluorescence intensity", "metric"), ("particle size", "metric"),
    ("endosomal escape efficiency", "metric"), ("delivery efficiency", "metric"),
    ("protein expression", "metric"), ("antibody titer", "metric"),
    ("polydispersity index", "metric"), ("cell viability", "metric"),
    ("molar ratio", "metric"), ("zeta potential", "metric"), ("half-life", "metric"),
    ("pka", "metric"), ("pdi", "metric"), ("potency", "metric"), ("efficiency", "metric"),
    ("expression", "metric"), ("loading", "metric"), ("reactogenicity", "metric"),
    ("immunogenicity", "metric"), ("stability", "metric"), ("purity", "metric"),
    ("yield", "metric"), ("titer", "metric"), ("diameter", "metric"), ("radius", "metric"),
    ("size", "metric"), ("homogeneity", "metric"), ("toxicity", "metric"),
    # ---- method（方法）----
    ("two-step buffer exchange", "method"), ("one-step buffer exchange", "method"),
    ("buffer exchange", "method"), ("dynamic light scattering", "method"),
    ("convex lens-induced confinement", "method"), ("flow cytometry", "method"),
    ("gel electrophoresis", "method"), ("mass spectrometry", "method"),
    ("library screening", "method"), ("machine learning", "method"),
    ("codon optimization", "method"), ("codon optimisation", "method"),
    ("sequence design", "method"), ("computational search", "method"),
    ("tangential flow filtration", "method"), ("t-junction mixer", "method"),
    ("t-tube mixing", "method"), ("microfluidic mixing", "method"),
    ("lipid exchange", "method"), ("lipid mixing", "method"),
    ("in vitro transcription", "method"), ("rt-qpcr", "method"), ("elisa", "method"),
    ("luciferase assay", "method"), ("cryo-em", "method"), ("cryo-em", "method"),
    ("dialysis", "method"), ("formulation", "method"), ("encapsulation", "method"),
    ("capping", "method"), ("purification", "method"), ("imaging", "method"),
    ("dls", "method"), ("tem", "method"), ("clic", "method"), ("hplc", "method"),
    ("transfections", "method"),
    # ---- task（任务）----
    ("in vivo delivery", "task"), ("ex vivo transfection", "task"),
    ("gene therapy", "task"), ("delivery", "task"), ("transfection", "task"),
    ("vaccination", "task"), ("immunization", "task"), ("targeting", "task"),
    ("protein replacement", "task"),
    # ---- material（材料）----
    ("lipid nanoparticle", "material"), ("ionizable lipid", "material"),
    ("ionisable lipid", "material"), ("helper lipid", "material"),
    ("peg-lipid", "material"), ("spike protein", "material"), ("empty lnp", "material"),
    ("mrna vaccine", "material"), ("vaccine", "material"),
    ("lipid", "material"), ("lipids", "material"), ("lnp", "material"), ("lnps", "material"),
    ("nanoparticle", "material"), ("nanoparticles", "material"),
    ("mrna", "material"), ("sarna", "material"), ("sirna", "material"),
    ("rna", "material"), ("dna", "material"), ("plasmid", "material"),
    ("cholesterol", "material"), ("dspc", "material"), ("popc", "material"),
    ("peg-dmg", "material"), ("peg", "material"), ("naoac", "material"),
    ("pbs", "material"), ("etoh", "material"), ("ethanol", "material"),
    ("buffer", "material"), ("liposome", "material"), ("liposomes", "material"),
    ("vesicle", "material"), ("vesicles", "material"), ("bleb", "material"),
    ("blebs", "material"), ("cargo", "material"), ("protein", "material"),
    ("antigen", "material"), ("platelet", "material"), ("platelets", "material"),
    ("cell", "material"), ("cells", "material"), ("fluorophore", "material"),
    ("cy5", "material"), ("dio", "material"), ("dii", "material"), ("gnp", "material"),
    ("gnps", "material"), ("mrna-lnp", "material"),
    ("clnp", "material"), ("elnp", "material"), ("normc3", "material"), ("ntx-001", "material"), ("galnac", "material"),
    ("lnp rna", "material"), ("mrna-lnp", "material"), ("peg-dmg", "material"),
]

HEAD_PHRASES = []
for _ph, _ty in _HEAD_RAW:
    _words = tuple(_ph.split())
    HEAD_PHRASES.append((_words, _ty, "-".join(_words)))
HEAD_PHRASES.sort(key=lambda x: -len(x[0]))

# 名词短语向左扩展时不可跨越的词
NP_STOP = set("""
the a an this that these those its their our his her my your
of in on at for with and or but nor to by from as than which who whom whose
was were is are be been being has have had do does did can could may might must
will would should we they it he she i you there here when while if because although
however thus also so such not no all both each every any some more most less least
using used use uses via into onto over under between among after before during per
resulted resulting results show showed shows shown found observed observed indicated
indicates suggest suggests suggested suggestes demonstrate demonstrates demonstrated
reported reports report based compared compare comparing induces inducing induced leading
led remains remain yielded yields give gives gave gave rise increase increased increasing
decrease decreased decreasing reduce reduced reducing observed
mm µm μm nm kda mm h min ml µl μl mg µg μg ng mm mol% v/v
through after before during without within across along against toward towards upon despite
near around plus versus vs per than
determined measured assessed analyzed analysed quantified detected characterized characterised
observed calculated estimated obtained prepared performed described compared reported shown seen
made taken given added mixed dialyzed dialysed formulated encapsulated incubated transfected
treated tested evaluated expressed encoded known used required allowed expected predicted
""".split())

SUPERIORITY_CUE = re.compile(
    r"\b(improve[sd]?|improving|enhance[sd]?|enhancing|increase[sd]?|increasing|greater|higher|"
    r"larger|more potent|more copies|more efficient|outperform[s]?|superior|better|boost(?:ed|s)?|"
    r"elevat(?:e|ed|es))\b", re.I)
INFERIORITY_CUE = re.compile(
    r"\b(reduc(?:e|ed|es|ing)|decreas(?:e|ed|es|ing)|lower(?:ed)?|smaller|less|fewer|worse|poorer|"
    r"diminish(?:ed)?|limit(?:ed|s)?)\b", re.I)
COMPARISON_CUE = re.compile(r"\b(compared (?:to|with)|than|versus|vs\.?|relative to)\b", re.I)
CITATION_RE = re.compile(r"\[\s*\d+(?:\s*[,\u2013-]\s*\d+)*\s*\]")
HEDGE_RE = re.compile(r"\b(likely|may|might|could|suggest(?:s|ed)?|appear(?:s|ed)?|potentially|"
                      r"presumably|probably|at least in part|it is possible|we propose)\b", re.I)
CLAIM_CUE = re.compile(
    r"\b(show(?:s|ed|n)?|indicat(?:e|es|ed|ing)|demonstrat(?:e|es|ed|ing)|suggest(?:s|ed)?|"
    r"conclud(?:e|es|ed)|find(?:s|ing)?|found|support(?:s|ed)?|reveal(?:s|ed)?|"
    r"consistent with|in agreement with|confirm(?:s|ed)?|establish(?:es|ed)?|"
    r"imply|implies|implied|report(?:s|ed)?|observ(?:e|es|ed)|we propose)\b", re.I)

CONDITION_PATTERNS = [
    ("ph", re.compile(r"\bpH\s?\d+(?:\.\d+)?", re.I)),
    ("concentration", re.compile(r"\b\d+(?:\.\d+)?\s?(?:mM|\u00b5M|\u03bcM|nM|M)\b")),
    ("percent", re.compile(r"\b\d+(?:\.\d+)?\s?%(\s?\(v/v\))?", re.I)),
    ("time", re.compile(r"\b\d+(?:\.\d+)?\s?(?:h|hours|min|minutes|days|weeks)\b", re.I)),
    ("temperature", re.compile(r"\b\d+\s?\u00b0C")),
    ("setting", re.compile(r"\b(in vitro|in vivo|ex vivo|in cellulo)\b", re.I)),
    ("model", re.compile(r"\b(mice|mouse|rats?|human donor|humans?|platelets|hela|hek293|"
                         r"primary cells|cells)\b", re.I)),
    ("dose", re.compile(r"\b\d+(?:\.\d+)?\s?(?:mg/kg|\u00b5g|\u03bcg|ng)\b", re.I)),
]

VALUE_RE = re.compile(
    r"(?:[\u223c~\u2248]?\s?)(\d+(?:[.,]\d+)?)\s?"
    r"(%|nm|\u00b5m|\u03bcm|mm|mM|\u00b5M|\u03bcM|nM|kDa|fold|copies|copy|mV|\u00b0C|mg|\u00b5g|\u03bcg|ng|mL|\u00b5L|\u03bcL)"
)

PRE_MODIFIER = set("""
improved increased enhanced higher lower reduced decreased smaller larger greater elevated
average mean total final initial substantially significantly markedly somewhat slightly
""".split())

COMPOSITION_SPLIT = re.compile(r"\s*/\s*")


def _now():
    import datetime as _dt
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha(text, n=10):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:n]


_ISE_EXCEPT = {"otherwise", "wise", "rise", "precise", "concise", "promise", "exercise",
               "revise", "comprise", "advise", "devise", "expertise", "premise", "surprise",
               "enterprise", "merchandise", "noise", "raise", "praise", "cruise"}


def _despelling(word):
    """英式/美式拼写归一：ionisable→ionizable、sulphate→sulfate 等，避免同一术语裂成两个概念。"""
    if word in _ISE_EXCEPT or len(word) < 6:
        return word
    if word.endswith("isation"):
        return word[:-7] + "ization"
    if word.endswith("ising"):
        return word[:-5] + "izing"
    if word.endswith("ised"):
        return word[:-4] + "ized"
    if word.endswith("ise"):
        return word[:-3] + "ize"
    if word.endswith("isers"):
        return word[:-5] + "izers"
    return word.replace("sulph", "sulf").replace("tumour", "tumor").replace("colour", "color")


def norm_surface(s):
    """大小写、连字符、空白归一。不做词干化，避免误合并。"""
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("\u2010", "-").replace("\u2011", "-").replace("\u2013", "-").replace("\u2019", "'")
    s = re.sub(r"\s+", " ", s).strip().lower()
    return " ".join(_despelling(w) for w in s.split(" "))


def singular(word):
    if len(word) <= 3:
        return word
    if word.endswith(("ss", "us", "is", "as", "ous")):
        return word
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("s"):
        return word[:-1]
    return word


def norm_key(s):
    """概念键：归一后逐词单数化。"""
    toks = [singular(t) for t in norm_surface(s).split(" ")]
    return " ".join(toks)


# ---------------------------------------------------------------- 1. 文本工具

_ABBR = ("e.g.", "i.e.", "et al.", "fig.", "figs.", "vs.", "cf.", "approx.", "no.",
         "ref.", "dr.", "inc.", "etc.", "resp.", "suppl.", "s1.", "s2.", "s3.")

TOKEN_RE = re.compile(r"[A-Za-z\u00b5\u03bc][A-Za-z0-9\u00b5\u03bc'\u2010\u2011\u2013\-]*(?:\.[A-Za-z0-9]+)*"
                      r"|\d+(?:[.,]\d+)?|[^\sA-Za-z0-9]")


def split_sentences(text):
    """返回 [(start, end, sentence)]，对 e.g./et al./Fig./小数/缩写做保护。"""
    out = []
    start = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in ".!?":
            low = text[max(0, i - 14):i + 1].lower().rstrip(",")
            if ch == "." and i + 1 < n and text[i - 1].isdigit() and text[i + 1].isdigit():
                i += 1
                continue
            if any(low.endswith(a) for a in _ABBR):
                i += 1
                continue
            j = i + 1
            while j < n and text[j] in " \t":
                j += 1
            if j >= n or text[j].isupper() or text[j].isdigit() or text[j] in "([\"'\u201c\u2018":
                out.append((start, i + 1))
                start = j
                i = j
                continue
        i += 1
    if start < n:
        out.append((start, n))
    res = []
    for s, e in out:
        chunk = text[s:e]
        if chunk.strip():
            res.append((s, e, chunk))
    return res


def tokenize(sent, base=0):
    toks = []
    for m in TOKEN_RE.finditer(sent):
        raw = m.group(0)
        kind = "num" if raw[0].isdigit() else ("word" if raw[0].isalpha() else "punct")
        toks.append({
            "t": raw, "s": base + m.start(), "e": base + m.end(), "kind": kind,
            "n": norm_surface(raw.rstrip(".")),
        })
    return toks


def _adjacent(a, b, text):
    """b 紧接 a（中间只有空白）。"""
    return text[a["e"]:b["s"]].strip() == ""


# ---------------------------------------------------------------- 2. 语料装载

def empty_corpus(corpus_id="single-source"):
    return {"corpus_id": corpus_id, "sources": [], "paragraphs": [], "task": "", "notes": []}


def _clean_paras(paras, source_id, source_meta):
    out = []
    for idx, p in enumerate(paras, start=1):
        text = p.get("text") or p.get("content") or p.get("body") or ""
        if not isinstance(text, str) or len(text.strip()) < 40:
            continue
        out.append({
            "source_id": source_id,
            "paragraph_id": p.get("paragraph_id") or p.get("id") or p.get("pid") or "p%04d" % idx,
            "id_origin": p.get("id_origin") or ("source" if (p.get("paragraph_id") or p.get("id")) else "generated"),
            "section": p.get("section") or p.get("section_path") or source_meta.get("default_section", "Body"),
            "text": text,
        })
    return out


def load_corpus(input_path):
    """装载语料。支持 4 种输入形态，返回 (corpus,缺失说明)。"""
    notes = []
    if os.path.isdir(input_path):
        files = os.listdir(input_path)
    else:
        files = [os.path.basename(input_path)]
        input_path = os.path.dirname(input_path) or "."

    def jread(name):
        for f in files:
            if f.lower() == name.lower():
                with open(os.path.join(input_path, f), encoding="utf-8") as fh:
                    return json.load(fh)
        return None

    manifest = jread("corpus-manifest.json")
    material = jread("material.json")
    prim = jread("primary-material.json")
    seco = jread("secondary-material.json")
    case = jread("case.json")

    corpus = empty_corpus()
    if case:
        corpus["case_id"] = case.get("case_id") or case.get("id")
        corpus["task"] = case.get("task") or case.get("task_md") or ""
        corpus["output_contract"] = case.get("output_contract") or {}
        corpus["raw_case"] = {k: v for k, v in case.items() if k not in ("task",)}

    src_meta = {}
    if manifest:
        corpus["corpus_id"] = manifest.get("corpus_id") or corpus.get("corpus_id")
        for s in manifest.get("sources") or []:
            src_meta[s.get("source_id")] = s

    # 优先用 分篇 *-material.json；否则用 material.json 的段落索引
    docs = []
    for doc in (prim, seco):
        if doc and doc.get("source_id"):
            docs.append(doc)
    if not docs and material:
        per = {}
        for p in material.get("paragraphs") or []:
            per.setdefault(p.get("source_id") or "s1", []).append(p)
        for sid, paras in per.items():
            docs.append({"source_id": sid, "paragraphs": paras})
    if not docs:
        # 退化：目录里的 JATS / 纯文本
        for f in sorted(files):
            low = f.lower()
            if low.endswith((".xml", ".nxml")):
                doc = parse_jats(os.path.join(input_path, f), f.split(".")[0])
                docs.append(doc)
                notes.append("从 %s 直接解析 JATS（无 corpus-manifest）" % f)
            elif low.endswith((".txt", ".md")) and low not in ("task.md", "submission.md", "readme.md"):
                with open(os.path.join(input_path, f), encoding="utf-8", errors="replace") as fh:
                    raw = fh.read()
                paras = [{"paragraph_id": "p%04d" % i, "section": "Body", "text": b.strip()}
                         for i, b in enumerate(re.split(r"\n\s*\n", raw), start=1) if len(b.strip()) >= 40]
                docs.append({"source_id": os.path.splitext(f)[0], "title": f, "paragraphs": paras})
                notes.append("从 %s 按空行切段（无 JATS 结构）" % f)
    if not docs:
        return None, ["未找到可用材料：既无 corpus-manifest.json / material.json，也无 JATS / 纯文本"]

    for i, doc in enumerate(docs):
        sid = doc.get("source_id") or "s%d" % (i + 1)
        meta = dict(src_meta.get(sid) or {})
        meta.setdefault("role", "primary" if i == 0 else "secondary")
        merged = {
            "source_id": sid,
            "doi": doc.get("doi") or meta.get("doi"),
            "title": doc.get("title") or meta.get("title") or sid,
            "authors": doc.get("authors") or meta.get("authors") or [],
            "journal": doc.get("journal") or meta.get("journal"),
            "year": doc.get("year") or meta.get("year"),
            "article_type": doc.get("article_type") or meta.get("article_type") or "unknown",
            "license": doc.get("license") or meta.get("license"),
            "license_url": doc.get("license_url") or meta.get("license_url"),
            "source_url": meta.get("source_url"),
            "source_sha256": doc.get("source_sha256") or meta.get("source_sha256"),
            "role": meta.get("role"),
            "paragraph_count": 0,
        }
        paras = _clean_paras(doc.get("paragraphs") or [], sid, merged)
        merged["paragraph_count"] = len(paras)
        corpus["sources"].append(merged)
        corpus["paragraphs"].extend(paras)

    corpus["notes"] = notes
    return corpus, notes


def parse_jats(path, source_id):
    """最小 JATS 解析：front-matter + body 段落（含 xref→[n]、公式→$...$ 线性化）。"""
    import xml.etree.ElementTree as ET

    def txt(el):
        return "".join(el.itertext()) if el is not None else ""

    def linearize(p_el):
        parts = []

        def walk(node):
            tag = node.tag
            if tag == "xref":
                inner = txt(node).strip()
                parts.append(inner if node.get("ref-type") == "bibr" else (inner or ""))
                return
            if tag in ("inline-formula", "disp-formula", "tex-math"):
                parts.append("$" + txt(node).strip() + "$")
                return
            if node.text:
                parts.append(node.text)
            for ch in node:
                walk(ch)
                if ch.tail:
                    parts.append(ch.tail)

        walk(p_el)
        s = "".join(parts).replace("\u00a0", " ")
        s = s.replace("[[", "[").replace("]]", "]")
        return re.sub(r"\s+", " ", s).strip()

    tree = ET.parse(path)
    root = tree.getroot()
    fm = root.find(".//front/article-meta")
    doi = None
    if fm is not None:
        for aid in fm.findall("article-id"):
            if aid.get("pub-id-type") == "doi":
                doi = txt(aid).strip()
    authors = []
    if fm is not None:
        for c in fm.findall(".//contrib-group/contrib"):
            sn = c.find(".//surname")
            if sn is not None:
                authors.append((txt(c.find(".//given-names")).strip() + " " + txt(sn).strip()).strip())
    paras = []
    n = 0

    def walk_sec(sec, path_parts):
        nonlocal n
        t = sec.find("title")
        tt = txt(t).strip() if t is not None else ""
        cur = path_parts + ([tt] if tt else [])
        for ch in sec:
            if ch.tag == "sec":
                walk_sec(ch, cur)
            elif ch.tag == "p":
                text = linearize(ch)
                if len(text) >= 40:
                    n += 1
                    paras.append({"paragraph_id": "p%04d" % n, "section": " / ".join(cur) or "Body",
                                  "text": text, "id_origin": "generated"})

    body = root.find(".//body")
    if body is not None:
        for ch in body:
            if ch.tag == "sec":
                walk_sec(ch, [])
            elif ch.tag == "p":
                text = linearize(ch)
                if len(text) >= 40:
                    n += 1
                    paras.append({"paragraph_id": "p%04d" % n, "section": "Body", "text": text,
                                  "id_origin": "generated"})
    return {
        "source_id": source_id,
        "doi": doi,
        "title": txt(root.find(".//front//article-title")).strip() or source_id,
        "authors": authors,
        "article_type": root.get("article-type") or "unknown",
        "journal": txt(root.find(".//journal-meta//journal-title")).strip(),
        "paragraphs": paras,
    }


# ---------------------------------------------------------------- 3. 实体抽取

def _match_heads(tokens):
    """在 token 序列上匹配头词，返回 [(i_start, i_end, type, canon)]，长匹配优先且不重叠。"""
    hits = []
    for words, ty, canon in HEAD_PHRASES:
        L = len(words)
        if L > len(tokens):
            continue
        for i in range(len(tokens) - L + 1):
            ok = True
            for k in range(L):
                tk = tokens[i + k]
                if tk["kind"] != "word" or tk["n"].rstrip(".") != words[k]:
                    ok = False
                    break
            if ok:
                hits.append((i, i + L, ty, canon, L))
    hits.sort(key=lambda h: (-(h[1] - h[0]), h[0]))
    chosen = []
    for h in hits:
        if all(h[1] <= c[0] or h[0] >= c[1] for c in chosen):
            chosen.append(h)
    return sorted(chosen)


def _extend_left(tokens, i, text):
    """向左吞并修饰语，最多 3 个 token，遇到停用词/标点/断句即停。"""
    k = i - 1
    steps = 0
    while k >= 0 and steps < 3:
        tk = tokens[k]
        if tk["kind"] != "word":
            break
        if tk["n"] in NP_STOP:
            break
        if not _adjacent(tk, tokens[k + 1], text):
            break
        k -= 1
        steps += 1
    return k + 1


def _definitions(text):
    """抽取篇内缩写定义：Full Form (ACR)。返回 {acr_norm: (full_surface, span)}。"""
    out = {}
    for m in re.finditer(r"([A-Z][A-Za-z0-9\-\u2010\u2011 ]{2,60}?)\s*\(([A-Za-z][A-Za-z0-9\-]{1,9}s?)\)", text):
        full, acr = m.group(1).strip(), m.group(2).strip()
        words = [w for w in re.split(r"[\s\-]+", full) if w]
        initials = "".join(w[0] for w in words if w[0].isalpha()).lower()
        a = re.sub(r"s$", "", acr).lower()
        if len(a) < 2 or len(a) > len(initials) + 2:
            continue
        if initials.startswith(a) or _is_subsequence(a, initials):
            out[norm_key(acr)] = full
    return out


def _is_subsequence(a, b):
    it = iter(b)
    return all(ch in it for ch in a)


def _trim_surface(s):
    s = s.strip(" ,.;:()[]\u201c\u201d\"'")
    s = re.sub(r"\s+", " ", s)
    return s


def extract_mentions(para, defs=None):
    """段落 → 实体提及列表（含 结论/研究者 两类非词表实体）。"""
    text = para["text"]
    sid = para["source_id"]
    pid = para["paragraph_id"]
    mentions = []
    defs = defs or {}

    for si, (s_start, s_end, sent) in enumerate(split_sentences(text)):
        toks = tokenize(sent, base=s_start)
        hits = _match_heads(toks)
        for i0, i1, ty, canon, _L in hits:
            ext = _extend_left(toks, i0, text)
            start = toks[ext]["s"]
            end = toks[i1 - 1]["e"]
            surface = _trim_surface(text[start:end])
            if ty in ("metric", "method") and len(surface.split()) > 1:
                words = surface.split()
                while len(words) > 1 and words[0].lower() in PRE_MODIFIER:
                    words.pop(0)
                trimmed = " ".join(words)
                if trimmed != surface:
                    start = end - len(trimmed)
                    surface = trimmed
            if len(surface) < 2:
                continue
            # 单一 stopword / 纯数字 丢弃
            if norm_surface(surface) in NP_STOP:
                continue
            mentions.append({
                "surface": surface, "type": ty, "canon": canon,
                "char_start": text.index(surface, start), "char_end": text.index(surface, start) + len(surface),
                "source_id": sid, "paragraph_id": pid, "section": para["section"],
                "sentence_index": si, "sentence": sent,
                "sentence_start": s_start, "sentence_end": s_end,
                "norm": norm_key(surface), "raw_norm": norm_surface(surface),
            })

        # 研究者：X et al.
        for m in re.finditer(r"\b([A-Z][a-z]{1,20})\s+et al\.", sent):
            surface = m.group(1) + " et al."
            mentions.append({
                "surface": surface, "type": "researcher", "canon": "researcher",
                "char_start": s_start + m.start(), "char_end": s_start + m.end(),
                "source_id": sid, "paragraph_id": pid, "section": para["section"],
                "sentence_index": si, "sentence": sent, "sentence_start": s_start,
                "sentence_end": s_end, "norm": norm_key(surface), "raw_norm": norm_surface(surface),
            })

        # 结论：含 claim 线索的句子
        if _is_claim_sentence(sent):
            cm = CLAIM_CUE.search(sent)
            if cm:
                cstart = s_start + cm.end()
                clause = re.sub(r"^\s*(that|which)\s+", "", sent[cm.end():])
                cut = len(clause)
                for pat in (r",", r";", r"\s+(?:whereas|while|but|which|indicating|suggesting|"
                                r"consistent|as compared|since|because)\s"):
                    mm = re.search(pat, clause)
                    if mm and mm.start() < cut:
                        cut = mm.start()
                clause = clause[:cut].strip(" ,;:")
                if len(clause) > 120:
                    clause = clause[:120].rsplit(" ", 1)[0] + "…"
                if len(clause) >= 20:
                    surface = _trim_surface(clause)
                    pos = text.find(surface, cstart)
                    if pos >= 0:
                        mentions.append({
                            "surface": surface, "type": "conclusion", "canon": "conclusion",
                            "char_start": pos, "char_end": pos + len(surface),
                            "source_id": sid, "paragraph_id": pid, "section": para["section"],
                            "sentence_index": si, "sentence": sent, "sentence_start": s_start,
                            "sentence_end": s_end, "norm": "conclusion:" + sha(surface, 8),
                            "raw_norm": norm_surface(surface),
                        })
    return mentions


def _is_claim_sentence(sent):
    low = sent.lower()
    if len(sent) < 60:
        return False
    if re.match(r"^\s*(this review|this section|section \d|figure \d|table \d|the remainder|"
                r"the following|here we|we next|we first|in this (study|review|paper))", low):
        return False
    if low.count("?") > 1:
        return False
    return bool(CLAIM_CUE.search(sent))


# ---------------------------------------------------------------- 4. 概念归一

class UnionFind:
    def __init__(self):
        self.p = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


def build_concepts(corpus):
    """两阶段归并：篇内（缩写↔全称 / 单复数 / 大小写）→ 跨篇（同一别名键且同类型）。

    返回 (concepts, merges, alias_to_cid)。alias_to_cid 把 (类型, 规范键) 映射到概念 id，
    节点装配和关系端点都靠它，保证「同一条提及只落进一个概念」。
    """
    by_key = {}
    defs_by_source = {}
    for para in corpus["paragraphs"]:
        sid = para["source_id"]
        defs = _definitions(para["text"])
        d = defs_by_source.setdefault(sid, {})
        d.update(defs)
        for m in extract_mentions(para, defs):
            if m["type"] == "conclusion":
                continue
            k = (sid, m["type"], m["norm"])
            slot = by_key.get(k)
            if slot is None:
                by_key[k] = {"surface_counts": {m["surface"]: 1}, "count": 1, "def_full": None}
            else:
                slot["surface_counts"][m["surface"]] = slot["surface_counts"].get(m["surface"], 0) + 1
                slot["count"] += 1

    keys = list(by_key)
    uf = UnionFind()
    for k in keys:
        uf.find(k)

    # 篇内：缩写 ↔ 全称（只在同一篇内成立，跨篇不传播）
    for sid, d in defs_by_source.items():
        for acr_norm, full in d.items():
            ks_a = [k for k in keys if k[0] == sid and k[2] == acr_norm]
            ks_f = [k for k in keys if k[0] == sid and k[2] == norm_key(full)]
            for a in ks_a:
                for b in ks_f:
                    uf.union(a, b)
                    by_key[a]["def_full"] = by_key[a]["def_full"] or full
                    by_key[b]["def_full"] = by_key[b]["def_full"] or full

    # 篇内：X 与 "X mRNA" 这类头部扩展视为同一对象（要求短名至少出现 2 次）
    EXTRA_OK = {"mrna", "rna"}
    for sid in {k[0] for k in keys}:
        ks = [k for k in keys if k[0] == sid]
        for a in ks:
            for b in ks:
                if a == b or a[1] != b[1] or not b[2].startswith(a[2] + " "):
                    continue
                extra = b[2][len(a[2]) + 1:].split(" ")
                if set(extra) <= EXTRA_OK and by_key[a]["count"] >= 2:
                    uf.union(a, b)
                    by_key[b]["def_full"] = by_key[b]["def_full"] or None

    # 跨篇：同一 (类型, 规范键) 视为同一概念（表面相同 + 类型相同才合并）
    by_type_norm = {}
    for k in keys:
        by_type_norm.setdefault((k[1], k[2]), []).append(k)
    for tn, ks in by_type_norm.items():
        for i in range(len(ks)):
            for j in range(i + 1, len(ks)):
                uf.union(ks[i], ks[j])

    groups = {}
    for k in keys:
        groups.setdefault(uf.find(k), []).append(k)

    concepts = []
    alias_to_cid = {}
    cid_seen = {}
    for root, ks in groups.items():
        ty = sorted({k[1] for k in ks})[0]
        counts = {}
        for k in ks:
            for s, c in by_key[k]["surface_counts"].items():
                counts[s] = counts.get(s, 0) + c
        fulls = [by_key[k]["def_full"] for k in ks if by_key[k]["def_full"]]
        cands = list(counts)
        if fulls:
            long_full = max(fulls, key=lambda s: len(s.split()))
            if len(long_full.split()) >= 2:
                cands = cands + [long_full]
        canon = max(cands, key=lambda s: (len(s.split()),
                                         0 if s.lower().endswith("s") and len(s) > 3 else 1,
                                         counts.get(s, 0), -len(s)))
        cid = "c-" + sha("%s|%s" % (ty, norm_key(canon)), 10)
        if cid in cid_seen:
            cid = "c-" + sha("%s|%s|%s" % (ty, norm_key(canon), len(cid_seen)), 10)
        cid_seen[cid] = True
        for k in ks:
            alias_to_cid[(k[1], k[2])] = cid
        concepts.append({
            "concept_id": cid, "type": ty, "canonical_name": canon,
            "norm": norm_key(canon),
            "aliases": sorted({s for s in counts} | ({max(fulls, key=lambda s: len(s.split()))} if fulls else set())),
            "sources": sorted({k[0] for k in ks}),
            "mention_count": sum(by_key[k]["count"] for k in ks),
            "variants": counts,
            "align_status": "merged" if len({k[0] for k in ks}) > 1 else "single_source",
        })
    concepts.sort(key=lambda c: (c["type"], -c["mention_count"], c["canonical_name"]))

    # ---- 对齐记录：合并 / 同名异物 / 疑似但保留独立
    merges = []
    for (ty, norm), ks in by_type_norm.items():
        sids = sorted({k[0] for k in ks})
        if len(sids) < 2:
            continue
        a, b = ks[0], ks[1]
        merges.append({
            "concept_id": alias_to_cid[(ty, norm)],
            "surfaces": sorted({s for k in ks for s in by_key[k]["surface_counts"]})[:4],
            "sources": sids[:2], "types": [ty, ty], "decision": "merged",
            "rule": "cross_paper_same_alias_same_type",
            "rationale": ("两篇论文都出现「%s」（同为%s）且规范键完全一致 %r；"
                          "只在概念层合并，两篇各自的实例节点仍分开，不共用样品/条件。"
                          % (norm, ENTITY_TYPE_ZH.get(ty, ty), norm))
                         + ("同名指标在两篇的测量体系与样品不同，只做概念对齐，数值不可直接比较。"
                            if ty == "metric" else ""),
        })
    # 同名异物：同一规范键落在不同类型
    by_norm = {}
    for k in keys:
        by_norm.setdefault(k[2], set()).add(k[1])
    for norm, tys in by_norm.items():
        if len(tys) > 1:
            ids = [alias_to_cid[(t, norm)] for t in tys]
            merges.append({
                "pair": ids, "surfaces": [norm], "sources": sorted({k[0] for k in keys if k[2] == norm}),
                "types": sorted(tys), "decision": "distinct", "rule": "same_surface_different_type",
                "rationale": "同一表面「%s」被抽成不同类型（%s），判为同名异物，禁止合并。"
                             % (norm, "/".join(ENTITY_TYPE_ZH.get(t, t) for t in sorted(tys))),
            })
    # 疑似同一概念但证据不足：只登记，不合并
    by_source_canon = {}
    for c in concepts:
        for s in c["sources"]:
            by_source_canon.setdefault(c["type"], {}).setdefault(s, []).append(c)
    checked = 0
    for ty, per_src in by_source_canon.items():
        srcs = sorted(per_src)
        for i in range(len(srcs)):
            for j in range(i + 1, len(srcs)):
                for ca in per_src[srcs[i]]:
                    for cb in per_src[srcs[j]]:
                        if ca["concept_id"] == cb["concept_id"] or checked > 400:
                            continue
                        checked += 1
                        r = difflib.SequenceMatcher(None, ca["norm"], cb["norm"]).ratio()
                        if r >= 0.9:
                            merges.append({
                                "pair": [ca["concept_id"], cb["concept_id"]],
                                "surfaces": [ca["canonical_name"], cb["canonical_name"]],
                                "sources": [srcs[i], srcs[j]], "types": [ty, ty],
                                "decision": "candidate", "rule": "surface_similarity_candidate",
                                "rationale": "表面相似度 %.2f，但两篇论文都没有给出可复核的同一性依据"
                                             "（无缩写定义、无共同别名），按保守策略保留为两个概念，"
                                             "留给人工或后续证据决定。" % r,
                            })
    return concepts, merges, alias_to_cid


def _definitions_for_source(corpus, sid):
    """缓存篇内缩写定义。"""
    cache = getattr(_definitions_for_source, "_cache", None)
    if cache is None:
        cache = {}
        _definitions_for_source._cache = cache
    if sid not in cache:
        defs = {}
        for para in corpus["paragraphs"]:
            if para["source_id"] == sid:
                defs.update(_definitions(para["text"]))
        cache[sid] = defs
    return cache[sid]


def _counts(items):
    out = {}
    for it in items:
        out[it] = out.get(it, 0) + 1
    return out


def _merge_row(a, b, decision, rule, rationale):
    return {
        "pair": [a["concept_id"], b["concept_id"]],
        "surfaces": [a["canonical_name"], b["canonical_name"]],
        "sources": [a["source_id"], b["source_id"]],
        "types": [a["type"], b["type"]],
        "decision": decision, "rule": rule, "rationale": rationale,
    }


# ---------------------------------------------------------------- 5. 关系抽取

def _entities_in(mentions, sent_start, sent_end, types=None):
    out = [m for m in mentions if sent_start <= m["char_start"] < sent_end]
    if types:
        out = [m for m in out if m["type"] in types]
    return sorted(out, key=lambda m: m["char_start"])


def _nearest_left(ents, pos, types=None):
    cands = [e for e in ents if e["char_end"] <= pos and (not types or e["type"] in types)]
    return max(cands, key=lambda e: e["char_end"]) if cands else None


def _nearest_system(ents, pos, side, max_gap=160):
    """比较/使用类关系的主体优先取材料，其次方法；距离超限则不取。"""
    for ty in ("material", "method"):
        e = _nearest_left(ents, pos, (ty,)) if side == "left" else _nearest_right(ents, pos, (ty,))
        if e is None:
            continue
        gap = (pos - e["char_end"]) if side == "left" else (e["char_start"] - pos)
        if gap <= max_gap:
            return e
    return None


def _nearest_right(ents, pos, types=None):
    cands = [e for e in ents if e["char_start"] >= pos and (not types or e["type"] in types)]
    return min(cands, key=lambda e: e["char_start"]) if cands else None


_CLAUSE_SPLIT = re.compile(r";|\s+(?:but|while|whereas|so|because|although|which|thereby|"
                           r"indicating|suggesting|thus|hence)\s+", re.I)


def _clause_spans(sent):
    spans = []
    start = 0
    for m in _CLAUSE_SPLIT.finditer(sent):
        spans.append((start, m.start()))
        start = m.end()
    spans.append((start, len(sent)))
    return [(a, b) for a, b in spans if b > a]


def _same_clause(a, b, s_start, spans):
    """关系两端必须在同一个小句内，避免跨句/跨转折把两个无关实体连起来。"""
    pa = (a["char_start"] - s_start, a["char_end"] - s_start)
    pb = (b["char_start"] - s_start, b["char_end"] - s_start)
    for x, y in spans:
        if x <= pa[0] and pa[1] <= y and x <= pb[0] and pb[1] <= y:
            return True
    return False


def _conditions(sent):
    out = []
    for name, rx in CONDITION_PATTERNS:
        for m in rx.finditer(sent):
            v = m.group(0).strip()
            if v.lower() not in [o["value"].lower() for o in out]:
                out.append({"kind": name, "value": v})
    return out[:6]


def _attribute_of(sent, marker_pos):
    low = sent[:marker_pos].lower()
    tail = low[-160:]
    if re.search(r"(copy|copies)\s*(number)?", tail):
        return "mRNA copy number"
    if re.search(r"(nm|diameter|radius|size|larger|smaller)", tail):
        return "particle size"
    if re.search(r"(potenc|transfect)", tail):
        return "transfection potency"
    if "loading" in tail:
        return "mRNA loading"
    if re.search(r"(expression|protein)", tail):
        return "protein expression"
    if "%" in tail or "loading" in tail:
        return "loading"
    return "unspecified attribute"


def _direction(sent, pos):
    window = sent[max(0, pos - 160):pos + 60]
    sup = SUPERIORITY_CUE.search(window)
    inf = INFERIORITY_CUE.search(window)
    if sup and (not inf or sup.start() > inf.start()):
        return "increase"
    if inf:
        return "decrease"
    return "unchanged"


DEBUG_REJECTS = None


def extract_relations(para, mentions, source_meta):
    """段落 → 关系候选。每个关系都要两侧实体同句 + 明确线索词 + 距离上限。"""
    text = para["text"]
    sid = para["source_id"]
    pid = para["paragraph_id"]
    rels = []
    undetermined = []
    prev_conclusion = None      # (mention, sentence_index)

    sentences = split_sentences(text)
    for si, (s_start, s_end, sent) in enumerate(sentences):
        ents = _entities_in(mentions, s_start, s_end)
        clauses = _clause_spans(sent)
        conds = _conditions(sent)
        attr = _attribution(sent, para, source_meta)
        conclusion = next((e for e in ents if e["type"] == "conclusion"), None)

        def add(rtype, subj, obj, cue, extra=None):
            if subj is None or obj is None:
                if DEBUG_REJECTS is not None:
                    DEBUG_REJECTS.append({"type": rtype, "cue": cue, "sent": sent[:160],
                                          "why": "endpoint missing",
                                          "subj": (subj or {}).get("surface"),
                                          "obj": (obj or {}).get("surface")})
                return
            if subj["char_start"] == obj["char_start"]:
                return
            row = {
                "type": rtype, "subject": subj, "object": obj, "cue": cue,
                "conditions": conds, "assertion": dict(attr),
                "source_id": sid, "paragraph_id": pid, "section": para["section"],
                "sentence_index": si, "sentence": sent,
                "sentence_start": s_start, "sentence_end": s_end,
            }
            if extra:
                row.update(extra)
            rels.append(row)

        # A. 被动式：Y was improved by X
        for m in re.finditer(r"\b(improve[sd]?|increase[sd]?|enhance[sd]?|reduc(?:e|ed)|"
                             r"decreas(?:e|ed)|lower(?:ed)?)\s+(?:\w+\s+){0,3}by\s+", sent, re.I):
            met = _nearest_left(ents, s_start + m.start(), ("metric",))
            meth = _nearest_right(ents, s_start + m.end(), ("material", "method"))
            if met and meth and (m.end() - met["char_end"]) < 120 and _same_clause(met, meth, s_start, clauses):
                rtype = "improves" if re.match(r"(improv|increas|enhanc)", m.group(1), re.I) else "reduces"
                add(rtype, meth, met, "passive:" + m.group(1))

        # B. 主动式：X improves / reduces Y（X 可为材料、方法或另一个指标）
        for m in re.finditer(r"\b(improve[sd]?|improving|enhance[sd]?|enhancing|increase[sd]?|"
                             r"increasing|boost(?:ed|s)?|reduc(?:e|ed|es|ing)|decreas(?:e|ed|es|ing)|"
                             r"lower(?:ed)?|diminish(?:ed)?)\b", sent, re.I):
            rtype = "improves" if re.match(r"(improv|enhanc|increas|boost)", m.group(0), re.I) else "reduces"
            pos = s_start + m.start()
            obj = _nearest_right(ents, s_start + m.end(), ("metric",))
            if obj is not None and (obj["char_start"] - pos) > 70:
                obj = None
            if obj is None:
                obj = _nearest_left(ents, pos, ("metric",))
                if obj is not None and (pos - obj["char_end"]) > 70:
                    obj = None
            subj = _nearest_left(ents, obj["char_start"] if obj else pos,
                                 ("material", "method", "metric"))
            if subj and obj and (pos - subj["char_end"]) < 90 and _same_clause(subj, obj, s_start, clauses):
                add(rtype, subj, obj, m.group(0))

        # C. 比较式：compares_with / outperforms
        for m in COMPARISON_CUE.finditer(sent):
            left = _nearest_system(ents, s_start + m.start(), "left", 140)
            right = _nearest_system(ents, s_start + m.end(), "right", 140)
            if not left or not right:
                continue
            if (right["char_start"] - left["char_end"]) > 140:
                continue
            gap = sent[left["char_end"] - s_start:right["char_start"] - s_start]
            if re.search(r"[,;:]", gap):        # 跨小句的 than 多半不是同一比较
                continue
            if re.search(r"\brather\s+$", sent[max(0, m.start() - 10):m.start()], re.I):
                continue
            if not _same_clause(left, right, s_start, clauses):
                continue
            d = _direction(sent, m.start())
            a = _attribute_of(sent, m.start())
            if d == "unchanged":
                add("compares_with", left, right, m.group(0),
                    {"attributes": {"attribute": a, "direction": d}})
                continue
            perf = a in ("transfection potency", "protein expression",
                         "mRNA copy number", "mRNA loading")
            if perf:
                if d == "increase":
                    add("outperforms", left, right, m.group(0),
                        {"attributes": {"attribute": a, "direction": d}})
                else:
                    add("outperforms", right, left, m.group(0),
                        {"attributes": {"attribute": a, "direction": "increase"},
                         "note": "原文为降向表述，方向按「谁更好」翻正"})
            else:
                add("compares_with", left, right, m.group(0),
                    {"attributes": {"attribute": a, "direction": d}})

        # D. uses：方法/材料 → 材料/方法
        for m in re.finditer(r"\b(using|used|employ(?:s|ed|ing)?|formulated (?:with|using|in)|"
                             r"consisting of|consisted of|contain(?:s|ed|ing)|based on|via)\b", sent, re.I):
            subj = _nearest_system(ents, s_start + m.start(), "left", 90)
            obj = _nearest_system(ents, s_start + m.end(), "right", 90)
            if subj and obj and (obj["char_start"] - m.end()) < 70 and _same_clause(subj, obj, s_start, clauses):
                add("uses", subj, obj, m.group(0))

        # E. measures：metric … was measured/determined (by|using|through) method
        for m in re.finditer(r"\b(measur(?:e|ed|es|ing)|quantif(?:y|ied|ies)|determin(?:e|ed|es)|"
                             r"assess(?:ed|es)?|analy[sz](?:e|ed|es)|detect(?:ed|s)?|"
                             r"characteri[sz](?:e|ed|es))\b", sent, re.I):
            pm = re.match(r"[\s\w]{0,14}?\b(by|using|with|through|via)\b", sent[m.end():m.end() + 26], re.I)
            if not pm:
                continue
            ppos = s_start + m.end() + pm.end()
            meth = _nearest_right(ents, ppos, ("method",))
            met = _nearest_left(ents, s_start + m.start(), ("metric",))
            if meth and met and (meth["char_start"] - ppos) < 60 and _same_clause(meth, met, s_start, clauses):
                add("measures", meth, met, "%s %s" % (m.group(0), pm.group(1)))

        # F. applied_to：任务 → 材料
        for m in re.finditer(r"\b(transfection|delivery|vaccination|immunization|targeting)\s+"
                             r"(?:of|to|into|in)\s+", sent, re.I):
            task = _nearest_left(ents, s_start + m.start() + 1, ("task",))
            obj = _nearest_right(ents, s_start + m.end(), ("material",))
            if task and obj and (obj["char_start"] - m.end()) < 40 and _same_clause(task, obj, s_start, clauses):
                add("applied_to", task, obj, m.group(0).strip())

        # G. part_of：组成式 "A/B/C/D (…mol%)"
        for run in _composition_runs(sent, ents, s_start):
            parent = {
                "surface": " / ".join(r["surface"] for r in run),
                "type": "material", "canon": "composition",
                "char_start": run[0]["char_start"], "char_end": run[-1]["char_end"],
                "source_id": sid, "paragraph_id": pid, "section": para["section"],
                "sentence_index": si, "sentence": sent, "sentence_start": s_start,
                "sentence_end": s_end, "synthetic": True,
                "norm": "composition:" + sha("|".join(r["surface"] for r in run), 8),
                "raw_norm": norm_surface(" / ".join(r["surface"] for r in run)),
            }
            for r in run:
                add("part_of", r, parent, "composition-slash")

        # G1. 组成关系：容器 contains / consists of 成员
        for m in re.finditer(r"\b(contains?|contained|comprises?|composed of|consists? of|"
                             r"consisting of|is made (?:up )?of)\b", sent, re.I):
            container = _nearest_left(ents, s_start + m.start(), ("material",))
            if not container:
                continue
            members = [e for e in ents if e["char_start"] >= s_start + m.end()
                       and e["type"] == "material"
                       and _same_clause(container, e, s_start, clauses)]
            for mem in members[:4]:
                if mem["char_start"] != container["char_start"]:
                    add("part_of", mem, container, m.group(0))

        # G2. 数值断言：材料/方法 has_value 指标（数值与指标同小句、距离受限）
        for vm in VALUE_RE.finditer(sent):
            vpos = s_start + vm.start()
            met = _nearest_left(ents, vpos, ("metric",))
            if met is None or (vpos - met["char_end"]) > 25:
                met = _nearest_right(ents, s_start + vm.end(), ("metric",))
                if met is None or (met["char_start"] - (s_start + vm.end())) > 25:
                    continue
            mat = _nearest_system(ents, met["char_start"], "left", 100)
            if mat is None:
                mat = _nearest_system(ents, met["char_end"], "right", 100)
                if mat is None:
                    continue
            if not _same_clause(mat, met, s_start, clauses):
                continue
            add("has_value", mat, met, vm.group(0).strip(),
                {"attributes": {"value": vm.group(1), "unit": vm.group(2)}})

        # H. reports：X et al. → 结论
        for m in re.finditer(r"\b([A-Z][a-z]{1,20})\s+et al\.\s+"
                             r"(?:reported|showed|found|demonstrated|observed|described)", sent):
            res = next((e for e in ents if e["type"] == "researcher"), None)
            if res and conclusion:
                add("reports", res, conclusion, m.group(0))

        # I. supports / contradicts：相邻句的结论对结论
        if conclusion:
            if prev_conclusion and (si - prev_conclusion[1]) <= 2:
                if re.search(r"\b(consistent with|in agreement with|support(?:s|ed)?|"
                             r"corroborat\w*|in line with)\b", sent, re.I):
                    add("supports", conclusion, prev_conclusion[0], "consistency-cue")
                elif re.search(r"\b(in contrast|by contrast|contradict\w*|conflict\w*|"
                               r"disagree\w*|unlike|whereas)\b", sent, re.I):
                    add("contradicts", conclusion, prev_conclusion[0], "contrast-cue")
            prev_conclusion = (conclusion, si)

        # J. 记未定：比较线索只落到一侧
        for m in COMPARISON_CUE.finditer(sent):
            left = _nearest_left(ents, s_start + m.start(), ("material", "method"))
            right = _nearest_right(ents, s_start + m.end(), ("material", "method"))
            if bool(left) != bool(right):
                undetermined.append({
                    "kind": "relation_endpoint_unresolved",
                    "reason": "比较线索两侧只有一侧能落到词表实体，另一侧不在词表内",
                    "cue": m.group(0), "sentence": sent,
                    "resolved_side": (left or right)["surface"],
                    "source_id": sid, "paragraph_id": pid, "sentence_index": si,
                })

    return rels, undetermined


def _composition_runs(sent, ents, s_start):
    """同一句里被 "/" 连接的 >=2 个 material 实体，视为一个组成式。"""
    runs = []
    cur = []
    for e in ents:
        if e["type"] not in ("material",):
            continue
        if cur:
            gap = sent[cur[-1]["char_end"] - s_start:e["char_start"] - s_start]
            if re.fullmatch(r"\s*/\s*", gap or ""):
                cur.append(e)
                continue
        if len(cur) >= 2:
            runs.append(cur)
        cur = [e]
    if len(cur) >= 2:
        runs.append(cur)
    return runs


def _attribution(sent, para, source_meta):
    """谁在断言：作者自述 / 作者综述 / 转述他人。"""
    cites = CITATION_RE.findall(sent)
    atype = (source_meta or {}).get("article_type") or "unknown"
    section = (para.get("section") or "").lower()
    hedged = bool(HEDGE_RE.search(sent))
    first_person = bool(re.search(r"\b(we|our)\b", sent, re.I))
    if cites:
        return {"owner": "cited-reference", "citation": cites,
                "attribution": "reported",
                "basis": "句内有引用标记 %s，按他人转述对待" % ",".join(cites),
                "hedged": hedged, "strength": round(0.45 * (0.85 if hedged else 1.0), 2)}
    if "review" in atype:
        return {"owner": "this-review", "attribution": "author_synthesis",
                "basis": "综述正文且无引用标记，按作者综合判断对待",
                "hedged": hedged, "strength": round(0.6 * (0.85 if hedged else 1.0), 2)}
    if first_person or "result" in section:
        return {"owner": "this-paper", "attribution": "author_own",
                "basis": "研究论文正文/结果段且无引用标记，按作者自述结果对待",
                "hedged": hedged, "strength": round(0.9 * (0.85 if hedged else 1.0), 2)}
    return {"owner": "this-paper", "attribution": "author_synthesis",
            "basis": "研究论文非结果段、无引用标记，按作者判断对待",
            "hedged": hedged, "strength": round(0.6 * (0.85 if hedged else 1.0), 2)}


def _metric_values(para, mentions):
    """给指标提及配数值：同句最近的一个 number+unit。"""
    text = para["text"]
    out = {}
    for m in mentions:
        if m["type"] != "metric":
            continue
        window = text[max(0, m["char_start"] - 120):min(len(text), m["char_end"] + 120)]
        vals = []
        for vm in VALUE_RE.finditer(window):
            vals.append({"value": vm.group(1), "unit": vm.group(2), "quote": window.strip()[:200]})
            if len(vals) >= 2:
                break
        if vals:
            out[m["char_start"]] = vals
    return out


# ---------------------------------------------------------------- 6. 图装配

def build_graph(corpus, prev_graph=None):
    sources = {s["source_id"]: s for s in corpus["sources"]}
    concepts, merges, alias_to_cid = build_concepts(corpus)
    concept_list = concepts

    # instance 层：每个 (source, concept) 一个节点
    prev_index = {}
    if prev_graph:
        for n in prev_graph.get("nodes") or []:
            prev_index[(n.get("source_id"), n.get("concept_id"))] = n["node_id"]

    nodes = []
    node_by_key = {}
    all_mentions = {}
    for para in corpus["paragraphs"]:
        sid = para["source_id"]
        defs = _definitions(para["text"])
        ms = extract_mentions(para, defs)
        all_mentions[(sid, para["paragraph_id"])] = ms
        vals = _metric_values(para, ms)
        for m in ms:
            if m["type"] == "conclusion":
                nid = "n-" + sha("conclusion|%s|%s" % (sid, m["norm"]), 10)
                if nid in [n["node_id"] for n in nodes]:
                    continue
                nodes.append({
                    "node_id": nid, "concept_id": None, "type": "conclusion",
                    "label": m["surface"], "source_id": sid,
                    "paragraph_id": m["paragraph_id"], "section": m["section"],
                    "attributes": {"polarity": _polarity(m["surface"])},
                    "evidence": [_evidence(para, m)],
                })
                continue
            key = (sid, alias_to_cid.get((m["type"], m["norm"])) or ("raw:" + m["norm"]))
            if key in node_by_key:
                nd = node_by_key[key]
                if len(nd["evidence"]) < 3 and not any(e["char_start"] == m["char_start"] for e in nd["evidence"]):
                    nd["evidence"].append(_evidence(para, m))
                nd["attributes"].setdefault("surfaces", [])
                if m["surface"] not in nd["attributes"]["surfaces"]:
                    nd["attributes"]["surfaces"].append(m["surface"])
                if m["char_start"] in vals:
                    nd["attributes"].setdefault("values", []).extend(vals[m["char_start"]][:1])
                continue
            nid = prev_index.get(key) or ("n-" + sha("%s|%s" % (sid, key[1]), 10))
            nd = {
                "node_id": nid, "concept_id": key[1] if key[1].startswith("c-") else None,
                "type": m["type"], "label": m["surface"], "source_id": sid,
                "paragraph_id": m["paragraph_id"], "section": m["section"],
                "attributes": {"surfaces": [m["surface"]],
                               "values": vals.get(m["char_start"], [])[:1]},
                "evidence": [_evidence(para, m)],
            }
            nodes.append(nd)
            node_by_key[key] = nd

    # 关系：entity mention → node_id
    def node_of(m):
        if m.get("synthetic"):
            return node_by_key.get((m["source_id"], m["norm"]), {}).get("node_id")
        key = (m["source_id"], alias_to_cid.get((m["type"], m["norm"])) or ("raw:" + m["norm"]))
        nd = node_by_key.get(key)
        if nd:
            return nd["node_id"]
        if m["type"] == "conclusion":
            return "n-" + sha("conclusion|%s|%s" % (m["source_id"], m["norm"]), 10)
        return None

    edges = []
    undetermined = []
    edge_seen = {}
    for para in corpus["paragraphs"]:
        sid = para["source_id"]
        ms = all_mentions[(sid, para["paragraph_id"])]
        rels, und = extract_relations(para, ms, sources.get(sid))
        undetermined.extend(und)
        for r in rels:
            sub, obj = node_of(r["subject"]), node_of(r["object"])
            if not sub or not obj or sub == obj:
                continue
            extra_key = ""
            if r["type"] == "has_value":
                extra_key = "|%s%s" % ((r.get("attributes") or {}).get("value"),
                                       (r.get("attributes") or {}).get("unit"))
            eid = "e-" + sha("%s|%s|%s|%s%s" % (r["type"], sub, obj, sid, extra_key), 10)
            ev = _sentence_evidence(para, r["sentence"], r["sentence_start"], r["subject"])
            if eid in edge_seen:
                e = edge_seen[eid]
                if len(e["evidence"]) < 3:
                    e["evidence"].append(ev)
                continue
            e = {
                "edge_id": eid, "type": r["type"],
                "subject": sub, "object": obj,
                "direction": "subject->object",
                "attributes": r.get("attributes") or {},
                "conditions": r["conditions"],
                "assertion": r["assertion"],
                "cue": r["cue"],
                "source_id": sid, "paragraph_id": r["paragraph_id"],
                "evidence": [ev],
            }
            if r.get("note"):
                e["note"] = r["note"]
            if RELATION_VOCAB.get(r["type"], {}).get("symmetric"):
                e["symmetric"] = True
            edges.append(e)
            edge_seen[eid] = e

    # 结构边：instance → concept
    for nd in nodes:
        if nd["concept_id"]:
            edges.append({
                "edge_id": "e-" + sha("instance_of|%s|%s" % (nd["node_id"], nd["concept_id"]), 10),
                "type": "instance_of", "subject": nd["node_id"], "object": nd["concept_id"],
                "direction": "subject->object", "attributes": {}, "conditions": [],
                "assertion": {"owner": "graph-structural", "attribution": "structural",
                              "basis": "实例节点到概念节点的结构边", "hedged": False, "strength": 1.0},
                "cue": "instance_of", "source_id": nd["source_id"],
                "paragraph_id": nd["paragraph_id"], "evidence": [],
            })

    # 研究者节点（front-matter 署名）+ reports 边：第一作者 → 该篇每条结论
    existing = {n["node_id"] for n in nodes}
    concl_by_src = {}
    for n in nodes:
        if n["type"] == "conclusion":
            concl_by_src.setdefault(n["source_id"], []).append(n)
    for src in corpus["sources"]:
        authors = [a for a in (src.get("authors") or []) if a]
        if not authors:
            continue
        name = authors[0]
        nid = "n-" + sha("researcher|%s|%s" % (src["source_id"], name), 10)
        if nid not in existing:
            nodes.append({
                "node_id": nid, "concept_id": None, "type": "researcher",
                "label": name, "source_id": src["source_id"],
                "paragraph_id": None, "section": "front-matter",
                "attributes": {"role": "first_author", "author_count": len(authors),
                               "note": "署名取自 front-matter；本材料不含机构段落，故不推断单位"},
                "evidence": [{
                    "source_id": src["source_id"], "paragraph_id": None,
                    "char_start": None, "char_end": None,
                    "quote": "Author list: " + "; ".join(authors),
                    "locator": {"kind": "metadata", "field": "authors",
                                "section": "front-matter", "jats_paragraph_id": None},
                }],
            })
            existing.add(nid)
        for cn in concl_by_src.get(src["source_id"], []):
            edges.append({
                "edge_id": "e-" + sha("reports|%s|%s" % (nid, cn["node_id"]), 10),
                "type": "reports", "subject": nid, "object": cn["node_id"],
                "direction": "subject->object", "attributes": {"role": "first_author"},
                "conditions": [],
                "assertion": {"owner": "this-paper", "attribution": "author_own",
                              "basis": "断言句逐字证据 + front-matter 署名：第一作者对该结论负责",
                              "hedged": False, "strength": 0.85},
                "cue": "authorship", "source_id": src["source_id"],
                "paragraph_id": cn.get("paragraph_id"),
                "evidence": cn.get("evidence", [])[:1],
            })

    # 对齐边：概念合并 → 两篇实例节点之间的 aligned_with（不是「同一样品」）
    for mr in merges:
        if mr["decision"] == "merged" and mr.get("concept_id"):
            cid = mr["concept_id"]
            by_src = {}
            for n in nodes:
                if n.get("concept_id") == cid:
                    by_src.setdefault(n["source_id"], []).append(n)
            srcs = sorted(by_src)
            for i in range(len(srcs)):
                for j in range(i + 1, len(srcs)):
                    a = by_src[srcs[i]][0]
                    b = by_src[srcs[j]][0]
                    edges.append({
                        "edge_id": "e-" + sha("aligned_with|%s|%s" % (a["node_id"], b["node_id"]), 10),
                        "type": "aligned_with", "subject": a["node_id"], "object": b["node_id"],
                        "direction": "instance<->instance", "symmetric": True,
                        "attributes": {"level": "concept", "concept_id": cid,
                                       "sample_identity": False,
                                       "value_comparable": False,
                                       "rationale": mr["rationale"]},
                        "conditions": [],
                        "assertion": {"owner": "graph-structural", "attribution": "structural",
                                      "basis": "别名/表面同一 → 概念等价；不表示两篇用了同一样品",
                                      "hedged": False, "strength": 0.8},
                        "cue": "alias-overlap", "source_id": None,
                        "paragraph_id": None,
                        "evidence": (a["evidence"][:1] + b["evidence"][:1]),
                    })
        elif mr["decision"] == "distinct":
            a, b = mr["pair"]
            edges.append({
                "edge_id": "e-" + sha("distinct_from|%s|%s" % (a, b), 10),
                "type": "distinct_from", "subject": a, "object": b, "direction": "concept<->concept",
                "attributes": {"rule": mr["rule"], "rationale": mr["rationale"]},
                "conditions": [], "symmetric": True,
                "assertion": {"owner": "graph-structural", "attribution": "structural",
                              "basis": "同名异物判定（非原文断言）", "hedged": False, "strength": 0.8},
                "cue": "homonym-guard", "source_id": None, "paragraph_id": None, "evidence": [],
            })

    graph = {
        "graph_id": "kg-" + sha("%s|%s" % (corpus.get("corpus_id"), len(nodes)), 12),
        "skill_version": VERSION,
        "built_at": _now(),
        "corpus_id": corpus.get("corpus_id"),
        "case_id": corpus.get("case_id"),
        "task": (corpus.get("task") or "")[:2000],
        "sources": corpus["sources"],
        "concepts": concept_list,
        "nodes": nodes,
        "edges": edges,
        "merges": merges,
        "undetermined": undetermined,
        "stats": _stats(nodes, edges, concept_list, corpus),
    }
    graph["qc"] = quality_check(graph)
    return graph


def _polarity(surface):
    low = surface.lower()
    if re.search(r"\b(not|no|fail|unable|neither|nor|cannot)\b", low):
        return "negative"
    return "positive"


def _evidence(para, m):
    text = para["text"]
    quote = m["sentence"].strip()
    if len(quote) > 240:
        lo = max(0, m["char_start"] - m["sentence_start"] - 90)
        hi = min(len(quote), lo + 220)
        quote = quote[lo:hi]
    start = text.find(quote, max(0, m["char_start"] - 260))
    if start < 0:
        start = m["char_start"]
        quote = text[start:m["char_end"]]
    return {
        "source_id": para["source_id"],
        "paragraph_id": para["paragraph_id"],
        "char_start": start, "char_end": start + len(quote),
        "quote": quote,
        "locator": {"kind": "text", "section": para["section"],
                    "jats_paragraph_id": para["paragraph_id"],
                    "paragraph_id_origin": para.get("id_origin", "generated"),
                    "sentence_index": m["sentence_index"]},
    }


def _sentence_evidence(para, sentence, s_start, anchor):
    text = para["text"]
    quote = sentence.strip()
    start = text.find(quote, max(0, s_start - 3))
    if start < 0:
        start = anchor["char_start"]
        quote = text[start:anchor["char_end"]]
    return {
        "source_id": para["source_id"], "paragraph_id": para["paragraph_id"],
        "char_start": start, "char_end": start + len(quote), "quote": quote,
        "locator": {"kind": "text", "section": para["section"],
                    "jats_paragraph_id": para["paragraph_id"],
                    "paragraph_id_origin": para.get("id_origin", "generated")},
    }


def _stats(nodes, edges, concepts, corpus):
    by_type = {}
    for n in nodes:
        by_type[n["type"]] = by_type.get(n["type"], 0) + 1
    etype = {}
    for e in edges:
        etype[e["type"]] = etype.get(e["type"], 0) + 1
    attributed = {}
    for e in edges:
        a = (e.get("assertion") or {}).get("attribution", "?")
        attributed[a] = attributed.get(a, 0) + 1
    return {
        "sources": len(corpus["sources"]),
        "paragraphs": len(corpus["paragraphs"]),
        "chars": sum(len(p["text"]) for p in corpus["paragraphs"]),
        "concepts": len(concepts),
        "nodes": len(nodes), "nodes_by_type": by_type,
        "edges": len(edges), "edges_by_type": etype,
        "attribution": attributed,
        "asserted_edges": sum(1 for e in edges if e["type"] not in
                              ("instance_of", "aligned_with", "distinct_from")),
        "cross_source_concepts": sum(1 for c in concepts if len(c["sources"]) > 1),
    }


# ---------------------------------------------------------------- 7. 质控

def quality_check(graph):
    failures = []
    warnings = []
    paragraphs = {}
    for n in graph["nodes"]:
        for ev in n.get("evidence") or []:
            paragraphs[(ev["source_id"], ev["paragraph_id"])] = None
    for e in graph["edges"]:
        for ev in e.get("evidence") or []:
            paragraphs[(ev["source_id"], ev["paragraph_id"])] = None

    node_ids = {n["node_id"] for n in graph["nodes"]}
    concept_ids = {c["concept_id"] for c in graph["concepts"]}
    src_ids = {s["source_id"] for s in graph["sources"]}

    for n in graph["nodes"]:
        ev = n.get("evidence") or []
        if not ev:
            failures.append({"rule": "KG004", "severity": "error", "target": n["node_id"],
                             "detail": "节点没有证据"})
        for e in ev:
            _check_evidence(e, failures)
        if n["source_id"] not in src_ids:
            failures.append({"rule": "KG012", "severity": "error", "target": n["node_id"],
                             "detail": "source_id 不在 corpus 清单内"})

    for e in graph["edges"]:
        if e["type"] not in RELATION_VOCAB:
            failures.append({"rule": "KG005", "severity": "error", "target": e["edge_id"],
                             "detail": "关系类型不在词表：%s" % e["type"]})
            continue
        if e["type"] in ("instance_of",):
            if e["object"] not in concept_ids:
                failures.append({"rule": "KG003", "severity": "error", "target": e["edge_id"],
                                 "detail": "instance_of 的 object 不是概念节点"})
            continue
        if e["type"] == "aligned_with":
            if e["subject"] not in node_ids or e["object"] not in node_ids:
                failures.append({"rule": "KG003", "severity": "error", "target": e["edge_id"],
                                 "detail": "aligned_with 连接两篇的实例节点"})
            if e["subject"] == e["object"]:
                failures.append({"rule": "KG003", "severity": "error", "target": e["edge_id"],
                                 "detail": "对齐边不能自指"})
            for ev in e.get("evidence") or []:
                _check_evidence(ev, failures)
            continue
        if e["type"] == "distinct_from":
            if e["subject"] not in concept_ids or e["object"] not in concept_ids:
                failures.append({"rule": "KG003", "severity": "error", "target": e["edge_id"],
                                 "detail": "同名异物边的端点是概念 id"})
            continue
        if e["subject"] not in node_ids or e["object"] not in node_ids:
            failures.append({"rule": "KG003", "severity": "error", "target": e["edge_id"],
                             "detail": "断言边端点必须是已存在的实体节点"})
        if not e.get("evidence"):
            failures.append({"rule": "KG004", "severity": "error", "target": e["edge_id"],
                             "detail": "断言边没有证据"})
        for ev in e.get("evidence") or []:
            _check_evidence(ev, failures)
        dom = RELATION_VOCAB[e["type"]]["domain"]
        rng = RELATION_VOCAB[e["type"]]["range"]
        lt = _node_type(graph, e["subject"])
        rt = _node_type(graph, e["object"])
        if dom != ["*"] and lt not in dom:
            failures.append({"rule": "KG006", "severity": "warn", "target": e["edge_id"],
                             "detail": "%s 的 domain 不接受 %s" % (e["type"], lt)})
        if rng != ["*"] and rt not in rng:
            failures.append({"rule": "KG006", "severity": "warn", "target": e["edge_id"],
                             "detail": "%s 的 range 不接受 %s" % (e["type"], rt)})

    # KG007 同篇重复概念
    seen = {}
    for c in graph["concepts"]:
        for a in c["aliases"]:
            k = (c["type"], norm_key(a))
            if k in seen and seen[k] != c["concept_id"]:
                failures.append({"rule": "KG007", "severity": "warn", "target": c["concept_id"],
                                 "detail": "别名 %r 同时指向 %s" % (a, seen[k])})
            seen[k] = c["concept_id"]

    # KG008 跨篇 instance 不能共用节点
    inst = {}
    for n in graph["nodes"]:
        if n.get("concept_id") and n["type"] != "conclusion":
            k = (n["source_id"], n["concept_id"])
            if k in inst and inst[k] != n["node_id"]:
                failures.append({"rule": "KG008", "severity": "error", "target": n["node_id"],
                                 "detail": "同一论文同一概念出现两个实例节点"})
            inst[k] = n["node_id"]

    # KG011 孤立节点
    linked = set()
    for e in graph["edges"]:
        linked.add(e["subject"])
        linked.add(e["object"])
    for n in graph["nodes"]:
        if n["node_id"] not in linked:
            warnings.append({"rule": "KG011", "severity": "info", "target": n["node_id"],
                             "detail": "节点没有任何边：%s" % n["label"][:40]})

    # KG013 合并必须写理由
    for m in graph["merges"]:
        if not m.get("rationale"):
            failures.append({"rule": "KG013", "severity": "error", "target": m["pair"],
                             "detail": "合并/拒绝合并没有写理由"})

    errors = [f for f in failures if f["severity"] == "error"]
    return {
        "checked_at": _now(),
        "rules": ["KG001", "KG002", "KG003", "KG004", "KG005", "KG006", "KG007",
                  "KG008", "KG009", "KG010", "KG011", "KG012", "KG013"],
        "failure_count": len(errors),
        "warning_count": len(warnings),
        "failures": failures,
        "warnings": warnings[:50],
        "passed": len(errors) == 0,
    }


def _check_evidence(ev, failures):
    quote = ev.get("quote")
    kind = (ev.get("locator") or {}).get("kind")
    if not quote:
        failures.append({"rule": "KG004", "severity": "error", "target": ev.get("paragraph_id"),
                         "detail": "证据缺少 quote"})
        return
    if kind == "metadata":
        return
    if ev.get("char_start") is None or ev.get("char_end") is None:
        failures.append({"rule": "KG002", "severity": "error", "target": ev.get("paragraph_id"),
                         "detail": "证据缺少字符偏移"})
        return
    if ev["char_end"] - ev["char_start"] != len(quote):
        failures.append({"rule": "KG001", "severity": "error", "target": ev.get("paragraph_id"),
                         "detail": "quote 长度与偏移区间不一致"})


def _node_type(graph, nid):
    for n in graph["nodes"]:
        if n["node_id"] == nid:
            return n["type"]
    return "concept"


def verify_against_corpus(graph, corpus):
    """逐字校验：quote == 段落文本[char_start:char_end]。"""
    pmap = {(p["source_id"], p["paragraph_id"]): p["text"] for p in corpus["paragraphs"]}
    bad = []
    total = 0
    for holder in list(graph["nodes"]) + list(graph["edges"]):
        for ev in holder.get("evidence") or []:
            if (ev.get("locator") or {}).get("kind") == "metadata":
                continue
            total += 1
            key = (ev["source_id"], ev["paragraph_id"])
            if key not in pmap:
                bad.append({"target": holder.get("node_id") or holder.get("edge_id"),
                            "why": "段落不在语料中", "paragraph": key})
                continue
            text = pmap[key]
            got = text[ev["char_start"]:ev["char_end"]]
            if got != ev["quote"]:
                bad.append({"target": holder.get("node_id") or holder.get("edge_id"),
                            "why": "逐字不匹配", "expected": ev["quote"][:80], "got": got[:80],
                            "paragraph": key})
    return {"checked": total, "mismatch": len(bad), "details": bad[:20],
            "verbatim_rate": round(1 - len(bad) / max(1, total), 4)}
