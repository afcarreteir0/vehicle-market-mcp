from __future__ import annotations

import logging
import smtplib
from collections import defaultdict
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from sqlalchemy import Select, and_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import (
    AlertSent,
    AlertType,
    Listing,
    ListingMatch,
    ListingScore,
    SavedSearch,
    SavedSearchFrequency,
    User,
)

logger = logging.getLogger(__name__)


def _send_email(subject: str, html_body: str, recipient_email: str) -> str:
    settings = get_settings()
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from_email
    msg["To"] = recipient_email
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as server:
        server.starttls()
        if settings.smtp_user and settings.smtp_password:
            server.login(settings.smtp_user, settings.smtp_password)
        response = server.sendmail(
            settings.smtp_from_email, [recipient_email], msg.as_string()
        )

    if response:
        raise RuntimeError(f"SMTP rejected recipients: {response}")
    return msg.get("Message-ID", "")


def _render_listing_card(row) -> str:
    return (
        f"<li><strong>{row.title}</strong><br>"
        f"Preco: {row.price if row.price is not None else 'N/A'} EUR<br>"
        f"Quilometragem: {row.mileage if row.mileage is not None else 'N/A'} km<br>"
        f"Ano: {row.year if row.year is not None else 'N/A'}<br>"
        f"Localizacao: {row.location or 'N/A'}<br>"
        f"Deal score: {row.deal_score} | Confianca: {row.confidence}<br>"
        f"Resumo: {row.reasoning_summary}<br>"
        f"<a href='{row.url}'>Ver anuncio</a></li>"
    )


def _unsent_matches_query(
    alert_type: AlertType, frequency: SavedSearchFrequency
) -> Select:
    return (
        select(
            ListingMatch.id.label("match_id"),
            Listing.id.label("listing_id"),
            SavedSearch.id.label("saved_search_id"),
            User.id.label("user_id"),
            User.email.label("user_email"),
            Listing.title,
            Listing.url,
            Listing.price,
            Listing.mileage,
            Listing.year,
            Listing.location,
            ListingScore.deal_score,
            ListingScore.confidence,
            ListingScore.reasoning_summary,
        )
        .join(Listing, Listing.id == ListingMatch.listing_id)
        .join(SavedSearch, SavedSearch.id == ListingMatch.saved_search_id)
        .join(User, User.id == SavedSearch.user_id)
        .join(ListingScore, ListingScore.listing_id == Listing.id)
        .outerjoin(
            AlertSent,
            and_(
                AlertSent.user_id == User.id,
                AlertSent.saved_search_id == SavedSearch.id,
                AlertSent.listing_id == Listing.id,
                AlertSent.alert_type == alert_type,
            ),
        )
        .where(
            SavedSearch.alert_frequency == frequency,
            SavedSearch.is_active.is_(True),
            AlertSent.id.is_(None),
        )
    )


def _record_alert(
    db: Session,
    row,
    alert_type: AlertType,
    status_text: str,
    error_message: str | None = None,
) -> None:
    stmt = (
        insert(AlertSent)
        .values(
            user_id=row.user_id,
            saved_search_id=row.saved_search_id,
            listing_id=row.listing_id,
            listing_match_id=row.match_id,
            alert_type=alert_type,
            send_status=status_text,
            error_message=error_message,
        )
        .on_conflict_do_nothing(constraint="uq_alerts_sent_user_search_listing_type")
    )
    db.execute(stmt)


def send_instant_alerts(db: Session) -> dict[str, int]:
    rows = db.execute(
        _unsent_matches_query(AlertType.INSTANT, SavedSearchFrequency.INSTANT)
    ).all()

    sent = 0
    failed = 0
    for row in rows:
        subject = f"Novo negócio encontrado: {row.title}"
        body = f"<html><body><h2>Novo anuncio com match</h2><ul>{_render_listing_card(row)}</ul></body></html>"

        try:
            _send_email(subject=subject, html_body=body, recipient_email=row.user_email)
            _record_alert(db, row=row, alert_type=AlertType.INSTANT, status_text="sent")
            sent += 1
        except Exception as exc:  # noqa: BLE001
            logger.exception(
                "Failed to send instant alert for listing_id=%s", row.listing_id
            )
            _record_alert(
                db,
                row=row,
                alert_type=AlertType.INSTANT,
                status_text="failed",
                error_message=str(exc),
            )
            failed += 1

    db.commit()
    return {"attempted": len(rows), "sent": sent, "failed": failed}


def send_daily_digest(db: Session) -> dict[str, int]:
    rows = db.execute(
        _unsent_matches_query(AlertType.DAILY, SavedSearchFrequency.DAILY)
    ).all()
    grouped: dict[tuple[int, int, str], list] = defaultdict(list)
    for row in rows:
        grouped[(row.user_id, row.saved_search_id, row.user_email)].append(row)

    sent = 0
    failed = 0
    for (_, _, user_email), group_rows in grouped.items():
        first = group_rows[0]
        listing_cards = "".join(_render_listing_card(row) for row in group_rows)
        subject = f"Resumo diario de negócios ({len(group_rows)} novos)"
        body = f"<html><body><h2>Novos negócios com match</h2><ul>{listing_cards}</ul></body></html>"

        try:
            _send_email(subject=subject, html_body=body, recipient_email=user_email)
            for row in group_rows:
                _record_alert(
                    db, row=row, alert_type=AlertType.DAILY, status_text="sent"
                )
            sent += 1
        except Exception as exc:  # noqa: BLE001
            logger.exception(
                "Failed to send daily digest for search_id=%s", first.saved_search_id
            )
            for row in group_rows:
                _record_alert(
                    db,
                    row=row,
                    alert_type=AlertType.DAILY,
                    status_text="failed",
                    error_message=str(exc),
                )
            failed += 1

    db.commit()
    return {"groups": len(grouped), "sent": sent, "failed": failed}
