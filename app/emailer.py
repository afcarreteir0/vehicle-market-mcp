"""Email the good deals (plain SMTP, standard library)."""

import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from html import escape

from app import config
from app.models import Deal, Listing

logger = logging.getLogger(__name__)


def smtp_configured() -> bool:
    return bool(config.SMTP_USER and config.SMTP_PASSWORD)


def build_html(deals: list[tuple[Listing, Deal]]) -> str:
    cards = []
    for listing, deal in deals:
        price = f"{listing.price:,} €".replace(",", ".") if listing.price is not None else "—"
        facts = " · ".join(
            part
            for part in (
                str(listing.year) if listing.year else "",
                f"{listing.kms:,} km".replace(",", ".") if listing.kms is not None else "",
                escape(listing.location),
            )
            if part
        )
        risks = (
            f"<p style='color:#b11d29;font-size:13px'>⚠ {escape(', '.join(deal.risk_flags))}</p>"
            if deal.risk_flags
            else ""
        )
        cards.append(
            f"""
<div style="background:#f9f9f9;border:1px solid #e6e6e6;border-left:6px solid #e63946;
            padding:20px;border-radius:8px;margin-bottom:16px">
  <div style="font-size:20px;font-weight:800">{escape(listing.title)}</div>
  <div style="font-size:26px;color:#e63946;font-weight:900;margin:8px 0">{price}</div>
  <div style="color:#555;font-size:14px">{facts}</div>
  <p style="font-weight:700">Pontuação: {deal.score}/100 · Confiança: {deal.confidence}%</p>
  <p style="line-height:1.6">{escape(deal.reason)}</p>
  {risks}
  <a href="{escape(listing.link)}" style="display:inline-block;background:#e63946;color:#fff;
     padding:12px 24px;border-radius:6px;text-decoration:none;font-weight:bold">Ver anúncio</a>
</div>"""
        )
    return (
        "<!DOCTYPE html><html lang='pt-PT'><body style='font-family:Arial,sans-serif;"
        "background:#f4f4f4;padding:20px'><div style='max-width:760px;margin:auto;background:#fff;"
        "border-radius:12px;padding:24px'><h1 style='color:#e63946'>MotAlert</h1>"
        "<p>Encontrámos novas motas que combinam com a tua pesquisa:</p>"
        + "".join(cards)
        + "</div></body></html>"
    )


def send_deals_email(to_email: str, deals: list[tuple[Listing, Deal]]) -> None:
    """Send one email with all ``deals``. Raises on failure."""
    if not deals:
        return
    if not smtp_configured():
        raise RuntimeError("SMTP not configured (set SMTP_USER and SMTP_PASSWORD)")

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"MotAlert: {len(deals)} possíveis negócios"
    msg["From"] = config.SMTP_FROM
    msg["To"] = to_email
    msg.attach(MIMEText(build_html(deals), "html", "utf-8"))

    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=30) as server:
        if server.has_extn("starttls"):
            server.starttls()
        server.login(config.SMTP_USER, config.SMTP_PASSWORD)
        server.send_message(msg)
    logger.info("Emailed %d deals to %s", len(deals), to_email)
