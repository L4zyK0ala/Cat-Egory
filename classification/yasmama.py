"""Yaş Mama: Cat-egory's own category classifier, which learns from the labels Cat-egory already has.

The AI provider may stop being free. This model is trained on the domains' current main categories: people's
decisions (weighted higher) and, unless ``local_train_on_ai_labels`` is off, confident AI answers (matching the
live publication thresholds: ``confidence_auto_approve`` for sensitive categories and
``confidence_auto_approve_ordinary`` for ordinary ones). Small categories weigh more than their page count
(``local_class_balance``), and stratified/human-first sampling keeps rare categories and human decisions inside
``local_max_train``. It runs on the CPU and costs nothing per page; it is trained in a container of its own
(``worker-train``), because that takes over an hour and more than a gigabyte.

In **shadow mode** (``CATEGORY_LOCAL_SHADOW=true``) its guess after every AI answer is stored in
``local_predictions`` and compared, by ``report``, with the AI and with people; there it never publishes a category,
never opens a review and never says anything about threats. The Faz 3 cascade (``CATEGORY_LOCAL_CASCADE``, off by
default, ``cascade_classify``) lets it answer confident pages of graduated ordinary categories instead of the AI;
those answers (provider ``yasmama``) are kept out of the training labels and out of the live agreement.

    python -m classification.yasmama train     # snapshot the labels, train, store the model (runs in worker-train)
    python -m classification.yasmama use VERSION   # go back to a model whose weights are still kept
    python -m classification.yasmama report    # held-out scores and live shadow agreement (Markdown)

Model (v2): field-prefixed hashed word 1-2-grams (title, description/OG site name, body text), structural tokens
(host labels, public suffix/TLD, URL path segments, og:type, language, word/link count bins), plus hashed character
3-5-grams of host/title/description and the opening of the body text (Turkish + English mixed, signed hashing to
cancel collisions, no vocabulary to store), signed sublinear TF-IDF, multinomial logistic regression (saga: small
memory), and scalar temperature scaling calibrated on an internal validation split. Weights are a NumPy archive in
the object store, loaded without pickle (v1 archives remain readable). A fixed fifth of the domains (by a hash of
their id) is never trained on; their scores are the honest ones.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import logging
import re
import resource
import sys
import time
import warnings
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from urllib.parse import urlsplit

import numpy as np
from scipy import sparse
from scipy.optimize import minimize_scalar
from sqlalchemy import case, delete, exists, func, or_, select, true, update
from sqlalchemy.orm import Session

from classification.confidence import SENSITIVE
from common.config import Settings
from common.timeutil import local_midnight
from database.models import (
    AIPrediction,
    AssignmentOrigin,
    Domain,
    DomainCategory,
    ExtractedContent,
    LocalModel,
    LocalPrediction,
    ScanResult,
    ThreatIntelligence,
    TrainingExample,
    ValidationStatus,
)

log = logging.getLogger("category.yasmama")

FORMAT_VERSION = 2
HASH_FEATURES = 2 ** 17          # words, structural tokens and characters together (fits 1.5 GB worker RAM)
BODY_CHAR_LIMIT = 600            # opening body text given to char 3-5-grams (Turkish agglutinative suffixes)
DEFAULT_C = 3.0
MAX_ITER = 120
THRESHOLDS = (0.5, 0.7, 0.8, 0.9, 0.95)
TRUSTED = ("human", "community")  # people's decisions
WEIGHT = {"human": 3.0, "community": 3.0, "ai": 1.0}
TOP = 3
CHUNK = 1000
BATCH = 2000  # pages hashed at a time
MIN_PER_CATEGORY_REPORT = 5
ALONE = 0.8  # the confidence the daily view follows: above it the model could one day answer without the AI
# A new model replaces the one in use only if it is at most this much less often right on the same exam pages
# (two trainings on the same pages already differ by a few tenths of a point).
EXAM_SLACK = 0.01
EXAM_MIN_ALONE = 200      # pages both must be ALONE sure of before that share is compared
LIVE_MIN_AGREEMENT = 0.95  # in use: agreement with the AI on pages it may answer alone below which it is set aside
LIVE_MIN_PAGES = 150
_PATH_PART = re.compile(r"[a-z0-9]{2,32}")


# --------------------------------------------------------------------------- features


def _clean(text: str | None) -> str:
    # str.lower() turns "İ" into "i" plus a combining dot, so "İstanbul" would not match "istanbul"
    return (text or "").replace("İ", "i").casefold()


def _bin_words(n: int | None) -> str | None:
    if n is None:
        return None
    if n <= 10:
        return "empty"
    if n <= 50:
        return "tiny"
    if n <= 200:
        return "short"
    if n <= 800:
        return "medium"
    return "long"


def _bin_links(n: int | None) -> str | None:
    if n is None:
        return None
    if n == 0:
        return "none"
    if n <= 5:
        return "few"
    if n <= 30:
        return "some"
    return "many"


def _host_tokens(host: str) -> list[str]:
    clean = _clean(host).strip(".")
    if not clean:
        return []
    parts = [p for p in clean.split(".") if p and p != "www"]
    out = [f"\x04h:{p}" for p in parts[:-1]]
    if len(parts) >= 2:
        out.append(f"\x05tld:{parts[-1]}")
        if len(parts) >= 3 and len(parts[-1]) == 2 and len(parts[-2]) <= 4:
            out.append(f"\x05tld:{parts[-2]}.{parts[-1]}")
    return out


def _path_tokens(path: str | None) -> list[str]:
    if not path or path == "/":
        return []
    out = []
    for seg in _PATH_PART.findall(_clean(path))[:6]:
        if not seg.isdigit():
            out.append(f"\x05p:{seg}")
    return out


@dataclass(frozen=True)
class Page:
    host: str
    title: str | None = None
    description: str | None = None
    text: str | None = None
    path: str | None = None
    og_type: str | None = None
    og_site_name: str | None = None
    language: str | None = None
    word_count: int | None = None
    link_count: int | None = None

    def words(self, chars: int) -> str:
        return " ".join(p for p in (self.title, self.description, (self.text or "")[:chars]) if p)

    def letters(self) -> str:
        return " ".join(p for p in (self.host, self.title, self.description, self.og_site_name) if p)

    @property
    def empty(self) -> bool:
        return not (self.title or self.description or self.text or self.og_site_name)


def _analyzer_v1(chars: int):
    """Legacy v1 token stream kept so existing stored v1 models keep working until the next training run."""
    from sklearn.feature_extraction.text import HashingVectorizer

    word = HashingVectorizer(analyzer="word", ngram_range=(1, 2), token_pattern=r"(?u)\b\w\w+\b",  # noqa: S106
                             lowercase=False).build_analyzer()
    char = HashingVectorizer(analyzer="char_wb", ngram_range=(3, 5), lowercase=False).build_analyzer()

    def tokens(page: Page) -> list[str]:
        return [*word(_clean(page.words(chars))), *("\x01" + g for g in char(_clean(page.letters())))]

    return tokens


def _analyzer_v2(chars: int):
    """Field-prefixed word 1-2-grams, structural tokens (host/TLD/path/OG/lang/counts), and character 3-5-grams
    of host+head and opening body text, as one token stream."""
    from sklearn.feature_extraction.text import HashingVectorizer

    word = HashingVectorizer(analyzer="word", ngram_range=(1, 2), token_pattern=r"(?u)\b\w\w+\b",  # noqa: S106
                             lowercase=False).build_analyzer()
    char = HashingVectorizer(analyzer="char_wb", ngram_range=(3, 5), lowercase=False).build_analyzer()
    body_char_chars = min(chars, BODY_CHAR_LIMIT)

    def tokens(page: Page) -> list[str]:
        out: list[str] = []
        if page.title:
            tw = word(_clean(page.title))
            out.extend("\x02" + t for t in tw)
            out.extend("\x02" + t for t in tw)  # double weight for title tokens vs body text
        desc = " ".join(p for p in (page.description, page.og_site_name) if p)
        if desc:
            out.extend("\x03" + t for t in word(_clean(desc)))
        if page.text:
            body = _clean(page.text[:chars])
            out.extend(word(body))
            out.extend("\x06" + g for g in char(body[:body_char_chars]))
        out.extend("\x01" + g for g in char(_clean(page.letters())))
        out.extend(_host_tokens(page.host))
        out.extend(_path_tokens(page.path))
        if page.og_type:
            out.append(f"\x05ogt:{_clean(page.og_type)[:40]}")
        if page.language:
            lang = _clean(page.language).split("-")[0][:8]
            if lang:
                out.append(f"\x05lang:{lang}")
        if wb := _bin_words(page.word_count):
            out.append(f"\x05wc:{wb}")
        if lb := _bin_links(page.link_count):
            out.append(f"\x05lc:{lb}")
        return out

    return tokens


def counts(pages: list[Page], chars: int, *, format_version: int = FORMAT_VERSION) -> sparse.csr_matrix:
    from sklearn.feature_extraction.text import HashingVectorizer

    analyzer = _analyzer_v2(chars) if format_version >= 2 else _analyzer_v1(chars)
    vectorizer = HashingVectorizer(
        analyzer=analyzer,
        n_features=HASH_FEATURES,
        alternate_sign=format_version >= 2,
        norm=None,
        dtype=np.float32,
    )
    if len(pages) <= BATCH:
        mat = vectorizer.transform(pages)
        mat.eliminate_zeros()
        return mat
    # Large sets are hashed twice in batches: once to size the matrix, once to fill it. Hashing everything at once,
    # or stacking batches, holds two to three copies of the matrix at the peak (worker memory).
    batches = range(0, len(pages), BATCH)
    nnz = []
    for i in batches:
        part = vectorizer.transform(pages[i:i + BATCH])
        part.eliminate_zeros()
        nnz.append(part.nnz)
    data = np.empty(sum(nnz), dtype=np.float32)
    indices = np.empty(sum(nnz), dtype=np.int32)
    indptr = np.zeros(len(pages) + 1, dtype=np.int64)
    at = 0
    for i, n in zip(batches, nnz, strict=True):
        part = vectorizer.transform(pages[i:i + BATCH])
        part.eliminate_zeros()
        data[at:at + n], indices[at:at + n] = part.data, part.indices
        indptr[i + 1:i + 1 + part.shape[0]] = part.indptr[1:] + at
        at += n
    return sparse.csr_matrix((data, indices, indptr), shape=(len(pages), HASH_FEATURES))


def weigh(x: sparse.csr_matrix, idf: np.ndarray, *, copy: bool = True) -> sparse.csr_matrix:
    from sklearn.preprocessing import normalize

    if copy:
        x = x.copy()
    x.eliminate_zeros()
    if x.nnz:
        # Signed sublinear TF: preserves sign when HashingVectorizer(alternate_sign=True) is active
        x.data = np.sign(x.data) * (1.0 + np.log(np.abs(x.data)))
        x.data *= idf[x.indices]  # in place: no second matrix
    return normalize(x, copy=False)


@dataclass
class Weights:
    version: str
    classes: list[str]
    idf: np.ndarray        # (features,)
    coef: np.ndarray       # (classes, features)
    intercept: np.ndarray  # (classes,)
    text_chars: int
    temperature: float = 1.0
    format_version: int = FORMAT_VERSION

    def _logits(self, pages: list[Page]) -> np.ndarray:
        x = weigh(counts(pages, self.text_chars, format_version=self.format_version), self.idf, copy=False)
        scores = x @ self.coef.T + self.intercept
        return np.asarray(scores, dtype=np.float64)

    def predict(self, pages: list[Page]) -> list[list[tuple[str, float]]]:
        scores = self._logits(pages) / max(self.temperature, 1e-3)
        scores -= scores.max(axis=1, keepdims=True)
        p = np.exp(scores)
        p /= p.sum(axis=1, keepdims=True)
        best = np.argsort(-p, axis=1)[:, :TOP]
        return [[(self.classes[j], float(p[i, j])) for j in row] for i, row in enumerate(best)]

    def to_bytes(self) -> bytes:
        buf = io.BytesIO()
        np.savez_compressed(
            buf,
            classes=np.array(self.classes),
            idf=self.idf.astype(np.float32),
            coef=self.coef.astype(np.float16),
            intercept=self.intercept.astype(np.float32),
            meta=np.array(json.dumps({
                "version": self.version,
                "text_chars": self.text_chars,
                "features": int(self.idf.shape[0]),
                "temperature": round(float(self.temperature), 4),
                "format_version": int(self.format_version),
            })),
        )
        return buf.getvalue()

    @classmethod
    def from_bytes(cls, data: bytes) -> Weights:
        with np.load(io.BytesIO(data), allow_pickle=False) as z:  # never unpickle what comes from storage
            meta = json.loads(str(z["meta"]))
            return cls(
                version=meta["version"],
                classes=[str(c) for c in z["classes"]],
                idf=z["idf"],
                coef=z["coef"].astype(np.float32),
                intercept=z["intercept"],
                text_chars=meta["text_chars"],
                temperature=float(meta.get("temperature", 1.0)),
                format_version=int(meta.get("format_version", 1)),
            )


def _calibrate_temperature(logits: np.ndarray, y_idx: np.ndarray, weights: np.ndarray) -> float:
    """Find scalar T in [0.3, 4.0] minimizing weighted negative log-likelihood on a calibration split."""
    if len(y_idx) == 0:
        return 1.0
    w = weights / max(float(weights.sum()), 1e-9)

    def nll(t: float) -> float:
        scaled = logits / t
        scaled -= scaled.max(axis=1, keepdims=True)
        log_z = np.log(np.exp(scaled).sum(axis=1))
        chosen = scaled[np.arange(len(y_idx)), y_idx]
        return float(np.sum(w * (log_z - chosen)))

    res = minimize_scalar(nll, bounds=(0.3, 4.0), method="bounded")
    return round(float(res.x), 4) if res.success and np.isfinite(res.x) else 1.0


def _fit_logreg(x: sparse.csr_matrix, labels: list[str], weights: np.ndarray, *, c: float):
    from sklearn.exceptions import ConvergenceWarning
    from sklearn.linear_model import LogisticRegression

    model = LogisticRegression(solver="saga", C=c, max_iter=MAX_ITER, tol=1e-3, random_state=42)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ConvergenceWarning)
        model.fit(x, labels, sample_weight=weights)
    coef, intercept = model.coef_, model.intercept_
    if len(model.classes_) == 2:  # binary: one row for the second class; as softmax rows [0, w]
        coef, intercept = np.vstack([np.zeros_like(coef), coef]), np.concatenate([[0.0], intercept])
    return [str(cls) for cls in model.classes_], coef.astype(np.float32), intercept.astype(np.float32)


def _calibration_split(labels: list[str]) -> tuple[list[int], list[int]]:
    """Deterministic ~15% stratified split for temperature calibration; empty val if corpus is too small."""
    by_class: dict[str, list[int]] = {}
    for i, lbl in enumerate(labels):
        by_class.setdefault(lbl, []).append(i)
    if len(labels) < 60 or any(len(idxs) < 3 for idxs in by_class.values()):
        return list(range(len(labels))), []
    tr, va = [], []
    for idxs in by_class.values():
        n_val = max(1, round(len(idxs) * 0.15))
        va.extend(idxs[:n_val])
        tr.extend(idxs[n_val:])
    return tr, va


def fit(pages: list[Page], labels: list[str], weights: list[float], *, version: str, text_chars: int,
        c: float = DEFAULT_C) -> Weights:
    x = counts(pages, text_chars, format_version=FORMAT_VERSION)
    df = np.bincount(x.indices, minlength=x.shape[1])
    idf = (np.log((1 + x.shape[0]) / (1 + df)) + 1).astype(np.float32)
    x = weigh(x, idf, copy=False)  # the raw counts are not needed any more
    w = np.asarray(weights, dtype=np.float64)

    # Calibrate softmax temperature on an internal stratified split (no leakage into held-out test domains)
    temperature = 1.0
    tr_idx, va_idx = _calibration_split(labels)
    if va_idx:
        cal_classes, cal_coef, cal_int = _fit_logreg(
            x[tr_idx], [labels[i] for i in tr_idx], w[tr_idx], c=c
        )
        cls_pos = {cls: j for j, cls in enumerate(cal_classes)}
        val_logits = np.asarray(x[va_idx] @ cal_coef.T + cal_int, dtype=np.float64)
        val_y = np.array([cls_pos[labels[i]] for i in va_idx], dtype=np.int32)
        temperature = _calibrate_temperature(val_logits, val_y, w[va_idx])

    classes, coef, intercept = _fit_logreg(x, labels, w, c=c)
    return Weights(
        version=version,
        classes=classes,
        idf=idf,
        coef=coef,
        intercept=intercept,
        text_chars=text_chars,
        temperature=temperature,
        format_version=FORMAT_VERSION,
    )


def class_weights(sizes: Counter[str], balance: float) -> dict[str, float]:
    """Per category: (pages per category on average / this category's pages) ** balance. With balance 0 every page
    counts 1; with 1 every category weighs the same in total; 0.5 halves the gap (a category 100 times larger
    weighs 10 times more, not 100). The average weight of a page stays about 1."""
    if not sizes or balance <= 0:
        return dict.fromkeys(sizes, 1.0)
    mean = sum(sizes.values()) / len(sizes)
    return {c: (mean / n) ** balance for c, n in sizes.items()}


def select_examples(examples: list[TrainingExample], limit: int) -> list[TrainingExample]:
    """Keep up to ``limit`` examples without letting recent bulk scans evict human labels or rare categories:
    all human/community labels first, then water-fill AI labels from the smallest categories up (newest first)."""
    if len(examples) <= limit:
        return examples
    ordered = sorted(examples, key=lambda e: (e.updated_at or datetime.min.replace(tzinfo=UTC), e.id or 0), reverse=True)
    people = [e for e in ordered if e.origin in TRUSTED]
    selected = people[:limit]
    remaining = limit - len(selected)
    if remaining <= 0:
        return selected

    by_cat: dict[str, list[TrainingExample]] = {}
    for e in ordered:
        if e.origin not in TRUSTED:
            by_cat.setdefault(e.label, []).append(e)
    groups = sorted(by_cat.values(), key=len)
    for i, group in enumerate(groups):
        cats_left = len(groups) - i
        quota = max(1, remaining // cats_left)
        take = group if len(group) <= quota else group[:quota]
        selected.extend(take)
        remaining -= len(take)
        if remaining <= 0:
            break
    return selected


def held_out(domain_id: int) -> bool:
    """A fixed fifth of all domains is never trained on (stable across retraining)."""
    return int(hashlib.sha256(f"local-test:{domain_id}".encode()).hexdigest()[:8], 16) % 5 == 0


def _host(url: str | None) -> str | None:
    return urlsplit(url).hostname if url else None


def _path(url: str | None) -> str | None:
    if not url:
        return None
    p = urlsplit(url).path or ""
    return p[:300] if p and p != "/" else None


def _min_ai_confidence(category_id: str, settings: Settings) -> float:
    if category_id in SENSITIVE or settings.confidence_auto_approve_ordinary is None:
        return settings.confidence_auto_approve
    return settings.confidence_auto_approve_ordinary


# --------------------------------------------------------------------------- training snapshot


def snapshot(session: Session, settings: Settings) -> dict[str, int]:
    """Bring ``training_examples`` up to date with the domains' current main categories and their newest page text.
    A label whose page text was purged keeps the text it was saved with."""
    origins = [AssignmentOrigin(o) for o in TRUSTED] + ([AssignmentOrigin.AI] if settings.local_train_on_ai_labels else [])
    threat = exists(select(ThreatIntelligence.id).where(ThreatIntelligence.domain_id == DomainCategory.domain_id,
                                                        ThreatIntelligence.is_active))
    rows = session.execute(
        select(DomainCategory.domain_id, DomainCategory.category_id, DomainCategory.origin, DomainCategory.confidence,
               Domain.normalized_domain)
        .join(Domain, Domain.id == DomainCategory.domain_id)
        .outerjoin(AIPrediction, AIPrediction.id == DomainCategory.ai_prediction_id)
        .where(DomainCategory.is_primary, DomainCategory.valid_to.is_(None), Domain.is_active,
               DomainCategory.origin.in_(origins), ~threat,
               # the cascade's own published answers (Faz 3) are not labels: the model would learn from itself and
               # grade its graduation against its own answers
               or_(DomainCategory.origin != AssignmentOrigin.AI,
                   AIPrediction.provider.is_distinct_from(CASCADE_PROVIDER)))).all()
    labelled = {
        r.domain_id: r
        for r in rows
        if str(r.origin) in TRUSTED
        or (r.confidence is not None and float(r.confidence) >= _min_ai_confidence(r.category_id, settings))
    }
    stats = Counter(labelled=len(labelled))
    ids = list(labelled)
    for start in range(0, len(ids), CHUNK):
        chunk = ids[start:start + CHUNK]
        newest = (select(func.max(ScanResult.id))  # each domain's newest scan that still has its text
                  .join(ExtractedContent, ExtractedContent.scan_result_id == ScanResult.id)
                  .where(ScanResult.domain_id.in_(chunk), ExtractedContent.text_excerpt.is_not(None),
                         ScanResult.url_id.is_(None))  # a one-page threat scan is not the site
                  .group_by(ScanResult.domain_id))
        pages = {r.domain_id: r for r in session.execute(
            select(
                ScanResult.domain_id,
                ScanResult.id,
                ScanResult.final_url,
                ScanResult.page_title,
                ScanResult.meta_description,
                ScanResult.open_graph,
                ScanResult.language_hint,
                ExtractedContent.text_excerpt,
                ExtractedContent.word_count,
                ExtractedContent.link_count,
            )
            .join(ExtractedContent, ExtractedContent.scan_result_id == ScanResult.id)
            .where(ScanResult.id.in_(newest)))}
        saved = {e.domain_id: e for e in session.scalars(select(TrainingExample)
                                                         .where(TrainingExample.domain_id.in_(chunk)))}
        for domain_id in chunk:
            label, page, example = labelled[domain_id], pages.get(domain_id), saved.get(domain_id)
            if page is None and example is None:
                stats["without_text"] += 1
                continue
            if example is None:
                example = TrainingExample(domain_id=domain_id, host=label.normalized_domain)
                session.add(example)
            if page is not None:
                og = page.open_graph or {}
                example.scan_result_id = page.id
                example.host = _host(page.final_url) or label.normalized_domain
                example.path = _path(page.final_url)
                example.title, example.description = page.page_title, page.meta_description
                example.og_type = (og.get("og:type") or "")[:64] or None
                example.og_site_name = (og.get("og:site_name") or "")[:200] or None
                example.language = (page.language_hint or "")[:16] or None
                example.word_count, example.link_count = page.word_count, page.link_count
                example.text = (page.text_excerpt or "")[:settings.local_text_chars]
                stats["saved"] += 1
            else:
                stats["kept_old_text"] += 1
            example.label, example.origin = label.category_id, str(label.origin)
            example.confidence, example.updated_at = label.confidence, datetime.now(UTC)
    session.flush()
    gone = session.execute(delete(TrainingExample).where(TrainingExample.domain_id.not_in(ids) if ids else true()))
    stats["removed"] = gone.rowcount or 0
    return dict(stats)


def page_of(example: TrainingExample) -> Page:
    return Page(
        host=example.host,
        title=example.title,
        description=example.description,
        text=example.text,
        path=example.path,
        og_type=example.og_type,
        og_site_name=example.og_site_name,
        language=example.language,
        word_count=example.word_count,
        link_count=example.link_count,
    )


# --------------------------------------------------------------------------- scores


def _ece(pairs: list[tuple[bool, float]], bins: int = 10) -> float | None:
    """Expected Calibration Error across ``bins`` equal-width confidence bins."""
    if not pairs:
        return None
    total = len(pairs)
    err = 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        bucket = [(ok, p) for ok, p in pairs if (lo <= p <= hi if b == bins - 1 else lo <= p < hi)]
        if not bucket:
            continue
        acc = sum(ok for ok, _ in bucket) / len(bucket)
        conf = sum(p for _, p in bucket) / len(bucket)
        err += (len(bucket) / total) * abs(acc - conf)
    return round(err, 4)


def evaluate(model: Weights, examples: list[TrainingExample]) -> dict:
    """Scores on held-out pages: per group (people's labels, AI labels), per confidence threshold, per category."""
    if not examples:
        return {}
    guesses = model.predict([page_of(e) for e in examples])
    out: dict = {"groups": {}, "categories": {}}
    for group, keep in (("human", lambda e: e.origin in TRUSTED), ("ai", lambda e: e.origin == "ai")):
        pairs = [(e.label, g[0]) for e, g in zip(examples, guesses, strict=True) if keep(e)]
        if not pairs:
            continue
        stats = {"pages": len(pairs), "correct": sum(label == best for label, (best, _) in pairs), "thresholds": {}}
        for t in THRESHOLDS:
            answered = [(label, best) for label, (best, p) in pairs if p >= t]
            stats["thresholds"][str(t)] = {"answered": len(answered),
                                           "correct": sum(label == best for label, best in answered)}
        out["groups"][group] = stats
    actual = Counter(e.label for e in examples)
    predicted = Counter(g[0][0] for g in guesses)
    hits = Counter(e.label for e, g in zip(examples, guesses, strict=True) if e.label == g[0][0])
    alone_pred = Counter(g[0][0] for g in guesses if g[0][1] >= ALONE)
    alone_hits = Counter(e.label for e, g in zip(examples, guesses, strict=True) if g[0][1] >= ALONE and e.label == g[0][0])
    strict_pred = Counter(g[0][0] for g in guesses if g[0][1] >= SENSITIVE_THRESHOLD)
    strict_hits = Counter(e.label for e, g in zip(examples, guesses, strict=True)
                          if g[0][1] >= SENSITIVE_THRESHOLD and e.label == g[0][0])
    for category, n in sorted(actual.items()):
        if n >= MIN_PER_CATEGORY_REPORT:
            out["categories"][category] = {
                "pages": n,
                "guessed": predicted[category],
                "correct": hits[category],
                "alone_guessed": alone_pred[category],
                "alone_correct": alone_hits[category],
                "strict_guessed": strict_pred[category],
                "strict_correct": strict_hits[category],
            }
    # Every category counts the same here, so a model that only gets the big ones right scores low.
    recalls = [c["correct"] / c["pages"] for c in out["categories"].values()]
    out["macro_recall"] = round(sum(recalls) / len(recalls), 4) if recalls else None
    out["ece"] = _ece([(e.label == g[0][0], g[0][1]) for e, g in zip(examples, guesses, strict=True)])
    return out


@dataclass
class Trained:
    """A finished training, before it is stored."""
    weights: Weights
    metrics: dict
    train_examples: int
    test_examples: int
    trained_at: datetime

    @property
    def set_aside(self) -> str | None:
        return self.metrics.get("set_aside")


def prepare(session: Session, settings: Settings) -> tuple[dict[str, int], list[TrainingExample]]:
    stats = snapshot(session, settings)
    # A fixed order: saga visits the rows in this order, and the model it stops at after MAX_ITER differs with it
    # (the planner's row order changes once the tables have statistics).
    return stats, list(session.scalars(select(TrainingExample).order_by(TrainingExample.domain_id)))


def rival(session: Session, store) -> Weights | None:
    """The model in use, for the comparison on the exam pages. None: there is none, its weights cannot be read, or it
    was set aside itself."""
    row = session.scalar(select(LocalModel).where(LocalModel.is_current))
    if row is None or row.object_key is None or (row.metrics or {}).get("set_aside"):
        return None
    try:
        return Weights.from_bytes(store.get(row.object_key))
    except Exception:  # noqa: BLE001 - without the old weights the new model is stored without a comparison
        log.warning("the current local model could not be read", extra={"version": row.version}, exc_info=True)
        return None


def _shares(metrics: dict) -> dict[str, tuple[int, int]]:
    """(right, pages) on all held-out pages and on those answered at ``ALONE``, people's and AI labels together."""
    groups = list((metrics.get("groups") or {}).values())
    alone = [g["thresholds"][str(ALONE)] for g in groups]
    return {"all": (sum(g["correct"] for g in groups), sum(g["pages"] for g in groups)),
            "alone": (sum(t["correct"] for t in alone), sum(t["answered"] for t in alone))}


def worse_than(new: dict, old: dict) -> str | None:
    """Why a model with the exam scores ``new`` must not replace one with ``old`` (the same pages), or None."""
    ours, theirs = _shares(new), _shares(old)
    for part, least, where in (("all", 1, "of the held-out pages"),
                               ("alone", EXAM_MIN_ALONE, f"of those it was at least {ALONE} sure of")):
        (right, pages), (old_right, old_pages) = ours[part], theirs[part]
        if min(pages, old_pages) >= least and right / pages < old_right / old_pages - EXAM_SLACK:
            return (f"exam: right on {100 * right / pages:.1f} % {where}, "
                    f"the model in use on {100 * old_right / old_pages:.1f} %")
    return None


def build(examples: list[TrainingExample], stats: dict[str, int], settings: Settings, *, now: datetime,
          current_model: Weights | None = None) -> Trained | str:
    """Train on the examples and score the result on the held-out ones (no database). Returns why if it cannot."""
    started = time.monotonic()
    learn = select_examples([e for e in examples if not held_out(e.domain_id)], settings.local_max_train)
    # every held-out page sits the exam: cutting it with local_max_train too made it smaller and unlike the real mix
    test = [e for e in examples if held_out(e.domain_id)]
    per_category = Counter(e.label for e in learn)
    classes = {c for c, n in per_category.items() if n >= settings.local_min_examples}
    learn = [e for e in learn if e.label in classes]
    if len(learn) < settings.local_min_train or len(classes) < 2:
        return (f"not enough labelled pages: {len(learn)} in {len(classes)} categories "
                f"(need {settings.local_min_train} in at least 2)")
    learn.sort(key=lambda e: e.domain_id)
    version = now.strftime("%Y%m%d-%H%M%S")
    balance = class_weights(Counter(e.label for e in learn), settings.local_class_balance)
    model = fit([page_of(e) for e in learn], [e.label for e in learn],
                [WEIGHT.get(e.origin, 1.0) * balance[e.label] for e in learn],
                version=version, text_chars=settings.local_text_chars)
    metrics = evaluate(model, test) | {
        "format_version": model.format_version,
        "temperature": model.temperature,
        "class_balance": settings.local_class_balance,
        "snapshot": stats,
        "train_by_category": dict(sorted(per_category.items())),
        "too_small": sorted(c for c in per_category if c not in classes),
        "ai_labels": settings.local_train_on_ai_labels,
    }
    if current_model is not None and (why := worse_than(metrics, evaluate(current_model, test))):
        metrics["set_aside"] = why
    metrics |= {"seconds": round(time.monotonic() - started, 1),
                "peak_memory_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)}
    return Trained(model, metrics, len(learn), len(test), now)


def keep(session: Session, store, trained: Trained, settings: Settings) -> LocalModel:
    """Store a trained model. It becomes the current one unless the exam set it aside."""
    version = trained.weights.version
    key = f"models/yasmama/{version}.npz"
    store.put(key, trained.weights.to_bytes(), "application/octet-stream")
    if not trained.set_aside:
        session.execute(update(LocalModel).where(LocalModel.is_current).values(is_current=False))
    row = LocalModel(version=version, object_key=key, is_current=not trained.set_aside,
                     train_examples=trained.train_examples, test_examples=trained.test_examples,
                     metrics=trained.metrics, trained_at=trained.trained_at)
    session.add(row)
    session.flush()
    for old in session.scalars(select(LocalModel).where(LocalModel.object_key.is_not(None))
                               .order_by(LocalModel.trained_at.desc()).offset(settings.local_keep_models)):
        if old.is_current:  # newer ones were set aside: the one in use keeps its weights
            continue
        store.delete(old.object_key)
        old.object_key = None
    log.log(logging.WARNING if trained.set_aside else logging.INFO, "Yaş Mama trained",
            extra={"version": version, "train": row.train_examples, "test": row.test_examples,
                   "set_aside": trained.set_aside, "seconds": trained.metrics["seconds"]})
    return row


def train(session: Session, store, settings: Settings, now: datetime | None = None) -> LocalModel | str:
    """Snapshot, train, score and store a model in the caller's transaction. Returns it, or why nothing was trained."""
    stats, examples = prepare(session, settings)
    trained = build(examples, stats, settings, now=now or datetime.now(UTC), current_model=rival(session, store))
    return trained if isinstance(trained, str) else keep(session, store, trained, settings)


def train_apart(sessions, store, settings: Settings, now: datetime | None = None) -> Trained | str:
    """``train`` with no transaction open during the hour of computing (an open one keeps PostgreSQL from cleaning up
    old row versions in every table). ``sessions`` is the session factory."""
    with sessions() as session, session.begin():
        stats, examples = prepare(session, settings)
        in_use = rival(session, store)
        session.expunge_all()  # the pages are read after the commit
    trained = build(examples, stats, settings, now=now or datetime.now(UTC), current_model=in_use)
    if not isinstance(trained, str):
        with sessions() as session, session.begin():
            keep(session, store, trained, settings)
    return trained


# --------------------------------------------------------------------------- the way back


def training_due(session: Session, settings: Settings, now: datetime | None = None) -> bool:
    """The newest model (in use or set aside) is ``local_train_hours`` old. Asked once a day, so a training lost to a
    restart or a power cut is made up the next day; the hour's grace keeps a weekly training weekly."""
    newest = session.scalar(select(func.max(LocalModel.trained_at)))
    age = timedelta(hours=settings.local_train_hours - 1)
    return newest is None or newest <= (now or datetime.now(UTC)) - age


def live_cascade(session: Session, settings: Settings, row: LocalModel) -> tuple[int, int]:
    """(same as the AI, compared) over pages this model would have answered alone but the AI was asked too: the audit
    sample, mostly. Its other confident guesses are no measure: the more a model answers itself, the harder the rest."""
    graduated = graduated_categories(row.metrics, min_precision=settings.local_cascade_min_precision,
                                     min_samples=settings.local_cascade_min_samples,
                                     sensitive=settings.local_cascade_sensitive)
    if not graduated:
        return 0, 0
    sure = case((LocalPrediction.primary_category_id.in_(SENSITIVE),
                 max(SENSITIVE_THRESHOLD, settings.local_cascade_threshold)), else_=settings.local_cascade_threshold)
    same = LocalPrediction.primary_category_id == AIPrediction.primary_category_id
    compared, agree = session.execute(
        select(func.count(), func.count().filter(same))
        .select_from(LocalPrediction).join(AIPrediction, AIPrediction.id == LocalPrediction.ai_prediction_id)
        .where(LocalPrediction.model_version == row.version, AIPrediction.provider != CASCADE_PROVIDER,
               LocalPrediction.primary_category_id.in_(graduated), LocalPrediction.confidence >= sure,
               _confident(settings))).one()
    return agree, compared


def step_back(session: Session, settings: Settings) -> str | None:
    """Set the current model aside when it disagrees with the AI too often on the pages it may answer alone, and go back
    to the newest earlier model that was not set aside. Without one it stays, but answers nothing alone. Returns why."""
    row = session.scalar(select(LocalModel).where(LocalModel.is_current).with_for_update())
    if row is None or (row.metrics or {}).get("set_aside"):
        return None
    agree, compared = live_cascade(session, settings, row)
    if compared < LIVE_MIN_PAGES or agree / compared >= LIVE_MIN_AGREEMENT:
        return None
    why = f"live: same answer as the AI on {agree} of {compared} pages it may answer alone"
    row.metrics = {**row.metrics, "set_aside": why}
    earlier = next((m for m in session.scalars(
        select(LocalModel).where(LocalModel.object_key.is_not(None), LocalModel.trained_at < row.trained_at)
        .order_by(LocalModel.trained_at.desc())) if not (m.metrics or {}).get("set_aside")), None)
    if earlier is not None:
        row.is_current = False
        session.flush()
        earlier.is_current = True
    session.flush()
    log.warning("Yaş Mama model set aside", extra={"version": row.version, "why": why,
                                                   "now": earlier.version if earlier else None})
    return why


def use(session: Session, version: str) -> str | None:
    """Make a stored model the current one by hand. Returns why if it cannot."""
    row = session.scalar(select(LocalModel).where(LocalModel.version == version))
    if row is None or row.object_key is None:
        return f"no kept weights for {version}"
    session.execute(update(LocalModel).where(LocalModel.is_current).values(is_current=False))
    row.is_current = True
    row.metrics = {k: v for k, v in row.metrics.items() if k != "set_aside"}
    session.flush()
    return None


# --------------------------------------------------------------------------- shadow mode

_loaded: dict[str, Weights] = {}  # one model per worker process, reloaded when a new one becomes current


def current(session: Session, store) -> Weights | None:
    row = session.execute(select(LocalModel.version, LocalModel.object_key).where(LocalModel.is_current)).first()
    if row is None or row.object_key is None:
        return None
    if row.version not in _loaded:
        _loaded.clear()
        _loaded[row.version] = Weights.from_bytes(store.get(row.object_key))
    return _loaded[row.version]


def shadow(session: Session, scan: ScanResult, ai_prediction_id: int | None, store) -> LocalPrediction | None:
    """Store what the local model would say about this scan. Publishes nothing."""
    model = current(session, store)
    if model is None:
        return None
    content = session.scalar(select(ExtractedContent).where(ExtractedContent.scan_result_id == scan.id))
    domain = session.get(Domain, scan.domain_id)
    og = scan.open_graph or {}
    page = Page(
        host=_host(scan.final_url) or domain.normalized_domain,
        title=scan.page_title,
        description=scan.meta_description,
        text=content.text_excerpt if content else None,
        path=_path(scan.final_url),
        og_type=(og.get("og:type") or "")[:64] or None,
        og_site_name=(og.get("og:site_name") or "")[:200] or None,
        language=scan.language_hint,
        word_count=content.word_count if content else None,
        link_count=content.link_count if content else None,
    )
    if page.empty:
        return None
    top = model.predict([page])[0]
    guess = LocalPrediction(domain_id=scan.domain_id, scan_result_id=scan.id, ai_prediction_id=ai_prediction_id,
                            model_version=model.version, primary_category_id=top[0][0],
                            confidence=round(top[0][1], 3), top=[[c, round(p, 3)] for c, p in top])
    session.add(guess)
    return guess


# --------------------------------------------------------------------------- Faz 3: tiered cascade

CASCADE_PROVIDER = "yasmama"  # AIPrediction.provider of answers the cascade published instead of the AI
CASCADE_BLOCKED_SOURCES = frozenset({"ct-brand-watch", "octryx", "phishing-candidates"})
# Numbered mirrors of illegal-gambling / piracy sites (integrations/mirror_watch.py) are not brand copies: the cascade
# may answer them, but only with what the watch looks for (or "parked": most new mirrors are not up yet).
MIRROR_SOURCE = "ct-mirror-watch"
MIRROR_CASCADE = frozenset({"illegal-gambling", "piracy", "parked-domains"})

# Sensitive categories (classification/confidence.SENSITIVE) the cascade may answer when listed in
# CATEGORY_LOCAL_CASCADE_SENSITIVE: a stricter gate than for ordinary ones, because a wrong label blocks a site.
SENSITIVE_THRESHOLD = 0.97     # the local confidence needed, and the one held-out precision is measured at
SENSITIVE_MIN_PRECISION = 0.99
SENSITIVE_MIN_SAMPLES = 100
SENSITIVE_AUDIT_RATE = 0.10    # share of such pages still sent to EVREN
# Licensed Turkish betting and lottery brands (Spor Toto, Milli Piyango, TJK and their dealers): "gambling", never
# "illegal-gambling". A page under one of these names, or a guess that leans at all towards legal gambling, goes
# to EVREN.
LICENSED_BETTING = ("nesine", "bilyoner", "misli", "iddaa", "tuttur", "oley", "birebin", "hipodrom", "sportoto",
                    "millipiyango", "altiliganyan", "ekuri", "tjk")
LEGAL_GAMBLING = "gambling"
LEGAL_LEAN = 0.01  # the share of the guess on legal gambling above which an illegal-gambling page goes to EVREN


def graduated_categories(
    metrics: dict | None,
    *,
    min_precision: float = 0.97,
    min_samples: int = 25,
    sensitive: Iterable[str] = (),
) -> set[str]:
    """Categories the cascade may answer: ordinary ones whose held-out precision at ``ALONE`` meets the gate, and
    the listed ``sensitive`` ones whose held-out precision at ``SENSITIVE_THRESHOLD`` meets the stricter one. None for
    a model that was set aside."""
    from classification.confidence import SENSITIVE

    if not metrics or metrics.get("set_aside"):
        return set()
    allowed = set(sensitive) & SENSITIVE
    graduated: set[str] = set()
    for cat, stats in (metrics.get("categories") or {}).items():
        if cat in SENSITIVE:
            if cat not in allowed:
                continue
            guessed = int(stats.get("strict_guessed") or 0)  # models trained before this release: none
            correct = int(stats.get("strict_correct") or 0)
            if guessed >= SENSITIVE_MIN_SAMPLES and (correct / guessed) >= SENSITIVE_MIN_PRECISION:
                graduated.add(cat)
            continue
        guessed = int(stats.get("alone_guessed") or 0)
        correct = int(stats.get("alone_correct") or 0)
        if guessed >= min_samples and (correct / guessed) >= min_precision:
            graduated.add(cat)
    return graduated


def licensed_name(name: str) -> bool:
    """A licensed betting or lottery brand in the domain name (or something passing for one)."""
    return any(brand in name for brand in LICENSED_BETTING)


def sensitive_answer_allowed(cat: str, conf: float, top: list[tuple[str, float]], name: str, scan_id: int) -> bool:
    """The extra checks for a sensitive category (after graduation): sure enough, not leaning towards legal
    gambling, not a licensed brand's name, and not in the larger audit sample."""
    if conf < SENSITIVE_THRESHOLD or _audit_sample(scan_id, SENSITIVE_AUDIT_RATE):
        return False
    if cat == "illegal-gambling" and (licensed_name(name)
                                      or any(c == LEGAL_GAMBLING and p >= LEGAL_LEAN for c, p in top)):
        return False
    return True


def _audit_sample(scan_id: int, rate: float) -> bool:
    """Deterministic per-scan audit roll so a fixed fraction still hits EVREN for continuous drift checks."""
    if rate <= 0:
        return False
    if rate >= 1:
        return True
    digest = hashlib.blake2b(f"yasmama-cascade-audit:{scan_id}".encode(), digest_size=4).digest()
    return (int.from_bytes(digest, "big") / 0xFFFFFFFF) < rate


def cascade_classify(
    session: Session,
    domain: Domain,
    scan: ScanResult,
    data,
    store,
    settings: Settings,
    *,
    taxonomy_version: str,
):
    """Try to classify ``scan`` locally with Yaş Mama (Faz 3). Returns ``(ProviderResult, LocalPrediction)`` or None.

    Falls back to None (call EVREN) whenever cascade is off, the domain is human-verified, has an active threat,
    came from a threat/lookalike watch source, has prompt-injection signals, fails the audit roll, or the local
    prediction is below ``local_cascade_threshold`` or not in ``graduated_categories``.
    """
    from ai_providers.prompting import detect_injection
    from ai_providers.schemas import ClassificationOutput, ProviderResult, ValidationStatus
    from database.models import ClassificationStatus, DataSource, DomainSourceRecord, ThreatIntelligence

    if not settings.local_cascade or store is None:
        return None
    if domain.classification_status == ClassificationStatus.VERIFIED:
        return None
    if data.not_fetched:
        return None
    if detect_injection(data.title, data.meta_description, data.text, data.html, *data.open_graph.values()):
        return None
    # Never bypass EVREN/human review for active threats or threat/lookalike discovery sources.
    has_threat = session.scalar(
        select(ThreatIntelligence.id)
        .where(ThreatIntelligence.domain_id == domain.id, ThreatIntelligence.is_active)
        .limit(1)
    )
    if has_threat is not None:
        return None
    watch_src = set(session.scalars(
        select(DataSource.slug)
        .join(DomainSourceRecord, DomainSourceRecord.source_id == DataSource.id)
        .where(DomainSourceRecord.domain_id == domain.id,
               DataSource.slug.in_(CASCADE_BLOCKED_SOURCES | {MIRROR_SOURCE}))
    ))
    if watch_src & CASCADE_BLOCKED_SOURCES:
        return None
    row = session.scalar(select(LocalModel).where(LocalModel.is_current))
    if row is None or row.object_key is None:
        return None
    graduated = graduated_categories(
        row.metrics,
        min_precision=settings.local_cascade_min_precision,
        min_samples=settings.local_cascade_min_samples,
        sensitive=settings.local_cascade_sensitive,
    )
    if MIRROR_SOURCE in watch_src:
        graduated &= MIRROR_CASCADE
    if not graduated:
        return None
    if _audit_sample(scan.id, settings.local_cascade_audit_rate):
        return None
    model = current(session, store)
    if model is None:
        return None

    started = time.monotonic()
    content = session.scalar(select(ExtractedContent).where(ExtractedContent.scan_result_id == scan.id))
    og = scan.open_graph or {}
    page = Page(
        host=_host(scan.final_url) or domain.normalized_domain,
        title=scan.page_title,
        description=scan.meta_description,
        text=content.text_excerpt if content else None,
        path=_path(scan.final_url),
        og_type=(og.get("og:type") or "")[:64] or None,
        og_site_name=(og.get("og:site_name") or "")[:200] or None,
        language=scan.language_hint,
        word_count=content.word_count if content else None,
        link_count=content.link_count if content else None,
    )
    if page.empty:
        return None
    top = model.predict([page])[0]
    cat, conf = top[0][0], round(float(top[0][1]), 3)
    if cat not in graduated or conf < settings.local_cascade_threshold:
        return None
    if cat in SENSITIVE and not sensitive_answer_allowed(cat, conf, top, domain.normalized_domain, scan.id):
        return None
    latency_ms = max(1, int((time.monotonic() - started) * 1000))
    output = ClassificationOutput(
        domain=domain.normalized_domain,
        primary_category=cat,
        secondary_categories=[],
        risk_categories=[],
        confidence=conf,
        description=f"Local cascade classification by Yaş Mama ({model.version}).",
        evidence=[],
        requires_human_review=False,
    )
    result = ProviderResult(
        provider=CASCADE_PROVIDER,
        model=model.version,
        prompt_version="yasmama-cascade-v1",
        taxonomy_version=taxonomy_version,
        status=ValidationStatus.VALID,
        output=output,
        raw_json={
            "cascade": True,
            "threshold": settings.local_cascade_threshold,
            "top": [[c, round(float(p), 3)] for c, p in top],
        },
        input_tokens=0,
        output_tokens=0,
        latency_ms=latency_ms,
    )
    guess = LocalPrediction(
        domain_id=scan.domain_id,
        scan_result_id=scan.id,
        ai_prediction_id=None,
        model_version=model.version,
        primary_category_id=cat,
        confidence=conf,
        top=[[c, round(float(p), 3)] for c, p in top],
    )
    return result, guess


# --------------------------------------------------------------------------- report


def _pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f} %" if whole else "-"


def report(session: Session, settings: Settings, now: datetime | None = None, days: int = 30) -> str:
    now = now or datetime.now(UTC)
    model = session.scalar(select(LocalModel).where(LocalModel.is_current))
    out = ["# Yaş Mama (local classifier, shadow mode)", ""]
    if model is None:
        return "\n".join(out + ["No model trained yet: `python -m classification.yasmama train` in the worker.", ""])
    m = model.metrics
    cal_note = ""
    if m.get("temperature") is not None:
        cal_note = f"; v{m.get('format_version', 1)}, T={m['temperature']}"
        if m.get("ece") is not None:
            cal_note += f", ECE={m['ece']}"
    out += [
        f"Model `{model.version}`, trained {model.trained_at:%Y-%m-%d %H:%M} UTC on {model.train_examples} pages "
        f"({'people and confident AI answers' if m.get('ai_labels') else 'people only'}); "
        f"{model.test_examples} held-out pages{cal_note}; {m.get('seconds')} s, "
        f"peak memory {m.get('peak_memory_mb')} MB.",
        "",
    ]
    if m.get("set_aside"):
        out += [f"Set aside, it answers nothing alone ({m['set_aside']}).", ""]
    names = {"human": "people's labels", "ai": "confident AI labels"}
    # JSONB does not keep key order (it sorts keys by length), so the order is set here
    groups = m.get("groups", {})
    for group, s in ((g, groups[g]) for g in names if g in groups):
        out += [f"## Held-out pages with {names[group]}: {s['correct']}/{s['pages']} right "
                f"({_pct(s['correct'], s['pages'])})", "",
                "| model confidence ≥ | answers alone | right when it answers |", "|---|---|---|"]
        for t, v in sorted(s["thresholds"].items(), key=lambda kv: float(kv[0])):
            out.append(f"| {t} | {v['answered']} ({_pct(v['answered'], s['pages'])}) | "
                       f"{v['correct']}/{v['answered']} ({_pct(v['correct'], v['answered'])}) |")
        out.append("")
    if m.get("categories"):
        out += [f"## Per category (held-out, ≥ {MIN_PER_CATEGORY_REPORT} pages)", "",
                f"| category | pages | recall | precision | ≥ {ALONE} precision | ≥ {SENSITIVE_THRESHOLD} precision |",
                "|---|---|---|---|---|---|"]
        for c, v in sorted(m["categories"].items()):
            alone_p = _pct(v.get("alone_correct", 0), v.get("alone_guessed", 0))
            strict_p = _pct(v.get("strict_correct", 0), v.get("strict_guessed", 0))
            out.append(f"| {c} | {v['pages']} | {_pct(v['correct'], v['pages'])} | "
                       f"{_pct(v['correct'], v['guessed'])} | {alone_p} ({v.get('alone_guessed', 0)}) | "
                       f"{strict_p} ({v.get('strict_guessed', 0)}) |")
        out.append("")
    if m.get("too_small"):
        out += [f"Too few pages to learn (< {settings.local_min_examples}): " + ", ".join(m["too_small"]), ""]

    s = live(session, settings, now=now, days=days)
    out += [f"## Live, last {days} days: agreement with confident AI answers ({s['compared']} pages)", ""]
    if s["compared"]:
        out += ["| local confidence ≥ | would answer alone | agrees with the AI |", "|---|---|---|"]
        for row in s["thresholds"]:
            out.append(f"| {row['threshold']} | {row['answered']} ({_pct(row['answered'], s['compared'])}) | "
                       f"{row['agree']}/{row['answered']} ({_pct(row['agree'], row['answered'])}) |")
        out.append("")
        out += [f"### Per day (Türkiye time; alone = local confidence ≥ {ALONE})", "",
                "| day | model | guesses | compared | agrees | alone | right alone |", "|---|---|---|---|---|---|---|"]
        for d in reversed(s["daily"]):
            out.append(f"| {d['day']} | {', '.join(d['models'])} | {d['guesses']} | {d['compared']} | "
                       f"{d['agree']} ({_pct(d['agree'], d['compared'])}) | {d['alone']} | "
                       f"{d['alone_agree']} ({_pct(d['alone_agree'], d['alone'])}) |")
        out.append("")
    p = s["people"]
    out += [f"## Live: pages a person decided after the guess: {p['agree']}/{p['decided']} agree "
            f"({_pct(p['agree'], p['decided'])})", ""]
    return "\n".join(out)


def _confident(settings: Settings):
    """SQL: the joined AI answer is valid and as sure as publication asks (so its category can be compared with)."""
    ordinary = settings.confidence_auto_approve_ordinary or settings.confidence_auto_approve
    least = case((AIPrediction.primary_category_id.in_(SENSITIVE), settings.confidence_auto_approve), else_=ordinary)
    return (AIPrediction.validation_status == ValidationStatus.VALID) & (AIPrediction.confidence >= least)


def live(session: Session, settings: Settings, *, now: datetime | None = None, days: int = 30) -> dict:
    """Shadow guesses of the last ``days`` days (Türkiye days, today included) against the AI and against people.
    Guesses the cascade published itself are left out: they have no AI answer to compare with.

    ``compared`` counts guesses next to a valid AI answer at or above the publication confidence (``confidence_auto_approve``
    for sensitive categories, ``confidence_auto_approve_ordinary`` otherwise); only those count as agreement."""
    now = now or datetime.now(UTC)
    zone = timezone(timedelta(hours=settings.app_utc_offset_hours))
    since = local_midnight(now, settings.app_utc_offset_hours) - timedelta(days=days - 1)
    rows = session.execute(
        select(LocalPrediction.created_at, LocalPrediction.model_version, LocalPrediction.primary_category_id,
               LocalPrediction.confidence, AIPrediction.primary_category_id.label("ai"), _confident(settings))
        .outerjoin(AIPrediction, AIPrediction.id == LocalPrediction.ai_prediction_id)
        # a cascade guess points at its own answer, not at the AI's: comparing them would always agree
        .where(LocalPrediction.created_at >= since, AIPrediction.provider.is_distinct_from(CASCADE_PROVIDER))
        .order_by(LocalPrediction.created_at)).all()
    days_out: dict[str, dict] = {}
    pairs: list[tuple[str, float, str]] = []
    for created, version, mine, p, ai, confident in rows:
        day = created.astimezone(zone).date().isoformat()  # the driver may hand back any offset
        d = days_out.setdefault(day, {"day": day, "models": [], "guesses": 0, "compared": 0, "agree": 0,
                                      "alone": 0, "alone_agree": 0})
        d["guesses"] += 1
        if version not in d["models"]:
            d["models"].append(version)
        if not confident:
            continue
        p = float(p)
        pairs.append((mine, p, ai))
        d["compared"] += 1
        d["agree"] += mine == ai
        if p >= ALONE:
            d["alone"] += 1
            d["alone_agree"] += mine == ai
    thresholds = []
    for t in (0.0, *THRESHOLDS):
        answered = [(mine, ai) for mine, p, ai in pairs if p >= t]
        thresholds.append({"threshold": t, "answered": len(answered),
                           "agree": sum(mine == ai for mine, ai in answered)})
    decided = session.execute(
        select(LocalPrediction.primary_category_id, DomainCategory.category_id)
        .join(DomainCategory, DomainCategory.domain_id == LocalPrediction.domain_id)
        .where(LocalPrediction.created_at >= since, DomainCategory.is_primary, DomainCategory.valid_to.is_(None),
               DomainCategory.origin.in_([AssignmentOrigin(o) for o in TRUSTED]),
               DomainCategory.valid_from > LocalPrediction.created_at)).all()
    return {"since": since.date().isoformat(), "compared": len(pairs), "thresholds": thresholds,
            "daily": list(days_out.values()),
            "people": {"decided": len(decided), "agree": sum(mine == final for mine, final in decided)}}


# --------------------------------------------------------------------------- command line


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m classification.yasmama", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("train", help="snapshot the labels, train and store a model (no AI calls)")
    p = sub.add_parser("report", help="held-out scores and live shadow agreement (Markdown)")
    p.add_argument("--days", type=int, default=30, help="live window (default 30)")
    p = sub.add_parser("use", help="make a model whose weights are still kept the current one")
    p.add_argument("version", help="e.g. 20261208-054708")
    args = parser.parse_args(argv)

    from common.config import get_settings
    from database.session import session_factory

    settings = get_settings()
    if args.command == "train":
        from crawler.storage import S3Store

        result = train_apart(session_factory(), S3Store(settings), settings)
        if isinstance(result, str):
            print(result, file=sys.stderr)
            return 1
        print(f"trained {result.weights.version}: {result.train_examples} pages, {result.test_examples} held out")
        if result.set_aside:
            print(f"set aside, the model in use stays ({result.set_aside})")
    with session_factory()() as session, session.begin():
        if args.command == "use" and (why := use(session, args.version)):
            print(why, file=sys.stderr)
            return 1
        print(report(session, settings, days=getattr(args, "days", 30)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
