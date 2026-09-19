#!/usr/bin/env python3
"""
YouTube Queue Organizer
Lê uma playlist do YouTube, classifica vídeos por canal e reordena
conforme regras: Categoria → Idioma (PT → EN) → Canal → Data de publicação.
"""

import json
import sys
from pathlib import Path

try:
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
except ImportError:
    print("❌ Dependências faltando. Execute: pip install -r requirements.txt")
    sys.exit(1)

try:
    from langdetect import detect, LangDetectException
    LANGDETECT_AVAILABLE = True
except ImportError:
    LANGDETECT_AVAILABLE = False
    print("⚠️  langdetect não instalado — fallback de idioma limitado.")

# ─── Configuração ─────────────────────────────────────────────────────────────

SCOPES = ["https://www.googleapis.com/auth/youtube"]

# Categorias e palavras-chave são carregadas do config.json (ver load_config).

# ─── Caminhos ─────────────────────────────────────────────────────────────────

BASE_DIR         = Path(__file__).parent
CHANNELS_FILE    = BASE_DIR / "channels.json"
CONFIG_FILE      = BASE_DIR / "config.json"
TOKEN_FILE       = BASE_DIR / "token.json"
CLIENT_SECRETS   = BASE_DIR / "client_secrets.json"


# ─── Autenticação ─────────────────────────────────────────────────────────────

def get_credentials() -> Credentials:
    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CLIENT_SECRETS.exists():
                print(f"\n❌ Arquivo '{CLIENT_SECRETS}' não encontrado.")
                print("   Faça o download em: Google Cloud Console → APIs & Serviços → Credenciais")
                sys.exit(1)
            flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRETS), SCOPES)
            creds = flow.run_local_server(port=0)
        TOKEN_FILE.write_text(creds.to_json())
    return creds


def build_youtube(creds: Credentials):
    return build("youtube", "v3", credentials=creds)


# ─── Configuração Local ───────────────────────────────────────────────────────

_DEFAULT_CATEGORIES: list[str] = [
    "Comida", "Cinema", "Business", "Café", "Variados", "Tecnologia"
]

_DEFAULT_KEYWORDS: dict[str, list[str]] = {
    "Comida": [
        "food", "recipe", "cook", "chef", "restaurant", "eat", "taste", "cuisine",
        "kitchen", "bake", "grill", "bbq", "burger", "pizza", "sushi", "vegan",
        "comida", "receita", "cozinha", "culinária", "gastronomia", "restaurante",
        "comer", "prato", "sabor", "churrasco", "hamburguer", "confeitaria"
    ],
    "Cinema": [
        "movie", "film", "cinema", "review", "trailer", "series", "tv", "actor",
        "director", "hollywood", "netflix", "streaming", "disney", "anime",
        "filme", "série", "ator", "crítica", "resenha", "assistir", "temporada"
    ],
    "Business": [
        "business", "startup", "entrepreneur", "marketing", "finance", "invest",
        "money", "sales", "management", "leadership", "strategy", "growth", "stock",
        "negócio", "empreendedor", "finanças", "investimento", "vendas", "empresa",
        "gestão", "renda", "lucro", "mercado"
    ],
    "Café": [
        "coffee", "espresso", "barista", "brew", "latte", "cappuccino", "mocha",
        "aeropress", "chemex", "v60", "dripper", "roast",
        "café", "xícara", "grão", "torrefação", "coador", "extração"
    ],
    "Variados": [],
    "Tecnologia": [
        "tech", "technology", "programming", "software", "hardware", "coding",
        "developer", "linux", "python", "javascript", "typescript", "ai", "llm",
        "machine learning", "cloud", "devops", "github", "terminal", "keyboard",
        "tecnologia", "programação", "desenvolvimento", "computador", "teclado"
    ]
}


def load_config() -> dict:
    if not CONFIG_FILE.exists():
        print("\n📋 Primeira execução: configuração inicial")
        playlist_id = input("   ID da sua playlist do YouTube (da URL ?list=...): ").strip()
        config = {
            "playlist_id": playlist_id,
            "category_order": _DEFAULT_CATEGORIES,
            "category_keywords": _DEFAULT_KEYWORDS,
        }
        CONFIG_FILE.write_text(json.dumps(config, indent=2, ensure_ascii=False))
        print(f"   ✅ Salvo em {CONFIG_FILE}\n")
        return config

    config = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))

    # Migração: adicionar chaves ausentes em configs antigas
    changed = False
    if "category_order" not in config:
        config["category_order"] = _DEFAULT_CATEGORIES
        changed = True
    if "category_keywords" not in config:
        config["category_keywords"] = _DEFAULT_KEYWORDS
        changed = True
    if changed:
        CONFIG_FILE.write_text(json.dumps(config, indent=2, ensure_ascii=False))
        print("   ℹ️  config.json atualizado com campos de categorias.\n")

    # Validação
    order = config["category_order"]
    if not isinstance(order, list) or len(order) == 0:
        print("❌ 'category_order' no config.json deve ser uma lista não vazia.")
        sys.exit(1)

    return config


