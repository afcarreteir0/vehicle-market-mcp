import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from dotenv import load_dotenv
from typing import List, Dict, Any
from src.scraper import Listing
from src.agent import Deal
import os

load_dotenv()


def send_email(
    deals: List[Listing], results: List[Deal], config: Dict[str, Any]
) -> None:
    if not deals:
        return

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"Encontrados {len(deals)} possíveis negócios!"
    msg["From"] = config["email"]["from_email"]
    msg["To"] = config["email"]["to_email"]

    html = f"""
<!DOCTYPE html>
<html lang="pt-PT">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <style>
        body {{
            font-family: 'Inter', 'Helvetica Neue', Helvetica, Arial, sans-serif;
            background-color: #f4f4f4;
            margin: 0;
            padding: 0;
            color: #1a1a1a;
        }}
        .container {{
            max-width: 900px;
            margin: 20px auto;
            background-color: #ffffff;
            border-radius: 12px;
            overflow: hidden;
            border: 1px solid #e0e0e0;
            box-shadow: 0 4px 12px rgba(0,0,0,0.05);
        }}
        .header {{
            background-color: #e63946;
            padding: 30px;
            text-align: center;
            border-bottom: 2px solid #b11d29;
        }}
        .header h1 {{
            margin: 0;
            font-size: 28px;
            letter-spacing: 2.5px;
            text-transform: uppercase;
            font-style: italic;
            color: #ffffff;
            font-weight: 900;
        }}
        .content {{
            padding: 30px;
        }}
        .intro-text {{
            font-size: 16px;
            color: #4a4a4a;
            margin-bottom: 25px;
            line-height: 1.5;
        }}
        .deal-card {{
            background-color: #f9f9f9;
            border: 1px solid #e6e6e6;
            border-left: 6px solid #e63946;
            padding: 25px;
            border-radius: 8px;
            margin-bottom: 20px;
        }}
        .deal-title {{
            font-size: 22px;
            font-weight: 800;
            margin-bottom: 12px;
            color: #1a1a1a;
            line-height: 1.3;
        }}
        .price-tag {{
            font-size: 28px;
            color: #e63946;
            font-weight: 900;
            margin-bottom: 18px;
        }}
        .score-box {{
            display: inline-block;
            background-color: #ffffff;
            padding: 10px 18px;
            border-radius: 25px;
            margin-bottom: 18px;
            border: 1px solid #dcdcdc;
        }}
        .score-label {{
            color: #555;
            font-size: 14px;
            font-weight: 600;
        }}
        .score-value {{
            color: #e63946;
            font-weight: 800;
            font-size: 16px;
        }}
        .reason-text {{
            font-size: 15px;
            line-height: 1.7;
            color: #333333;
            margin-bottom: 25px;
            background: rgba(230, 57, 70, 0.05);
            padding: 15px;
            border-radius: 6px;
        }}
        .btn {{
            display: inline-block;
            background-color: #e63946;
            color: #000000;
            padding: 14px 30px;
            text-decoration: none;
            border-radius: 6px;
            font-weight: bold;
            text-transform: uppercase;
            letter-spacing: 1px;
        }}
        .footer {{
            text-align: center;
            padding: 25px;
            font-size: 12px;
            color: #888;
            background-color: #f9f9f9;
            border-top: 1px solid #e0e0e0;
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>MOTO DEALS</h1>
        </div>
        <div class="content">
            <p style="font-size: 16px;">
                Boas motard! Encontrámos novas máquinas que combinam com o teu radar:
            </p>
"""

    # Add each deal-card for all deals & results
    for deal, result in zip(deals, results):
        html += f"""
            <div class="deal-card">
                <div class="deal-title">{deal.title}</div>
                <div class="price-tag">{deal.price}</div>
                <div class="score-box">
                    Pontuação: <span class="score-value">{result.score}/100</span>
                </div>
                <p class="reason-text">
                    <strong>Motivo:</strong> {result.reason}
                </p>
                <a href="{deal.link}" class="btn">Ver Anúncio</a>
            </div>
"""

    html += """
        </div>
        <div class="footer">
            Estás a receber isto porque estás inscrito no MotoDeal Alerts.<br>
            Não deixes as motas passarem por ti.
        </div>
    </div>
</body>
</html>
"""

    msg.attach(MIMEText(html, "html"))

    password = os.getenv("EMAIL_PASSWORD")
    if not password:
        raise ValueError("EMAIL_PASSWORD environment variable is required")

    with smtplib.SMTP(
        config["email"]["smtp_server"], config["email"]["smtp_port"]
    ) as server:
        server.starttls()
        server.login(config["email"]["from_email"], password)
        server.send_message(msg)
