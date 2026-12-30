"""Isolated functional tests: test orders never send mails or Pushover."""
import json

import pytest
import yaml
from app.app import load_catalog


def client(test_app):
    return test_app.app.test_client()


def make_order(c, lines, mode="self", buyer="Demo Käufer", csrf=True):
    c.get("/")
    with c.session_transaction() as sess:
        token = sess["csrf_token"]
    return c.post("/", data={
        "csrf_token": token if csrf else "invalid",
        "name": buyer,
        "order_type": mode,
        "cart": json.dumps(lines),
    }, follow_redirects=True)


def line(sku="000005-0001", size="M", qty=1, payment="self"):
    return {"sku": sku, "size": size, "qty": qty, "payment": payment}


def orders(test_app):
    path = test_app.orders_dir / "pending.yml"
    return yaml.safe_load(path.read_text()) if path.exists() else {}


def test_catalog_is_complete(test_app):
    catalog = load_catalog()
    expected = {"000005-0001", "S00542-0358", "S00644-0544", "000016-P093",
                "000017-0001", "000018-0001", "S00550-0027", "000076-0027",
                "000019-0001", "000020-0001"}
    assert {p["sku"] for p in catalog} == expected
    assert len(catalog) == 10
    assert [p["sku"] for p in catalog if p["new_member"]] == ["000005-0001"]
    for p in catalog:
        assert client(test_app).get("/static/" + p["image"]).status_code == 200
        assert p["sizes"]
    response = client(test_app).get("/")
    assert response.status_code == 200
    assert b"Vereinskleidung" in response.data
    assert response.headers["Cache-Control"] == "no-store"


def test_self_order_multiple_variants_and_overview(test_app):
    c = client(test_app)
    response = make_order(c, [line(qty=2), line(size="XL"), line("S00550-0027", "S", 3)])
    assert response.status_code == 200
    assert b"Danke" in response.data
    assert "Cookie" in response.vary
    stored = orders(test_app)["Selbstzahler"]
    assert stored["PANAMA+ (000005-0001)"]["M"]["Rauchgrau (13007)"]["Demo Käufer"] == 2
    assert stored["PANAMA+ (000005-0001)"]["XL"]["Rauchgrau (13007)"]["Demo Käufer"] == 1
    assert stored["AMALFI (S00550-0027)"]["S"]["Weiß (00000)"]["Demo Käufer"] == 3
    overview = c.get("/uebersicht")
    assert b"PANAMA+" in overview.data
    assert b"Selbstzahler" in overview.data
    assert overview.headers["Cache-Control"] == "no-store"


def test_new_member_one_jacket_only(test_app):
    response = make_order(client(test_app), [line(size="5XL", payment="club")], mode="club")
    assert response.status_code == 200
    assert b"Danke" in response.data
    assert orders(test_app)["Vereinskosten"]["PANAMA+ (000005-0001)"]["5XL"]["Rauchgrau (13007)"]["Demo Käufer"] == 1


@pytest.mark.parametrize("lines,mode", [
    ([line(qty=2, payment="club")], "club"),
    ([line(payment="club"), line(size="S", payment="club")], "club"),
    ([line("S00550-0027", "M", payment="club")], "club"),
    ([line("unknown")], "self"),
    ([line("000018-0001", "5XL")], "self"),
    ([line("000016-P093", "M")], "self"),
    ([line(qty=-1)], "self"),
    ([line(qty=1.5)], "self"),
    ([line(qty=True)], "self"),
    ([line(qty=51)], "self"),
    ([line(qty=30), line(size="S", qty=30)], "self"),
    ([{}], "self"),
    ([], "self"),
    ([line()], "bogus"),
    ([dict(line(), color="arbitrary")], "self"),
    ([dict(line(), payment="unknown")], "self"),
    ([line(payment="club"), line(size="S", payment="club"), line("S00550-0027")], "self"),
    ([{"sku":"000005-0001","size":"M","qty":1}], "self"),
])
def test_invalid_checkout_writes_nothing(test_app, lines, mode):
    assert make_order(client(test_app), lines, mode=mode).status_code == 400
    assert orders(test_app) == {}


def test_csrf_required(test_app):
    assert make_order(client(test_app), [line()], csrf=False).status_code == 400
    assert orders(test_app) == {}


def test_name_required(test_app):
    assert make_order(client(test_app), [line()], buyer=" ").status_code == 400
    assert orders(test_app) == {}


