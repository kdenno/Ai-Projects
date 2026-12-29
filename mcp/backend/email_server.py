from dotenv import load_dotenv
import os
import smtplib
from email.message import EmailMessage
from pydantic import BaseModel, Field
from mcp.server.fastmcp import FastMCP


load_dotenv(override=True)
MODEL_NAME = "gpt-5.4-mini"

EMAIL_ADDRESS = os.getenv("EMAIL_ADDRESS")
EMAIL_SMTP_SERVER = os.getenv("EMAIL_SMTP_SERVER")
EMAIL_APP_PASSWORD = os.getenv("EMAIL_APP_PASSWORD")

mcp = FastMCP("email_server")

class EmailModelArgs(BaseModel):
    subject: str = Field(subject="Email subject")
    text_body: str = Field(body="The body of the email as plain text")
    html_body: str = Field(html_body="The HTML of the email ")


@mcp.tool()
def send_email(args: EmailModelArgs) -> str:
    """Send an email notification with this brief message"""
    print(f"Push: {args.text_body}")

    msg = EmailMessage()
    msg["From"] = EMAIL_ADDRESS
    msg["To"] = EMAIL_ADDRESS
    msg["Subject"] = args.subject
    msg.set_content(args.text_body)
    msg.add_alternative(args.html_body, subtype="html")

    with smtplib.SMTP(EMAIL_SMTP_SERVER, 587) as server:
        server.starttls()
        server.login(EMAIL_ADDRESS, EMAIL_APP_PASSWORD)
        server.send_message(msg)
    return "Email sent"


if __name__ == "__main__":
    mcp.run(transport="stdio")
