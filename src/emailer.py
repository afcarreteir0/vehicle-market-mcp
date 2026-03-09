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
            body {{ font-family: Arial, sans-serif; color: #222; }}
            h2 {{ color: #2e8b57; }}
            .deal-list {{ list-style: none; padding-left: 0; }}
            .deal-item {{
                background: #f5f5f5;
                margin-bottom: 15px;
                border-radius: 8px;
                padding: 15px 18px;
                box-shadow: 0 1px 4px rgba(0,0,0,0.04);
            }}
            .deal-title {{
                font-size: 17px;
                font-weight: bold;
                color: #1a0dab;
                margin-bottom: 3px;
                text-decoration: none;
            }}
            .deal-price {{
                color: #388e3c;
                font-weight: bold;
            }}
            .deal-description {{
                display: block;
                margin-top: 5px;
                color: #666;
                font-size: 15px;
            }}
        </style>
    </head>
    <body>
        <h2>Encontrados {len(deals)} possíveis negócios:</h2>
        <ul class="deal-list">
    """ 

    for deal, result in zip(deals, results):
        html += f"""
            <li class="deal-item">
                <a href="{deal.link}" class="deal-title" target="_blank">{deal.title}</a>
                <span class="deal-price"> {deal.price}</span>
                <span class="deal-price"> {result.score}</span>
                <div class="deal-description">{result.reason}</div>
            </li>
        """

    html += """
        </ul>
    </body>
    </html>
    """
    
    msg.attach(MIMEText(html, 'html'))
    
    with smtplib.SMTP(config['email']['smtp_server'], config['email']['smtp_port']) as server:
        server.starttls()
        server.login(config['email']['from_email'], os.getenv('EMAIL_PASSWORD'))
        server.send_message(msg)
