"""guard.json: the browser extension's list, as hashed prefixes (Guard 0.2) or plain names (Guard 0.3+)."""
import hashlib

from sqlalchemy.orm import Session

from classification.engine import record_threats
from tests.integration.test_classification import domain, make_scan


def test_the_same_list_as_prefixes_or_names(engine, clean, client):
    make_scan(engine, "garanti-giris.example.com")
    with Session(engine) as s, s.begin():
        record_threats(s, s.merge(domain(engine, "garanti-giris.example.com")), ["phishing"])
    old = client.get("/api/v1/feeds/guard.json").json()
    new = client.get("/api/v1/feeds/guard.json", params={"format": "domains"}).json()
    assert old["prefixes"] == [hashlib.sha256(b"garanti-giris.example.com").hexdigest()[:16]] and "domains" not in old
    assert new["domains"] == ["garanti-giris.example.com"] and "prefixes" not in new
    assert old["count"] == new["count"] == 1 and new["profile"] == "security" and new["license"] == "CC0-1.0"
    r = client.get("/api/v1/feeds/guard.json", params={"format": "domains"})
    assert client.get("/api/v1/feeds/guard.json", params={"format": "domains"},
                      headers={"If-None-Match": r.headers["etag"]}).status_code == 304
    assert client.get("/api/v1/feeds/guard.json", params={"format": "csv"}).status_code == 422