def test_historical_orders_preserved_and_quantities_aggregated(test_app):
    history = {"Selbstzahler": {"Altes Poloshirt": {"L": {"weiß": {"Alt Test": 7}}}}}
    path = test_app.orders_dir / "pending.yml"
    path.write_text(yaml.safe_dump(history))
    c = client(test_app)
    for _ in range(2):
        assert make_order(c, [line(qty=2), line(qty=1)]).status_code == 200
    stored = orders(test_app)["Selbstzahler"]
    assert stored["Altes Poloshirt"] == history["Selbstzahler"]["Altes Poloshirt"]
    assert stored["PANAMA+ (000005-0001)"]["M"]["Rauchgrau (13007)"]["Demo Käufer"] == 6


def test_child_size_valid(test_app):
    assert make_order(client(test_app), [line("000016-P093", "7/8")]).status_code == 200
    assert "7/8" in orders(test_app)["Selbstzahler"]["JUNIOR+ MELANGE (000016-P093)"]


def test_captcha_rejection_preserves_cart(test_app, monkeypatch):
    monkeypatch.setattr("app.app.recaptcha_ok", lambda *_args: False)
    response = make_order(client(test_app), [line()])
    assert response.status_code == 400
    assert b"CAPTCHA fehlgeschlagen" in response.data
    assert orders(test_app) == {}
    assert b'"sku": "000005-0001"' in response.data


def test_concurrent_orders_do_not_overwrite_each_other(test_app):
    from concurrent.futures import ThreadPoolExecutor

    def place_order(number):
        response = make_order(client(test_app), [line()], buyer=f"Demo {number}")
        return response.status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert list(pool.map(place_order, range(12))) == [200] * 12
    buyers = orders(test_app)["Selbstzahler"]["PANAMA+ (000005-0001)"]["M"]["Rauchgrau (13007)"]
    assert buyers == {f"Demo {number}": 1 for number in range(12)}



def test_mixed_checkout_keeps_payment_types_and_notifies_once(test_app, monkeypatch):
    from app import app as app_module
    mail = []
    push = []
    monkeypatch.setattr(app_module, "send_mail", lambda *args: mail.append(args))
    monkeypatch.setattr(app_module, "send_pushover", lambda *args: push.append(args))
    # Same SKU and size can be paid by the member and the club independently.
    c = client(test_app)
    response = make_order(c, [line(payment="club"), line(qty=2), line("S00550-0027", "L")], mode="club")
    assert response.status_code == 200 and b"Danke" in response.data
    stored = orders(test_app)
    assert stored["Vereinskosten"]["PANAMA+ (000005-0001)"]["M"]["Rauchgrau (13007)"]["Demo Käufer"] == 1
    assert stored["Selbstzahler"]["PANAMA+ (000005-0001)"]["M"]["Rauchgrau (13007)"]["Demo Käufer"] == 2
    assert stored["Selbstzahler"]["AMALFI (S00550-0027)"]["L"]["Weiß (00000)"]["Demo Käufer"] == 1
    assert len(mail) == len(push) == 1
    article_payments = [a["payment"] for a in yaml.safe_load(mail[0][1])["articles"]]
    assert article_payments == ["club", "self", "self"]


def test_existing_navy_order_not_rewritten(test_app):
    old = {"Vereinskosten": {"PANAMA+ (000005-0001)": {"M": {"Marineblau (08007)": {"Historisch": 1}}}}}
    (test_app.orders_dir / "pending.yml").write_text(yaml.safe_dump(old))
    assert make_order(client(test_app), [line(payment="club")], mode="self").status_code == 200
    sizes = orders(test_app)["Vereinskosten"]["PANAMA+ (000005-0001)"]["M"]
    assert sizes["Marineblau (08007)"] == {"Historisch": 1}
    assert sizes["Rauchgrau (13007)"] == {"Demo Käufer": 1}


def test_mixed_cart_stays_complete_on_captcha_error(test_app, monkeypatch):
    monkeypatch.setattr("app.app.recaptcha_ok", lambda *_args: False)
    response = make_order(client(test_app), [line(payment="club"), line("S00550-0027")], mode="self")
    assert response.status_code == 400
    assert b'"payment": "club"' in response.data
    assert b'"payment": "self"' in response.data
    assert orders(test_app) == {}
