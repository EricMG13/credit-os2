"""Description fallback dates must remain distinct from publication metadata."""

from __future__ import annotations

from datetime import UTC, datetime

from deploy_workflow.signal.feeds import parse_feed


def test_description_dates_are_used_only_for_leading_publication_date() -> None:
    feed = b"""<?xml version="1.0"?>
<rss version="2.0"><channel><title>Regulators</title>
<item><title>Deadline prose</title><link>https://example.org/deadline</link>
<description>Comments must be filed by 18 November 2026.</description></item>
<item><title>Multiple dates</title><link>https://example.org/multiple</link>
<description>Consultation opened 4 November 2026 and closes 18 November 2026.</description></item>
<item><title>Leading English date</title><link>https://example.org/english</link>
<description>18 November 2026 - Guidelines published.</description></item>
<item><title>Leading German date</title><link>https://example.org/german</link>
<description>18.11.2026 - Pressemitteilung zur Netzagentur.</description></item>
<item><title>Declared namespace date</title><link>https://example.org/dc</link>
<dc:date xmlns:dc="http://purl.org/dc/elements/1.1/">2026-11-19T08:00:00Z</dc:date>
<description>18 November 2026 - Description fallback date.</description></item>
<item><title>Declared RSS date</title><link>https://example.org/pub</link>
<pubDate>Thursday, November 12, 2026 - 10:05</pubDate>
<description>18 November 2026 - Description fallback date.</description></item>
</channel></rss>"""
    entries = parse_feed(feed)

    assert [entry.published for entry in entries] == [
        None,
        None,
        datetime(2026, 11, 18, 0, 0, tzinfo=UTC),
        datetime(2026, 11, 18, 0, 0, tzinfo=UTC),
        datetime(2026, 11, 19, 8, 0, tzinfo=UTC),
        datetime(2026, 11, 12, 10, 5, tzinfo=UTC),
    ]


def test_publication_dateline_is_distinct_from_consultation_deadline() -> None:
    feed = b"""<rss version="2.0"><channel><title>Regulatory consultations</title>
<item><title>Comments on the draft guidelines</title>
<link>https://example.org/comments</link>
<description>18 November 2026 is the deadline for comments on the draft guidelines.</description>
</item>
<item><title>Regulator publishes the draft guidelines</title>
<link>https://example.org/guidelines</link>
<description>4 November 2026 - Draft guidelines published.
Submit comments by 18 November 2026.</description>
</item>
<item><title>Regulator publishes final guidelines</title>
<link>https://example.org/guidelines/final</link>
<description>19 November 2026 - Final guidelines published.</description>
</item>
</channel></rss>"""
    assert [entry.published for entry in parse_feed(feed)] == [
        None,
        datetime(2026, 11, 4, tzinfo=UTC),
        datetime(2026, 11, 19, tzinfo=UTC),
    ]


def test_publication_dateline_is_distinct_from_consultation_date_range() -> None:
    feed = """<rss version="2.0"><channel><title>Regulatory consultations</title>
<item><title>Public consultation</title><link>https://example.org/consultation</link>
<description>4 November 2026 – 18 November 2026 public consultation period.</description></item>
<item><title>Guidelines published</title><link>https://example.org/guidelines</link>
<description>4 November 2026 – Draft guidelines published.
Submit comments by 18 November 2026.</description></item>
</channel></rss>""".encode()

    assert [entry.published for entry in parse_feed(feed)] == [
        None,
        datetime(2026, 11, 4, tzinfo=UTC),
    ]


def test_bis_rss1_description_date_fallback_remains_supported() -> None:
    feed = b"""<?xml version="1.0" encoding="UTF-8"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns="http://purl.org/rss/1.0/">
  <channel rdf:about="https://www.bis.org/"><title>BIS Working Papers</title>
  <link>https://www.bis.org/</link></channel>
  <item rdf:about="https://www.bis.org/publ/work2.htm">
    <title>Fallback about link</title><description>18 November 2026 summary text.</description>
  </item>
</rdf:RDF>"""
    entries = parse_feed(feed)
    assert len(entries) == 1
    assert entries[0].link == "https://www.bis.org/publ/work2.htm"
    assert entries[0].published == datetime(2026, 11, 18, 0, 0, tzinfo=UTC)
