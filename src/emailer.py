import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from dotenv import load_dotenv
from typing import List, Dict, Any
import os

load_dotenv()

def send_email(deals: List[Dict[str, str]], config: Dict[str, Any]) -> None:
    if not deals:
        return
    
    msg = MIMEMultipart('alternative')
    msg['Subject'] = f'Found {len(deals)} Motorcycle Deals!'
    msg['From'] = config['email']['from_email']
    msg['To'] = config['email']['to_email']
    
    html = f"<h2>Found {len(deals)} Good Deals:</h2><ul>"
    for deal in deals:
        html += f"<li><a href='{deal['link']}'>{deal['title']}</a> - {deal['price']}</li>"
    html += "</ul>"
    
    msg.attach(MIMEText(html, 'html'))
    
    with smtplib.SMTP(config['email']['smtp_server'], config['email']['smtp_port']) as server:
        server.starttls()
        server.login(config['email']['from_email'], os.getenv('EMAIL_PASSWORD'))
        server.send_message(msg)
