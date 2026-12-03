import json
import re


def test_row_counts(con):
    assert con.execute("SELECT count(*) FROM dim_product").fetchone()[0] == 14
    assert con.execute("SELECT count(*) FROM dim_channel").fetchone()[0] == 3
    assert con.execute("SELECT count(*) FROM dim_calendar").fetchone()[0] == 730
    n_promos = con.execute("SELECT count(*) FROM fact_promo").fetchone()[0]
    assert 50 <= n_promos <= 70
    n_sales = con.execute("SELECT count(*) FROM fact_daily_sales").fetchone()[0]
    assert n_sales > 20_000
    # One row per SKU x channel x day at most.
    dup = con.execute(
        "SELECT count(*) FROM (SELECT date, sku, channel_id, count(*) n FROM fact_daily_sales "
        "GROUP BY ALL HAVING n > 1)"
    ).fetchone()[0]
    assert dup == 0


def test_no_negative_units(con):
    row = con.execute(
        "SELECT min(units), min(returns_units), min(gross_revenue), "
        "sum(CASE WHEN returns_units > units THEN 1 ELSE 0 END) FROM fact_daily_sales"
    ).fetchone()
    assert row[0] >= 0 and row[1] >= 0 and row[2] >= 0 and row[3] == 0


def test_funding_shares_add_to_one(con):
    bad = con.execute(
        "SELECT promo_id FROM fact_promo "
        "WHERE abs(banana_share + vendor_share + platform_share - 1) > 1e-9"
    ).fetchall()
    assert bad == []
    own = con.execute(
        "SELECT count(*) FROM fact_promo WHERE channel_id = 'BSO' AND banana_share < 1"
    ).fetchone()[0]
    assert own == 0


def test_discounts_in_range_and_within_policy(con):
    row = con.execute("SELECT min(discount_pct), max(discount_pct) FROM fact_promo").fetchone()
    assert row[0] >= 0.05 and row[1] <= 0.25


def test_promo_rows_carry_the_discount(con):
    bad = con.execute(
        """
        SELECT count(*) FROM fact_daily_sales s JOIN fact_promo p
          ON s.sku = p.sku AND s.channel_id = p.channel_id
         AND s.date BETWEEN p.start_date AND p.end_date
        WHERE abs(s.net_price - s.list_price * (1 - p.discount_pct)) > 0.01
        """
    ).fetchone()[0]
    assert bad == 0


def test_ground_truth_has_losing_volume_promos(data_dir):
    truth = json.loads((data_dir / "ground_truth.json").read_text(encoding="utf-8"))
    assert truth["elasticity_by_category"]["Phone"] == -1.2
    assert len(truth["loses_money_despite_volume"]) >= 3


def _parse(doc: str) -> dict:
    facts = dict(re.findall(r"^- ([A-Za-z ]+): (.+)$", doc, flags=re.M))
    return facts


def test_documents_agree_with_data(data_dir, con):
    docs = sorted((data_dir / "docs").glob("REV-*.md"))
    assert len(docs) >= 20
    assert len(list((data_dir / "docs").glob("*.md"))) >= 28
    for path in docs[:: max(1, len(docs) // 5)][:5]:
        text = path.read_text(encoding="utf-8")
        assert text.startswith("---\n")
        assert "access_level:" in text
        facts = _parse(text)
        pid = facts["Promo"]
        p = con.execute(
            "SELECT sku, start_date, end_date, discount_pct, banana_share FROM fact_promo "
            "WHERE promo_id = ?",
            [pid],
        ).fetchone()
        assert facts["Discount"] == f"{p[3]:.0%}"
        assert facts["Dates"] == f"{p[1]} to {p[2]}"
        assert facts["Funding"].startswith(f"Banana {p[4]:.0%}")
        units = con.execute(
            "SELECT sum(s.units) FROM fact_daily_sales s JOIN fact_promo p "
            "ON s.sku = p.sku AND s.channel_id = p.channel_id "
            "AND s.date BETWEEN p.start_date AND p.end_date WHERE p.promo_id = ?",
            [pid],
        ).fetchone()[0]
        assert facts["Units sold during the promo"] == f"{int(units):,}"