def load_channels() -> dict:
    if not CHANNELS_FILE.exists():
        return {}
    return json.loads(CHANNELS_FILE.read_text(encoding="utf-8"))


def save_channels(channels: dict) -> None:
    CHANNELS_FILE.write_text(
        json.dumps(channels, indent=2, ensure_ascii=False), encoding="utf-8"
    )


# ─── YouTube API ──────────────────────────────────────────────────────────────

def get_playlist_items(youtube, playlist_id: str) -> list[dict]:
    """Busca todos os itens de uma playlist (lida com paginação)."""
    items = []
    page_token = None
    while True:
        resp = youtube.playlistItems().list(
            part="snippet,contentDetails",
            playlistId=playlist_id,
            maxResults=50,
            pageToken=page_token,
        ).execute()
        items.extend(resp.get("items", []))
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return items


def get_video_details(youtube, video_ids: list[str]) -> dict:
    """Busca detalhes de vídeos em lotes de 50 (limite da API)."""
    details = {}
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i : i + 50]
        resp = youtube.videos().list(
            part="snippet",
            id=",".join(batch),
        ).execute()
        for item in resp.get("items", []):
            details[item["id"]] = item["snippet"]
    return details


# ─── Detecção de Idioma ───────────────────────────────────────────────────────

_LANG_MAP = {
    "pt": "pt", "pt-br": "pt", "pt-pt": "pt", "por": "pt",
    "en": "en", "en-us": "en", "en-gb": "en", "eng": "en",
}

def detect_language(title: str, api_lang: str | None = None) -> str:
    """
    Prioridade:
    1. Campo defaultAudioLanguage da API do YouTube
    2. langdetect no título (se disponível)
    3. Padrão: 'en'
    """
    if api_lang:
        normalized = api_lang.lower()
        if normalized in _LANG_MAP:
            return _LANG_MAP[normalized]

    if LANGDETECT_AVAILABLE and title:
        try:
            detected = detect(title)
            if detected == "pt":
                return "pt"
        except LangDetectException:
            pass

    return "en"


# ─── Sugestão de Categoria ────────────────────────────────────────────────────

def suggest_category(channel_name: str, sample_title: str,
                     category_order: list[str],
                     category_keywords: dict[str, list[str]]) -> str:
    """Pontua cada categoria por palavras-chave no nome do canal + título."""
    text = (channel_name + " " + sample_title).lower()
    scores = {cat: 0 for cat in category_order}

    for cat, keywords in category_keywords.items():
        if cat not in scores:
            continue
        for kw in keywords:
            if kw in text:
                scores[cat] += 1

    best = max(scores, key=lambda c: scores[c])
    # Fallback: última categoria da lista (convencionalmente a mais genérica)
    return best if scores[best] > 0 else category_order[-1]


# ─── Revisão Interativa ───────────────────────────────────────────────────────

def review_channel(channel_name: str, sample_title: str, sample_lang: str,
                   category_order: list[str],
                   category_keywords: dict[str, list[str]]) -> tuple[str, str]:
    """Exibe sugestão e permite que o usuário confirme ou corrija."""
    suggested_cat = suggest_category(channel_name, sample_title, category_order, category_keywords)

    print(f"\n{'─' * 62}")
    print(f"  🆕 Canal    : {channel_name}")
    print(f"  📹 Título   : {sample_title[:70]}")
    print(f"  🔍 Sugestão : [{suggested_cat}]  [{sample_lang}]")

    # — Categoria —
    print("\n  Categorias:")
    for i, cat in enumerate(category_order, 1):
        marker = "→" if cat == suggested_cat else " "
        print(f"    {marker} {i}. {cat}")

    while True:
        choice = input(
            f"\n  Categoria [1–{len(category_order)}, Enter = '{suggested_cat}']: "
        ).strip()
        if choice == "":
            category = suggested_cat
            break
        if choice.isdigit() and 1 <= int(choice) <= len(category_order):
            category = category_order[int(choice) - 1]
            break
        print("  ⚠️  Escolha inválida.")

    # — Idioma —
    lang_labels = [("pt", "Português"), ("en", "English")]
    print("\n  Idioma:")
    for i, (code, label) in enumerate(lang_labels, 1):
        marker = "→" if code == sample_lang else " "
        print(f"    {marker} {i}. {label}")

    while True:
        choice = input(f"\n  Idioma [1–2, Enter = '{sample_lang}']: ").strip()
        if choice == "":
            language = sample_lang
            break
        elif choice in ("1", "2"):
            language = lang_labels[int(choice) - 1][0]
            break
        print("  ⚠️  Escolha inválida.")

    print(f"\n  ✅ {channel_name}  →  {category} / {language}")
    return category, language


