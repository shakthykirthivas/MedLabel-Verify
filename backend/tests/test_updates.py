import time

import pytest

import ai_extractor
import updates

HTML = """
<html><body>
<a href="/medical-devices/new-udi-guidance">FDA issues new UDI labelling guidance for devices</a>
<a href="https://evil.example.com/fake">Totally official looking medical device update</a>
<a href="https://www.fda.gov.evil.com/x">Lookalike host medical device notice</a>
<a href="#top">Back to the top of the page</a>
<a href="/short">Hi</a>
<a href="/medical-devices/new-udi-guidance">FDA issues new UDI labelling guidance for devices</a>
<a href="/files/notice.pdf">Public notice on medical device labelling (PDF)</a>
</body></html>
"""
FDA = ("fda.gov",)


@pytest.fixture(autouse=True)
def clean_cache(monkeypatch):
    updates._cache["data"], updates._cache["at"] = None, 0.0
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    yield
    updates._cache["data"], updates._cache["at"] = None, 0.0


def test_extract_links_keeps_only_official_hosts_and_dedupes():
    links = updates.extract_links(HTML, "https://www.fda.gov/medical-devices/news", FDA)
    urls = [l["url"] for l in links]
    assert urls == ["https://www.fda.gov/medical-devices/new-udi-guidance",
                    "https://www.fda.gov/files/notice.pdf"]


def test_host_allowed_rejects_lookalikes_and_bad_schemes():
    assert updates.host_allowed("https://www.fda.gov/x", FDA)
    assert updates.host_allowed("https://fda.gov/x", FDA)
    assert not updates.host_allowed("https://fda.gov.evil.com/x", FDA)
    assert not updates.host_allowed("https://notfda.gov/x", FDA)
    assert not updates.host_allowed("javascript:alert(1)", FDA)
    assert not updates.host_allowed("ftp://fda.gov/x", FDA)


def test_page_text_skips_scripts_and_nav():
    html = "<nav>Menu</nav><script>var x=1</script><p>Real   content here</p>"
    assert updates.page_text(html) == "Real content here"


def test_pick_links_ignores_numbers_that_are_not_in_the_list(monkeypatch):
    links = [{"title": f"Medical device update number {i}", "url": f"https://fda.gov/{i}"} for i in range(5)]
    monkeypatch.setattr(updates, "_gemini_json", lambda s, u, timeout=40.0: {"picks": [2, 99, "x", 2, 0, 4]})
    assert updates.pick_links(links) == [links[1], links[3]]


def test_pick_links_without_ai_uses_the_first_links(monkeypatch):
    links = [{"title": f"Medical device update number {i}", "url": f"https://fda.gov/{i}"} for i in range(5)]

    def boom(*a, **k):
        raise ai_extractor.AIError("no_key")
    monkeypatch.setattr(updates, "_gemini_json", boom)
    assert updates.pick_links(links) == links[:3]


def test_summarise_falls_back_to_the_official_title(monkeypatch):
    def boom(*a, **k):
        raise ai_extractor.AIError("rate_limited")
    monkeypatch.setattr(updates, "_gemini_json", boom)
    monkeypatch.setattr(updates, "_fetch", lambda url, timeout=15.0: "<p>text</p>")
    out = updates.summarise([{"title": "Official title of the update", "url": "https://fda.gov/a"}])
    assert out[0]["summary"] == "Official title of the update" and out[0]["ai_summary"] is False


def test_summarise_uses_ai_text_and_skips_pdf_download(monkeypatch):
    fetched = []
    monkeypatch.setattr(updates, "_fetch", lambda url, timeout=15.0: fetched.append(url) or "<p>body</p>")
    monkeypatch.setattr(updates, "_gemini_json",
                        lambda s, u, timeout=40.0: {"items": [{"summary": "Two short lines.", "date": "2026-12-17"}, {"summary": "x" * 1000, "date": "yesterday"}]})
    items = [{"title": "A web page title here", "url": "https://fda.gov/a"},
             {"title": "A pdf notice title here", "url": "https://fda.gov/a.pdf"}]
    out = updates.summarise(items)
    assert fetched == ["https://fda.gov/a"]
    assert out[0]["summary"] == "Two short lines." and out[0]["ai_summary"]
    assert out[0]["date"] == "2026-12-17" and out[1]["date"] == ""      # only a real YYYY-MM-DD is kept
    assert len(out[1]["summary"]) == updates.SUMMARY_MAX_CHARS


