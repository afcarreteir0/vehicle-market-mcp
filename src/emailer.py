import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from dotenv import load_dotenv
from typing import List, Dict, Any
from src.scraper import Listing
from src.agent import Deal
import os

load_dotenv()

def send_email(deals: List[Listing], results: List[Deal], config: Dict[str, Any]) -> None:
    if not deals:
        return
    
    msg = MIMEMultipart('alternative')
    msg['Subject'] = f'Found {len(deals)} Motorcycle Deals!'
    msg['From'] = config['email']['from_email']
    msg['To'] = config['email']['to_email']

    html = f"""
    <html>
    <head>
    <style>
    body {{
        font-family: Arial, sans-serif;
        background-color: #f6f8fb;
        color: #222;
        margin: 0;
        padding: 20px;
    }}

    .container {{
        max-width: 650px;
        margin: auto;
        background: white;
        padding: 25px;
        border-radius: 10px;
    }}

    h2 {{
        color: #2e8b57;
        margin-bottom: 25px;
    }}

    .deal-card {{
        border: 1px solid #e6e6e6;
        border-radius: 10px;
        padding: 18px;
        margin-bottom: 18px;
        background: #fafafa;
    }}

    .deal-header {{
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 8px;
    }}

    .deal-title {{
        font-size: 18px;
        font-weight: bold;
        color: #1a0dab;
        text-decoration: none;
    }}

    .price {{
        font-size: 16px;
        font-weight: bold;
        color: #2e7d32;
    }}

    .score {{
        background: #2e8b57;
        color: white;
        padding: 4px 8px;
        border-radius: 6px;
        font-size: 13px;
        font-weight: bold;
    }}

    .reason {{
        margin-top: 8px;
        font-size: 14px;
        color: #555;
    }}

    .button {{
        display: inline-block;
        margin-top: 12px;
        padding: 8px 14px;
        background: #2e8b57;
        color: white;
        border-radius: 6px;
        text-decoration: none;
        font-size: 14px;
    }}

    .footer {{
        margin-top: 25px;
        font-size: 12px;
        color: #888;
        text-align: center;
    }}
    </style>
    </head>

    <body>

    <div class="container">

    <h2>🏍️ Encontrados {len(deals)} possíveis negócios</h2>

    """
    for deal, result in zip(deals, results):

        html += f"""
        <div class="deal-card">

            <div class="deal-header">
                <a href="{deal.link}" class="deal-title" target="_blank">
                    {deal.title}
                </a>
                <span class="space"> </span>
                <span class="score">{result.score}/10</span>
            </div>

            <div class="price">{deal.price}</div>

            <div class="reason">
                {result.reason}
            </div>

            <a class="button" href="{deal.link}" target="_blank">
                Ver anúncio
            </a>

        </div>
        """

    html += """
       <div class="footer">
    Esta lista foi gerada automaticamente pelo analisador de negócios de motas.
    </div>

    </div>
    </body>
    </html>
    """
    
    msg.attach(MIMEText(html, 'html'))
    
    with smtplib.SMTP(config['email']['smtp_server'], config['email']['smtp_port']) as server:
        server.starttls()
        server.login(config['email']['from_email'], os.getenv('EMAIL_PASSWORD'))
        server.send_message(msg)