# ─── Ordenação ────────────────────────────────────────────────────────────────

def sort_key(video: dict, channels: dict, category_order: list[str]) -> tuple:
    ch = channels.get(video["channel_id"], {})
    category = ch.get("category", category_order[-1])
    language = ch.get("language", "en")

    cat_index  = category_order.index(category) if category in category_order else len(category_order)
    lang_index = 0 if language == "pt" else 1
    chan_name  = ch.get("name", video["channel_name"]).lower()
    published  = video["published_at"]

    return (cat_index, lang_index, chan_name, published)


# ─── Reordenação da Playlist ──────────────────────────────────────────────────

def orders_match(current_ids: list[str], sorted_videos: list[dict]) -> bool:
    """Verifica se a playlist já está na ordem correta."""
    sorted_ids = [v["video_id"] for v in sorted_videos]
    return current_ids == sorted_ids


def compute_moves(current_ids: list[str], target_ids: list[str]) -> int:
    """
    Calcula quantos vídeos precisam ser movidos (sem fazer chamadas de API).

    Percorre target_ids da esquerda para direita simulando o estado da playlist.
    Sempre que o item correto não está na posição esperada, contabiliza um move.
    Complexidade: O(n²) — aceitável para playlists de até alguns milhares de itens.
    """
    working = list(current_ids)
    moves = 0
    for target_pos, vid in enumerate(target_ids):
        current_pos = working.index(vid)
        if current_pos != target_pos:
            working.pop(current_pos)
            working.insert(target_pos, vid)
            moves += 1
    return moves


def reorder_incremental(youtube, playlist_id: str, sorted_videos: list[dict],
                        item_id_map: dict[str, str],
                        current_ids: list[str]) -> int:
    """
    Reordena a playlist movendo apenas os vídeos que estão fora de posição.

    Algoritmo:
      - Mantém `working`, espelho local do estado da playlist no servidor.
      - Percorre a ordem alvo da esquerda para direita.
      - Quando um vídeo não está na posição esperada, chama playlistItems.update
        com sua posição alvo e atualiza `working` para refletir o novo estado.
      - Vídeos já no lugar certo são pulados sem custo de quota.

    Custo de quota: 50 unidades × (número de vídeos movidos).
    Caso típico (playlist quase ordenada + poucos vídeos novos): custo mínimo.
    Pior caso (ordem completamente invertida): 50 × N unidades.

    Retorna o número de vídeos efetivamente movidos.
    """
    target_ids = [v["video_id"] for v in sorted_videos]
    video_title = {v["video_id"]: v["title"] for v in sorted_videos}

    working = list(current_ids)
    moved = 0
    total_to_move = compute_moves(list(current_ids), target_ids)

    if total_to_move == 0:
        return 0

    print(f"\n🔄 Movendo {total_to_move} vídeo(s) de {len(target_ids)} na playlist...")
    print(f"   Custo estimado: ~{total_to_move * 50} unidades de quota")

    for target_pos, vid in enumerate(target_ids):
        current_pos = working.index(vid)
        if current_pos == target_pos:
            continue  # já está no lugar — sem custo de quota

        try:
            youtube.playlistItems().update(
                part="snippet",
                body={
                    "id": item_id_map[vid],
                    "snippet": {
                        "playlistId": playlist_id,
                        "position": target_pos,
                        "resourceId": {
                            "kind": "youtube#video",
                            "videoId": vid,
                        },
                    },
                },
            ).execute()
        except HttpError as e:
            print(f"   ⚠️  Erro ao mover \'{video_title.get(vid, vid)[:40]}\': {e}")
            continue  # mantém working inalterado para não desincronizar

        # Atualiza o espelho local para refletir o estado real do servidor
        working.pop(current_pos)
        working.insert(target_pos, vid)
        moved += 1

        if moved % 10 == 0 or moved == total_to_move:
            print(f"      {moved}/{total_to_move} movidos...")

    print(f"\n✅ {moved} vídeo(s) reposicionado(s) com sucesso!")
    return moved

# ─── Main ─────────────────────────────────────────────────────────────────────

