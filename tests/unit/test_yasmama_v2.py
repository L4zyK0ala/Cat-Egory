import io
import json
import random
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from classification import yasmama
from classification.yasmama import Page, Weights, fit, select_examples
from common.config import Settings

WORDS = {
    "news": "haber son dakika gündem ekonomi spor manşet köşe yazarı gazete breaking news headlines",
    "e-commerce": "sepet ürün kargo indirim satın al fiyat ödeme kampanya shop cart checkout order",
    "parked-domains": "this domain is for sale buy this domain parked courtesy registrar godaddy sedo",
}


def _make_corpus(per_class=25, seed=7):
    rng = random.Random(seed)
    pages, labels = [], []
    for cat, vocab in WORDS.items():
        toks = vocab.split()
        for i in range(per_class):
            text = " ".join(rng.choice(toks) for _ in range(35))
            pages.append(
                Page(
                    host=f"{cat}-{i}.com.tr" if cat != "parked-domains" else f"park{i}.xyz",
                    title=f"{cat} page {i}",
                    description=f"about {cat}",
                    text=text,
                    path="/urun/detay" if cat == "e-commerce" else ("/haber/son-dakika" if cat == "news" else None),
                    og_type="product" if cat == "e-commerce" else ("article" if cat == "news" else None),
                    language="tr" if cat != "parked-domains" else "en",
                    word_count=400 if cat != "parked-domains" else 8,
                    link_count=40 if cat != "parked-domains" else 1,
                )
            )
            labels.append(cat)
    return pages, labels


def test_v2_model_calibrates_temperature_and_roundtrips_without_pickle():
    pages, labels = _make_corpus(per_class=25)
    model = fit(pages, labels, [1.0] * len(pages), version="v2-test", text_chars=2000)
    assert model.format_version == 2
    assert 0.3 <= model.temperature <= 4.0

    probes = [
        Page(host="x.com.tr", title="Son dakika", text="haber gündem gazete manşet", og_type="article", word_count=500),
        Page(host="shop.com.tr", title="Sepet", text="ürün kargo indirim fiyat", path="/urun/1", og_type="product"),
        Page(host="forsale.xyz", title="Domain for sale", text="buy this domain parked", word_count=6, link_count=0),
    ]
    preds = model.predict(probes)
    assert [p[0][0] for p in preds] == ["news", "e-commerce", "parked-domains"]
    assert all(np.isfinite(prob) and 0 < prob <= 1 for row in preds for _, prob in row)

    reloaded = Weights.from_bytes(model.to_bytes())
    assert reloaded.format_version == 2 and reloaded.temperature == pytest.approx(model.temperature)
    assert [p[0][0] for p in reloaded.predict(probes)] == ["news", "e-commerce", "parked-domains"]


def test_legacy_v1_archive_loads_and_predicts_cleanly():
    # Simulate an older v1 .npz without temperature or format_version in meta
    pages, labels = _make_corpus(per_class=5)
    x = yasmama.counts(pages, 1000, format_version=1)
    idf = np.ones(x.shape[1], dtype=np.float32)
    coef = np.zeros((3, x.shape[1]), dtype=np.float16)
    intercept = np.array([0.5, 0.1, -0.2], dtype=np.float32)
    buf = io.BytesIO()
    np.savez_compressed(
        buf,
        classes=np.array(["e-commerce", "news", "parked-domains"]),
        idf=idf,
        coef=coef,
        intercept=intercept,
        meta=np.array(json.dumps({"version": "20261120-000000", "text_chars": 1000, "features": int(x.shape[1])})),
    )
    loaded = Weights.from_bytes(buf.getvalue())
    assert loaded.format_version == 1 and loaded.temperature == 1.0
    [[(best, prob), *_]] = loaded.predict([Page(host="a.com", text="sepet")])
    assert best == "e-commerce" and 0 < prob < 1


def test_select_examples_preserves_humans_and_rare_categories():
    now = datetime(2026, 11, 29, tzinfo=UTC)
    rows = []
    idx = 1
    # 5 old human labels (must ALL be preserved)
    for i in range(5):
        rows.append(SimpleNamespace(id=idx, label="tobacco", origin="human", updated_at=now - timedelta(days=90 + i)))
        idx += 1
    # 4 old AI labels in a rare category (must ALL be preserved)
    for i in range(4):
        rows.append(SimpleNamespace(id=idx, label="weapons", origin="ai", updated_at=now - timedelta(days=60 + i)))
        idx += 1
    # 50 brand-new AI labels in a giant category (trimmed to fit limit)
    for i in range(50):
        rows.append(SimpleNamespace(id=idx, label="news", origin="ai", updated_at=now - timedelta(minutes=i)))
        idx += 1

    picked = select_examples(rows, limit=20)
    assert len(picked) == 20
    assert sum(1 for e in picked if e.origin == "human") == 5
    assert sum(1 for e in picked if e.label == "weapons") == 4
    assert sum(1 for e in picked if e.label == "news") == 11


def test_min_ai_confidence_matches_policy():
    s = Settings(_env_file=None, confidence_auto_approve=0.90, confidence_auto_approve_ordinary=0.80)
    assert yasmama._min_ai_confidence("news", s) == 0.80
    assert yasmama._min_ai_confidence("illegal-gambling", s) == 0.90
    assert yasmama._min_ai_confidence("adult-content", s) == 0.90
    strict = Settings(_env_file=None, confidence_auto_approve=0.90, confidence_auto_approve_ordinary=None)
    assert yasmama._min_ai_confidence("news", strict) == 0.90