def _fake_world(monkeypatch, fail=()):
    def fake_fetch(url, timeout=15.0):
        for s in updates.SOURCES:
            if url == s["url"] and s["id"] in fail:
                raise TimeoutError()
        host = url.split("/")[2]
        return f'<a href="https://{host}/news/item-one">Medical device labelling notice number one</a>'
    monkeypatch.setattr(updates, "_fetch", fake_fetch)


def test_get_updates_collects_every_source_and_reports_errors(monkeypatch):
    _fake_world(monkeypatch, fail=("CDSCO",))
    data = updates.get_updates()
    assert {i["source"] for i in data["items"]} == {"FDA", "MHRA", "PMDA"}
    assert data["errors"] == {"CDSCO": "timeout"}
    assert all(i["url"].split("/")[2].endswith(("fda.gov", "gov.uk", "pmda.go.jp")) for i in data["items"])


def test_get_updates_caches_and_refresh_is_rate_limited(monkeypatch):
    _fake_world(monkeypatch)
    calls = []
    real = updates.fetch_source
    monkeypatch.setattr(updates, "fetch_source", lambda s: calls.append(s["id"]) or real(s))
    updates.get_updates()
    assert len(calls) == 4
    assert updates.get_updates()["cached"] is True
    assert updates.get_updates(refresh=True)["cached"] is True      # less than a minute old
    updates._cache["at"] = time.time() - 120
    assert updates.get_updates(refresh=True)["cached"] is False
    assert len(calls) == 8


def test_all_failures_are_not_cached(monkeypatch):
    def down(url, timeout=15.0):
        raise OSError("offline")
    monkeypatch.setattr(updates, "_fetch", down)
    data = updates.get_updates()
    assert data["items"] == [] and set(data["errors"]) == {"FDA", "MHRA", "CDSCO", "PMDA"}
    assert updates._cache["data"] is None


def test_updates_endpoint(monkeypatch):
    from fastapi.testclient import TestClient
    import main
    _fake_world(monkeypatch)
    with TestClient(main.app) as client:
        body = client.get("/updates").json()
    assert body["items"] and "updated_at" in body and body["ai"] is False


def test_source_with_no_relevant_links_reports_it(monkeypatch):
    monkeypatch.setattr(updates, "_fetch", lambda url, timeout=15.0:
                        '<a href="https://fda.gov/about">About the agency and its history</a>')
    monkeypatch.setattr(updates, "_gemini_json", lambda s, u, timeout=40.0: {"picks": []})
    res = updates.fetch_source(updates.SOURCES[0])
    assert res == {"items": [], "error": "no_recent_device_updates_found"}


def test_certificate_errors_are_reported_not_ignored(monkeypatch):
    import ssl
    import urllib.error

    def bad(url, timeout=15.0):
        raise urllib.error.URLError(ssl.SSLCertVerificationError("certificate verify failed"))
    monkeypatch.setattr(updates, "_fetch", bad)
    res = updates.fetch_source(updates.SOURCES[0])
    assert res["items"] == [] and "SSLCertVerificationError" in res["error"]


def test_short_link_text_uses_the_title_before_it():
    html = ('<li>Draft guidance for in-vitro diagnostic medical devices <a href="/files/g.pdf">PDF</a></li>'
            '<li>Another notice about labelling of devices <a href="/files/h.pdf">View</a></li>')
    links = updates.extract_links(html, "https://cdsco.gov.in/x/", ("cdsco.gov.in",))
    assert [l["title"] for l in links] == ["Draft guidance for in-vitro diagnostic medical devices",
                                           "Another notice about labelling of devices"]


def test_extra_pages_are_merged_and_a_bad_extra_page_is_ignored(monkeypatch):
    src = {"id": "X", "name": "X", "url": "https://gov.uk/a", "more_urls": ["https://gov.uk/b", "https://gov.uk/c"],
           "hosts": ("gov.uk",)}
    pages = {"https://gov.uk/a": '<a href="/one">Medical device notice number one</a>',
             "https://gov.uk/b": '<a href="/two">Medical device notice number two</a>'
                                 '<a href="/one">Medical device notice number one</a>'}

    def fake(url, timeout=15.0):
        if url in pages:
            return pages[url]
        raise OSError("down")
    seen = {}
    monkeypatch.setattr(updates, "_fetch", fake)
    monkeypatch.setattr(updates, "pick_links", lambda links, n=3: seen.setdefault("links", links) and links)
    monkeypatch.setattr(updates, "summarise", lambda items: [{**i, "summary": "s", "ai_summary": True, "date": ""} for i in items])
    res = updates.fetch_source(src)
    assert [l["url"] for l in seen["links"]] == ["https://gov.uk/one", "https://gov.uk/two"]
    assert res["error"] is None and len(res["items"]) == 2