def main() -> None:
    print("🎬  YouTube Queue Organizer\n")

    creds   = get_credentials()
    youtube = build_youtube(creds)
    config  = load_config()
    playlist_id      = config["playlist_id"]
    category_order   = config["category_order"]
    category_keywords = config["category_keywords"]
    channels = load_channels()

    # ── Buscar itens da playlist ──────────────────────────────────────────────
    print(f"📥 Buscando itens da playlist...")
    playlist_items = get_playlist_items(youtube, playlist_id)

    if not playlist_items:
        print("   Playlist vazia. Nada a fazer.")
        return

    print(f"   {len(playlist_items)} vídeos encontrados.")

    video_ids = [item["contentDetails"]["videoId"] for item in playlist_items]

    # ── Buscar detalhes dos vídeos ────────────────────────────────────────────
    print("📡 Buscando metadados dos vídeos...")
    video_details = get_video_details(youtube, video_ids)

    # ── Montar lista de vídeos e identificar canais novos ─────────────────────
    videos: list[dict] = []
    new_channels: dict[str, dict] = {}  # channel_id → info para revisão
    item_id_map: dict[str, str] = {}    # video_id → playlistItem id

    for item in playlist_items:
        video_id = item["contentDetails"]["videoId"]
        item_id_map[video_id] = item["id"]

        snippet = video_details.get(video_id)
        if not snippet:
            print(f"   ⚠️  Vídeo {video_id} indisponível (privado/removido), ignorado.")
            continue

        channel_id   = snippet["channelId"]
        channel_name = snippet["channelTitle"]
        title        = snippet["title"]
        published_at = snippet["publishedAt"]
        api_lang     = snippet.get("defaultAudioLanguage")

        videos.append({
            "video_id":     video_id,
            "title":        title,
            "channel_id":   channel_id,
            "channel_name": channel_name,
            "published_at": published_at,
        })

        # Registrar canal novo (apenas o primeiro vídeo como amostra)
        if channel_id not in channels and channel_id not in new_channels:
            new_channels[channel_id] = {
                "name":         channel_name,
                "sample_title": title,
                "sample_lang":  detect_language(title, api_lang),
            }

    # ── Revisão de canais novos ───────────────────────────────────────────────
    if new_channels:
        print(f"\n🔍 {len(new_channels)} canal(is) novo(s) para classificar:")
        for channel_id, info in new_channels.items():
            category, language = review_channel(
                info["name"], info["sample_title"], info["sample_lang"],
                category_order, category_keywords,
            )
            channels[channel_id] = {
                "name":     info["name"],
                "category": category,
                "language": language,
            }
        save_channels(channels)
        print(f"\n💾 Mapeamentos salvos em {CHANNELS_FILE}")
    else:
        print("✅ Todos os canais já classificados.")

    # ── Ordenar ───────────────────────────────────────────────────────────────
    sorted_videos = sorted(videos, key=lambda v: sort_key(v, channels, category_order))
    current_order = [item["contentDetails"]["videoId"] for item in playlist_items
                     if item["contentDetails"]["videoId"] in video_details]

    # ── Preview ───────────────────────────────────────────────────────────────
    print(f"\n{'═' * 62}")
    print("📋  Preview da nova ordem:")
    print(f"{'═' * 62}")
    current_section = None
    for i, v in enumerate(sorted_videos):
        ch = channels.get(v["channel_id"], {})
        section = f"{ch.get('category', '?')}  /  {ch.get('language', '?').upper()}"
        if section != current_section:
            print(f"\n  ── {section} ──")
            current_section = section
        print(f"  {i + 1:3}.  [{v['channel_name'][:25]:<25}]  {v['title'][:45]}")
    print()

    # ── Calcular impacto antes de confirmar ──────────────────────────────────
    QUOTA_DAILY_LIMIT = 10_000
    QUOTA_PER_MOVE    = 50

    target_ids   = [v["video_id"] for v in sorted_videos]
    moves_needed = compute_moves(current_order, target_ids)

    if moves_needed == 0:
        print("✅ Playlist já está na ordem correta. Nenhuma alteração necessária.")
        return

    quota_cost    = moves_needed * QUOTA_PER_MOVE
    quota_max     = len(sorted_videos) * QUOTA_PER_MOVE

    if quota_cost > QUOTA_DAILY_LIMIT:
        print(f"\n  ⚠️  ATENÇÃO: {moves_needed} vídeo(s) precisam ser movidos "
              f"(~{quota_cost} unidades de quota).")
        print(f"      O limite diário da API é {QUOTA_DAILY_LIMIT} unidades.")
        print("      A operação pode falhar no meio da execução.")
        print("      Sugestão: divida em duas execuções em dias diferentes,")
        print("      ou aguarde a cota ser reiniciada (meia-noite, horário do Pacífico).")
    else:
        print(f"\n  ℹ️  {moves_needed} vídeo(s) precisam ser movidos "
              f"(~{quota_cost} unidades de quota de {quota_max} no máximo).")

    # ── Confirmar e aplicar ───────────────────────────────────────────────────
    confirm = input("\nAplicar esta ordem na sua playlist do YouTube? [s/N]: ").strip().lower()
    if confirm not in ("s", "sim", "y", "yes"):
        print("Cancelado. Nenhuma alteração feita.")
        return

    reorder_incremental(youtube, playlist_id, sorted_videos, item_id_map, current_order)


if __name__ == "__main__":
    main()
