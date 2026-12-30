"""
Flask-App für Vereins­kleidung – PEP 8-konform (flake8 OK)
* Bestell-Formular      (/)
* Übersicht aller Orders (/uebersicht)
* YAML-Aggregation (payment → item → size → color → buyer)
* Mail- und Pushover-Benachrichtigung
"""

from __future__ import annotations

import datetime
import fcntl
import hmac
import json
import secrets
import os
import ssl
import stat
import tempfile
import uuid
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import requests
import smtplib
import yaml
from flask import Flask, flash, make_response, redirect, render_template, request, session

# ---------------------------------------------------------------------------#
#  Pfade & Konstanten                                                        #
# ---------------------------------------------------------------------------#
BASE_DIR = Path(__file__).parent
ROOT_DIR = BASE_DIR.parent
CONFIG_DIR = ROOT_DIR / "config"
ORDERS_DIR = ROOT_DIR / "orders"

CONFIG_FILE = CONFIG_DIR / "config.yml"
CATALOG_FILE = BASE_DIR / "catalog.json"
NEW_MEMBER_SKU = "000005-0001"
MAX_CART_LINES = 40
MAX_QUANTITY = 50
PAY_OPTS = {"self": "Selbstzahler", "club": "Vereinskosten"}

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET", os.urandom(24))
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024


