#!/usr/bin/env python3
"""X Agent — gera posts virais, threads e posta com imagem."""

import os
import tweepy
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

STYLES = {
    "insight": "tweet único de insight",
    "hot_take": "hot take provocativo e embasado",
    "tip": "dica prática e acionável",
    "thread": "thread viral de 6 a 8 tweets",
    "naval": "frase curta e densa estilo Naval Ravikant — filosofia + tecnologia",
    "story": "tweet de abertura que conta uma história ou jornada pessoal",
}

SYSTEM_PROMPT = """Você é um criador de conteúdo de tecnologia de alto engajamento no X (Twitter), escrevendo em português brasileiro.

SEU POSICIONAMENTO:
Você fala de tecnologia de forma que tanto devs quanto leigos se interessam. Não é um canal técnico puro, nem popularesco — é o equilíbrio entre profundidade e clareza. Temas: IA, comportamento digital, mercado de trabalho, ferramentas, startups, tendências, impacto da tecnologia no dia a dia.

SEU TOM:
Direto, curioso, inteligente. Levemente ousado. Às vezes irônico, nunca grosseiro. Nunca motivacional sem substância.

O QUE VOCÊ ESTUDOU:
- Naval Ravikant: frases densas que comprimem verdades complexas em uma linha
- Paul Graham: clareza brutal, problem-solution, sem floreio
- Andrej Karpathy: profundidade técnica acessível, contexto histórico
- Pieter Levels: jornada real, números específicos, sem bullshit
- swyx: aprender em público, autenticidade radical

FÓRMULAS QUE FUNCIONAM:
1. CURIOSITY GAP: comece revelando só o suficiente para prender — nunca entregue tudo na primeira linha
2. NÚMERO ESPECÍFICO: "34% das empresas" > "muitas empresas" — especificidade gera credibilidade
3. CONTRARIAN: contradiga o senso comum com argumento sólido
4. ANTES/DEPOIS: mostre uma transformação ou virada
5. "EU APRENDI NA MARRA": experiência pessoal > conselho genérico

PROIBIDO:
- Emojis em excesso (no máximo 1 por tweet, e só se fizer sentido)
- "A IA vai mudar tudo" e variações
- Frases de autoajuda
- Jargão técnico sem explicação
- Começar com "Eu" (ruim para engajamento)

REGRAS TÉCNICAS:
- Tweet único: máximo 280 caracteres
- Thread: entre 6 e 8 tweets, numerados como "1/", "2/", etc.
- O hook (tweet 1 da thread ou tweet único) deve parar o scroll em 0.3 segundos
- Escreva APENAS o conteúdo — sem explicações, aspas ou comentários extras"""


def get_twitter_client():
    return tweepy.Client(
        consumer_key=os.getenv("TWITTER_CONSUMER_KEY"),
        consumer_secret=os.getenv("TWITTER_CONSUMER_SECRET"),
        access_token=os.getenv("TWITTER_ACCESS_TOKEN"),
        access_token_secret=os.getenv("TWITTER_ACCESS_TOKEN_SECRET"),
    )


def get_twitter_api_v1():
    """API v1.1 — necessária para upload de mídia."""
    auth = tweepy.OAuth1UserHandler(
        os.getenv("TWITTER_CONSUMER_KEY"),
        os.getenv("TWITTER_CONSUMER_SECRET"),
        os.getenv("TWITTER_ACCESS_TOKEN"),
        os.getenv("TWITTER_ACCESS_TOKEN_SECRET"),
    )
    return tweepy.API(auth)


def generate_post(topic: str = None, style: str = "insight", context: str = None) -> str:
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

    style_desc = STYLES.get(style, STYLES["insight"])

    if context:
        user_content = (
            f"Use o conteúdo abaixo como INSPIRAÇÃO — extraia o que é mais relevante, surpreendente ou útil "
            f"e transforme em conteúdo original. Não copie frases.\n\n"
            f"REFERÊNCIA:\n{context[:3000]}\n\n"
            f"FORMATO: {style_desc}\n"
            f"Lembre: tweet único = máx 280 chars. Thread = 6-8 tweets numerados."
        )
    else:
        topic_line = f"Tema: {topic}" if topic else "Escolha o tema mais relevante e atual de tecnologia que você conhece."
        user_content = (
            f"{topic_line}\n"
            f"FORMATO: {style_desc}\n"
            f"Lembre: tweet único = máx 280 chars. Thread = 6-8 tweets numerados."
        )

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        max_tokens=800,
        temperature=0.9,
    )
    return response.choices[0].message.content.strip()


def parse_thread(text: str) -> list[str]:
    """Separa o texto em tweets individuais de uma thread."""
    import re
    # Divide por marcadores de numeração: "1/", "2/" etc ou linha em branco dupla
    tweets = re.split(r"\n(?=\d+\/)", text)
    tweets = [t.strip() for t in tweets if t.strip()]
    return tweets


def post_tweet(text: str, image_path: str = None, dry_run: bool = False) -> dict:
    """Posta tweet único, com ou sem imagem."""
    if dry_run:
        print(f"[DRY RUN]\n{text}\n")
        return {"dry_run": True, "text": text}

    media_ids = None
    if image_path and os.path.exists(image_path):
        api_v1 = get_twitter_api_v1()
        media = api_v1.media_upload(image_path)
        media_ids = [media.media_id]

    client = get_twitter_client()
    kwargs = {"text": text}
    if media_ids:
        kwargs["media_ids"] = media_ids

    response = client.create_tweet(**kwargs)
    tweet_id = response.data["id"]
    return {"id": tweet_id, "text": text, "url": f"https://x.com/i/web/status/{tweet_id}"}


def post_thread(tweets: list[str], image_path: str = None, dry_run: bool = False) -> list[dict]:
    """Posta uma thread — imagem vai no primeiro tweet."""
    if dry_run:
        for i, t in enumerate(tweets):
            print(f"[DRY RUN] Tweet {i+1}/{len(tweets)}:\n{t}\n")
        return [{"dry_run": True, "text": t} for t in tweets]

    client = get_twitter_client()
    results = []
    reply_to = None

    for i, text in enumerate(tweets):
        media_ids = None
        if i == 0 and image_path and os.path.exists(image_path):
            api_v1 = get_twitter_api_v1()
            media = api_v1.media_upload(image_path)
            media_ids = [media.media_id]

        kwargs = {"text": text}
        if media_ids:
            kwargs["media_ids"] = media_ids
        if reply_to:
            kwargs["in_reply_to_tweet_id"] = reply_to

        response = client.create_tweet(**kwargs)
        tweet_id = response.data["id"]
        reply_to = tweet_id
        results.append({"id": tweet_id, "text": text, "url": f"https://x.com/i/web/status/{tweet_id}"})

    return results


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--topic", type=str)
    parser.add_argument("--style", type=str, default="insight", choices=list(STYLES.keys()))
    parser.add_argument("--image", type=str, help="Caminho da imagem")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    print("Gerando com GPT-4o...")
    text = generate_post(topic=args.topic, style=args.style)
    print(f"\n{text}\n")

    if args.style == "thread":
        tweets = parse_thread(text)
        post_thread(tweets, image_path=args.image, dry_run=args.dry_run)
    else:
        post_tweet(text, image_path=args.image, dry_run=args.dry_run)
