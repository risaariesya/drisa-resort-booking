import smtplib
from email.message import EmailMessage

from drims.services.settings import get_setting


def email_is_configured():
    return bool(
        get_setting("security.smtp_enabled", False)
        and get_setting("security.smtp_host")
        and get_setting("security.smtp_from")
    )


def send_email(to_address, subject, body):
    if not email_is_configured():
        raise RuntimeError("Servis e-mel belum dikonfigurasi.")

    host = get_setting("security.smtp_host")
    port = int(get_setting("security.smtp_port", 587))
    username = get_setting("security.smtp_username")
    password = get_setting("security.smtp_password")
    use_tls = bool(get_setting("security.smtp_tls", True))

    message = EmailMessage()
    message["From"] = get_setting("security.smtp_from")
    message["To"] = to_address
    message["Subject"] = subject
    message.set_content(body)

    with smtplib.SMTP(host, port, timeout=20) as smtp:
        if use_tls:
            smtp.starttls()
        if username:
            smtp.login(username, password or "")
        smtp.send_message(message)