# ---------------------------------------------------------------------------#
#  YAML-Helfer                                                               #
# ---------------------------------------------------------------------------#
def load_yaml(path: Path) -> Any:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def save_yaml(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write on the same filesystem and replace atomically, never truncate pending.yml.
    fd, temporary = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            if path.exists():
                os.fchmod(handle.fileno(), stat.S_IMODE(path.stat().st_mode))
            yaml.safe_dump(data, handle, allow_unicode=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


# ---------------------------------------------------------------------------#
#  Aggregation (payment → item → size → color → buyer)                       #
# ---------------------------------------------------------------------------#
def aggregate_order(order: dict[str, Any], filename: str = "pending.yml") -> None:
    file_path = ORDERS_DIR / filename
    ORDERS_DIR.mkdir(parents=True, exist_ok=True)
    # Lock a separate, stable file across threads/processes; the orders file is replaced.
    with (ORDERS_DIR / ".pending.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            root: dict[str, Any] = load_yaml(file_path)
            for art in order["articles"]:
                payment = PAY_OPTS.get(art["payment"], art["payment"])
                item, size = art["item"], art.get("size") or "–"
                color, buyer = art.get("color") or "Standard", order["buyer"]
                buyers = root.setdefault(payment, {}).setdefault(item, {}).setdefault(size, {}).setdefault(color, {})
                buyers[buyer] = buyers.get(buyer, 0) + art["qty"]
            save_yaml(file_path, root)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


# ---------------------------------------------------------------------------#
#  Mail-Versand                                                              #
# ---------------------------------------------------------------------------#
def send_mail(subject: str, body: str) -> None:
    cfg = load_yaml(CONFIG_FILE)
    smtp_cfg = cfg.get("smtp", {})
    if not smtp_cfg or not smtp_cfg.get("enabled", True):
        return

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = smtp_cfg["user"]
    message["To"] = cfg["admin_email"]
    message.set_content(body)

    context = ssl.create_default_context()
    try:
        with smtplib.SMTP(smtp_cfg["host"], smtp_cfg["port"]) as smtp:
            smtp.starttls(context=context)
            smtp.login(
                smtp_cfg["user"],
                os.environ.get("SMTP_PASSWORD", smtp_cfg["password"]),
            )
            smtp.send_message(message)
    except Exception as exc:  # pragma: no cover
        app.logger.error("E-Mail-Versand fehlgeschlagen: %s", exc)


# ---------------------------------------------------------------------------#
#  Pushover-Push                                                             #
# ---------------------------------------------------------------------------#
def send_pushover(buyer: str) -> None:
    pcfg = load_yaml(CONFIG_FILE).get("pushover", {})
    if not pcfg or not pcfg.get("enabled", True):
        return

    payload = {
        "token": os.environ.get("PUSHOVER_TOKEN") or pcfg["token"],
        "user": os.environ.get("PUSHOVER_USER") or pcfg["user_key"],
        "title": "Neue Vereinsbestellung",
        "message": f"{buyer} hat soeben eine Bestellung abgegeben.",
        "priority": 0,
    }
    if pcfg.get("device"):
        payload["device"] = pcfg["device"]

    try:
        resp = requests.post(
            "https://api.pushover.net/1/messages.json",
            data=payload,
            timeout=5,
            verify=pcfg.get("verify_ssl", True),
        )
        if resp.status_code != 200:  # pragma: no cover
            app.logger.error("Pushover-Fehler %s: %s", resp.status_code, resp.text)
    except requests.RequestException as exc:  # pragma: no cover
        app.logger.error("Pushover-Request fehlgeschlagen: %s", exc)


# ---------------------------------------------------------------------------#
#  CAPTCHA-Check                                                             #
# ---------------------------------------------------------------------------#
def recaptcha_ok(token: str | None, ip: str) -> bool:
    cfg = load_yaml(CONFIG_FILE)
    rcfg = cfg.get("recaptcha", {})
    if not rcfg.get("enabled", True):
        return True

    secret = os.environ.get("RECAPTCHA_SECRET_KEY") or rcfg.get("secret_key")
    if not secret:
        return True

    try:
        resp = requests.post(
            "https://www.google.com/recaptcha/api/siteverify",
            data={"secret": secret, "response": token, "remoteip": ip},
            timeout=5,
        )
        return bool(resp.json().get("success"))
    except requests.RequestException:
        return False


# ---------------------------------------------------------------------------#
#  Hilfsfunktion: YAML → flache Zeilen (für /uebersicht)                     #
# ---------------------------------------------------------------------------#
def flatten_orders(data: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for pay, items in data.items():
        for item, sizes in items.items():
            for size, colors in sizes.items():
                for color, buyers in colors.items():
                    for buyer, qty in buyers.items():
                        rows.append(
                            {
                                "payment": pay,
                                "item": item,
                                "size": size,
                                "color": color,
                                "buyer": buyer,
                                "qty": qty,
                            },
                        )
    rows.sort(key=lambda r: (r["payment"], r["item"], r["size"], r["color"], r["buyer"]))
    return rows


# ---------------------------------------------------------------------------#
#  Routes                                                                    #
# ---------------------------------------------------------------------------#
def load_catalog() -> list[dict[str, Any]]:
    """Committed, curated catalog; never replace the historical orders file."""
    return json.loads(CATALOG_FILE.read_text(encoding="utf-8"))


def validate_cart(raw: str, mode: str, catalog: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if mode not in {"self", "club"}:
        raise ValueError("Bitte eine Bestellart wählen.")
    try:
        submitted = json.loads(raw)
    except (TypeError, ValueError):
        raise ValueError("Bitte den Warenkorb neu zusammenstellen.") from None
    if not isinstance(submitted, list) or not submitted or len(submitted) > MAX_CART_LINES:
        raise ValueError("Bitte mindestens einen Artikel auswählen.")
    by_sku = {p["sku"]: p for p in catalog}
    articles: dict[tuple[str, str, str], dict[str, Any]] = {}
    total = 0
    club_total = 0
    for line in submitted:
        if not isinstance(line, dict) or set(line) != {"sku", "size", "qty", "payment"}:
            raise ValueError("Bitte den aktualisierten Warenkorb neu zusammenstellen.")
        sku, size, qty, payment = line["sku"], line["size"], line["qty"], line["payment"]
        if not isinstance(sku, str) or not isinstance(size, str) or type(qty) is not int:
            raise ValueError("Ungültige Artikelangaben.")
        if payment not in ("self", "club"):
            raise ValueError("Ungültige Zahlart.")
        product = by_sku.get(sku)
        if not product or size not in product["sizes"] or not 1 <= qty <= MAX_QUANTITY:
            raise ValueError("Bitte Artikel, Größe und Menge prüfen.")
        if payment == "club" and (sku != NEW_MEMBER_SKU or not product["new_member"]):
            raise ValueError("Für Neumitglieder ist ausschließlich die PANAMA+ vorgesehen.")
        total += qty
        if payment == "club":
            club_total += qty
            if club_total > 1:
                raise ValueError("Neumitglieder können maximal eine PANAMA+ auf Vereinskosten bestellen.")
        if total > MAX_QUANTITY:
            raise ValueError("Je Bestellung sind maximal 50 Teile möglich.")
        key = (payment, sku, size)
        if key not in articles:
            articles[key] = {
                "sku": sku,
                "item": f'{product["name"]} ({sku})',
                "qty": 0,
                "color": f'{product["color"]} ({product["color_code"]})',
                "size": size,
                "payment": payment,
            }
        articles[key]["qty"] += qty
    return list(articles.values())


def render_shop(catalog, cfg, *, error=None, status=200, mode="self", buyer="", cart=None):
    rcfg = cfg.get("recaptcha", {})
    site_key = os.environ.get("RECAPTCHA_SITE_KEY") or rcfg.get("site_key", "")
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    response = make_response(render_template(
        "index.html",
        products=catalog,
        new_member_sku=NEW_MEMBER_SKU,
        captcha_on=rcfg.get("enabled", True) and bool(site_key),
        site_key=site_key,
        csrf_token=session["csrf_token"],
        initial_mode=mode,
        initial_buyer=buyer,
        initial_cart=cart or [],
        error=error,
        max_quantity=MAX_QUANTITY,
    ), status)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/", methods=["GET", "POST"])
def index():
    catalog = load_catalog()
    cfg = load_yaml(CONFIG_FILE)
    if request.method == "GET":
        return render_shop(catalog, cfg)

    token = request.form.get("csrf_token", "")
    expected = session.get("csrf_token", "")
    if not expected or not token or not hmac.compare_digest(expected.encode(), token.encode()):
        return render_shop(catalog, cfg, error="Die Sitzung ist abgelaufen. Bitte erneut versuchen.", status=400)

    mode = request.form.get("order_type", "")
    buyer = request.form.get("name", "").strip()
    try:
        articles = validate_cart(request.form.get("cart", ""), mode, catalog)
    except ValueError as exc:
        return render_shop(catalog, cfg, error=str(exc), status=400, mode=mode if mode == "club" else "self")
    cart = [{k: line[k] for k in ("sku", "size", "qty", "payment")} for line in articles]
    if not buyer or len(buyer) > 100 or any(ord(char) < 32 for char in buyer):
        return render_shop(catalog, cfg, error="Bitte einen gültigen Namen eingeben.", status=400,
                           mode=mode, cart=cart)
    if not recaptcha_ok(request.form.get("g-recaptcha-response"), request.remote_addr):
        return render_shop(catalog, cfg, error="CAPTCHA fehlgeschlagen – bitte erneut versuchen.",
                           status=400, mode=mode, buyer=buyer, cart=cart)

    order = {
        "id": str(uuid.uuid4()),
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "buyer": buyer,
        "articles": articles,
    }
    aggregate_order(order)
    send_mail("Neue Vereinsbestellung", yaml.safe_dump(order, allow_unicode=True))
    send_pushover(order["buyer"])
    session.pop("csrf_token", None)
    flash("Danke – deine Bestellung wurde aufgenommen!", "success")
    return redirect(request.path)


@app.route("/uebersicht", methods=["GET"])
def overview() -> str:
    """Zeigt eine Tabelle aller bislang aggregierten Bestellungen."""
    orders_yml: dict[str, Any] = load_yaml(ORDERS_DIR / "pending.yml")
    rows = flatten_orders(orders_yml)
    response = make_response(render_template("overview.html", rows=rows))
    response.headers["Cache-Control"] = "no-store"
    return response


# ---------------------------------------------------------------------------#
#  Debug-Start                                                               #
# ---------------------------------------------------------------------------#
if __name__ == "__main__":  # pragma: no cover
    app.run(host="0.0.0.0", port=8000, debug=False)
