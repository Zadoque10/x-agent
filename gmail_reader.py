#!/usr/bin/env python3
"""Lê newsletters do Gmail (Techdrop e Felipe Deschamps) e extrai conteúdo."""

import os
import base64
import re
from pathlib import Path
from bs4 import BeautifulSoup
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]

DIR = Path(__file__).parent
CREDENTIALS_FILE = DIR / "gmail_credentials.json"
TOKEN_FILE = DIR / "gmail_token.json"

# Remetentes das newsletters (ajuste se necessário)
NEWSLETTER_SENDERS = {
    "techdrop": "techdrop",
    "deschamps": "deschamps",
}


def get_gmail_service():
    creds = None

    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CREDENTIALS_FILE.exists():
                raise FileNotFoundError(
                    f"Arquivo {CREDENTIALS_FILE} não encontrado.\n"
                    "Baixe as credenciais OAuth no Google Cloud Console e salve como gmail_credentials.json"
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
            creds = flow.run_local_server(port=8765, open_browser=False)

        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())

    return build("gmail", "v1", credentials=creds)


def extract_text_from_message(msg: dict) -> str:
    """Extrai texto limpo de uma mensagem Gmail."""
    payload = msg.get("payload", {})
    parts = payload.get("parts", [payload])
    text = ""

    for part in parts:
        mime = part.get("mimeType", "")
        data = part.get("body", {}).get("data", "")
        if not data:
            continue
        decoded = base64.urlsafe_b64decode(data + "==").decode("utf-8", errors="ignore")

        if mime == "text/plain":
            text += decoded
        elif mime == "text/html":
            soup = BeautifulSoup(decoded, "html.parser")
            text += soup.get_text(separator="\n")

    # Limpa espaços excessivos
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text


def fetch_latest_newsletters(max_per_source: int = 2) -> list[dict]:
    """Retorna as últimas newsletters de cada fonte configurada."""
    service = get_gmail_service()
    results = []

    for source_name, query_term in NEWSLETTER_SENDERS.items():
        query = f"from:{query_term} newer_than:7d"
        response = service.users().messages().list(
            userId="me", q=query, maxResults=max_per_source
        ).execute()

        messages = response.get("messages", [])
        if not messages:
            print(f"[{source_name}] Nenhuma newsletter nos últimos 7 dias.")
            continue

        for msg_ref in messages:
            msg = service.users().messages().get(
                userId="me", id=msg_ref["id"], format="full"
            ).execute()

            subject = next(
                (h["value"] for h in msg["payload"].get("headers", []) if h["name"] == "Subject"),
                "Sem assunto"
            )
            body = extract_text_from_message(msg)

            results.append({
                "source": source_name,
                "subject": subject,
                "body": body,
                "id": msg_ref["id"],
            })
            print(f"[{source_name}] Lida: {subject[:60]}")

    return results


if __name__ == "__main__":
    newsletters = fetch_latest_newsletters()
    for n in newsletters:
        print(f"\n{'='*60}")
        print(f"Fonte: {n['source']} | Assunto: {n['subject']}")
        print(f"Preview: {n['body'][:300]}")
