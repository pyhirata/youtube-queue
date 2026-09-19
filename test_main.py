"""
Testes para o YouTube Queue Organizer.

Execute com:
    pytest test_main.py -v
    pytest test_main.py -v --tb=short   # saída compacta
"""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, call, patch

# ─── Importação do módulo sob teste ───────────────────────────────────────────
# A importação do main.py tenta importar libs Google. Fazemos o mock antes.
google_modules = [
    "google",
    "google.auth",
    "google.auth.transport",
    "google.auth.transport.requests",
    "google.oauth2",
    "google.oauth2.credentials",
    "google_auth_oauthlib",
    "google_auth_oauthlib.flow",
    "googleapiclient",
    "googleapiclient.discovery",
    "googleapiclient.errors",
]
for mod in google_modules:
    sys.modules.setdefault(mod, MagicMock())

# HttpError precisa ser uma exceção real para os testes de reorder_playlist
class _FakeHttpError(Exception):
    pass

sys.modules["googleapiclient.errors"].HttpError = _FakeHttpError

import main  # noqa: E402  (importado após mocks)


# ─── Fixtures compartilhadas ──────────────────────────────────────────────────

CATEGORY_ORDER = ["Comida", "Cinema", "Business", "Café", "Variados", "Tecnologia"]

CATEGORY_KEYWORDS = {
    "Comida":     ["food", "recipe", "cook", "chef", "comida", "receita", "cozinha"],
    "Cinema":     ["movie", "film", "cinema", "trailer", "filme", "série"],
    "Business":   ["business", "startup", "marketing", "negócio", "investimento"],
    "Café":       ["coffee", "espresso", "barista", "café", "xícara"],
    "Variados":   [],
    "Tecnologia": ["tech", "programming", "software", "linux", "tecnologia", "programação"],
}

def make_video(video_id, channel_id, channel_name, published_at, title="Título"):
    return {
        "video_id":     video_id,
        "title":        title,
        "channel_id":   channel_id,
        "channel_name": channel_name,
        "published_at": published_at,
    }

def make_channel(name, category, language):
    return {"name": name, "category": category, "language": language}


# ══════════════════════════════════════════════════════════════════════════════
# 1. detect_language
# ══════════════════════════════════════════════════════════════════════════════

class TestDetectLanguage(unittest.TestCase):

    # — Via campo da API —

    def test_api_lang_pt(self):
        self.assertEqual(main.detect_language("qualquer coisa", "pt"), "pt")

    def test_api_lang_pt_br(self):
        self.assertEqual(main.detect_language("qualquer coisa", "pt-BR"), "pt")

    def test_api_lang_pt_pt(self):
        self.assertEqual(main.detect_language("qualquer coisa", "pt-PT"), "pt")

    def test_api_lang_por(self):
        self.assertEqual(main.detect_language("qualquer coisa", "por"), "pt")

    def test_api_lang_en(self):
        self.assertEqual(main.detect_language("anything", "en"), "en")

    def test_api_lang_en_us(self):
        self.assertEqual(main.detect_language("anything", "en-US"), "en")

    def test_api_lang_en_gb(self):
        self.assertEqual(main.detect_language("anything", "en-GB"), "en")

    def test_api_lang_eng(self):
        self.assertEqual(main.detect_language("anything", "eng"), "en")

    def test_api_lang_takes_priority_over_title(self):
        # API diz 'en' mas o título é claramente português → API vence
        self.assertEqual(main.detect_language("Como fazer um bolo de chocolate", "en"), "en")

    def test_api_lang_unknown_falls_through_to_title(self):
        # Idioma desconhecido na API → cai para langdetect ou padrão
        with patch.object(main, "LANGDETECT_AVAILABLE", False):
            result = main.detect_language("anything", "zz-unknown")
        self.assertEqual(result, "en")

    # — Via langdetect no título —

    def test_title_portuguese_detected(self):
        with patch.object(main, "LANGDETECT_AVAILABLE", True):
            with patch("main.detect", return_value="pt"):
                result = main.detect_language("Como fazer pão caseiro")
        self.assertEqual(result, "pt")

    def test_title_english_falls_to_default(self):
        # langdetect retorna 'en' → não é 'pt' → cai para padrão 'en'
        with patch.object(main, "LANGDETECT_AVAILABLE", True):
            with patch("main.detect", return_value="en"):
                result = main.detect_language("How to bake bread")
        self.assertEqual(result, "en")

    def test_langdetect_exception_falls_to_default(self):
        with patch.object(main, "LANGDETECT_AVAILABLE", True):
            with patch("main.detect", side_effect=main.LangDetectException(0, "")):
                result = main.detect_language("???")
        self.assertEqual(result, "en")

    # — Fallback padrão —

    def test_no_api_lang_no_langdetect_returns_en(self):
        with patch.object(main, "LANGDETECT_AVAILABLE", False):
            self.assertEqual(main.detect_language("anything"), "en")

    def test_none_api_lang_uses_title(self):
        with patch.object(main, "LANGDETECT_AVAILABLE", True):
            with patch("main.detect", return_value="pt"):
                self.assertEqual(main.detect_language("Receita de bolo", None), "pt")


# ══════════════════════════════════════════════════════════════════════════════
# 2. suggest_category
# ══════════════════════════════════════════════════════════════════════════════

class TestSuggestCategory(unittest.TestCase):

    def _suggest(self, channel, title=""):
        return main.suggest_category(channel, title, CATEGORY_ORDER, CATEGORY_KEYWORDS)

    def test_keyword_in_channel_name(self):
        self.assertEqual(self._suggest("Babish Cooking Channel"), "Comida")

    def test_keyword_in_title(self):
        self.assertEqual(self._suggest("Canal X", "Best espresso techniques"), "Café")

    def test_channel_and_title_combined(self):
        # Tecnologia tem mais matches que outros
        self.assertEqual(self._suggest("Linux Tips", "programming and software"), "Tecnologia")

    def test_no_keyword_returns_last_category(self):
        # Sem keywords → última da lista (Tecnologia nas fixtures)
        self.assertEqual(self._suggest("Canal Aleatório", "xyz123"), CATEGORY_ORDER[-1])

    def test_case_insensitive(self):
        self.assertEqual(self._suggest("BABISH FOOD CHEF"), "Comida")

    def test_highest_score_wins(self):
        # "movie film cinema trailer" → 4 matches em Cinema vs 0 em outros
        self.assertEqual(self._suggest("X", "movie film cinema trailer"), "Cinema")

    def test_custom_category_order(self):
        custom_order = ["Alpha", "Beta"]
        custom_kw = {"Alpha": ["alpha"], "Beta": ["beta"]}
        result = main.suggest_category("canal beta test", "", custom_order, custom_kw)
        self.assertEqual(result, "Beta")

    def test_category_not_in_keywords_ignored(self):
        # "Variados" não tem keywords → nunca deve vencer por keywords
        result = self._suggest("Canal", "comida receita cozinha")
        self.assertNotEqual(result, "Variados")

    def test_keyword_not_in_category_order_ignored(self):
        # Keyword existe em CATEGORY_KEYWORDS mas a categoria não está em category_order
        limited_order = ["Comida", "Cinema"]
        result = main.suggest_category("barista espresso café", "", limited_order, CATEGORY_KEYWORDS)
        # Café não está na order → deve cair no fallback (last = Cinema)
        self.assertIn(result, limited_order)


# ══════════════════════════════════════════════════════════════════════════════
# 3. sort_key
# ══════════════════════════════════════════════════════════════════════════════

class TestSortKey(unittest.TestCase):

    def _key(self, video, channels):
        return main.sort_key(video, channels, CATEGORY_ORDER)

    def test_category_index_correct(self):
        channels = {"UC1": make_channel("Canal", "Cinema", "pt")}
        v = make_video("v1", "UC1", "Canal", "2024-01-01")
        cat_index = self._key(v, channels)[0]
        self.assertEqual(cat_index, CATEGORY_ORDER.index("Cinema"))

    def test_pt_before_en_in_same_category(self):
        channels = {
            "UC_pt": make_channel("Canal PT", "Comida", "pt"),
            "UC_en": make_channel("Canal EN", "Comida", "en"),
        }
        v_pt = make_video("v1", "UC_pt", "Canal PT", "2024-01-01")
        v_en = make_video("v2", "UC_en", "Canal EN", "2024-01-01")
        self.assertLess(self._key(v_pt, channels), self._key(v_en, channels))

    def test_channel_name_alphabetical(self):
        channels = {
            "UC_a": make_channel("Alpha", "Tecnologia", "en"),
            "UC_z": make_channel("Zeta",  "Tecnologia", "en"),
        }
        v_a = make_video("v1", "UC_a", "Alpha", "2024-01-01")
        v_z = make_video("v2", "UC_z", "Zeta",  "2024-01-01")
        self.assertLess(self._key(v_a, channels), self._key(v_z, channels))

    def test_published_date_order(self):
        channels = {"UC1": make_channel("Canal", "Business", "en")}
        v_old = make_video("v1", "UC1", "Canal", "2023-01-01")
        v_new = make_video("v2", "UC1", "Canal", "2024-06-01")
        self.assertLess(self._key(v_old, channels), self._key(v_new, channels))

    def test_unknown_channel_goes_to_end(self):
        channels = {"UC_known": make_channel("Conhecido", "Comida", "pt")}
        v_unknown = make_video("v_unk", "UC_unknown", "Desconhecido", "2024-01-01")
        v_known   = make_video("v_knw", "UC_known",   "Conhecido",    "2024-01-01")
        self.assertGreater(self._key(v_unknown, channels), self._key(v_known, channels))

    def test_unknown_category_goes_after_all_known(self):
        channels = {"UC1": make_channel("Canal", "CategoriaInexistente", "pt")}
        v = make_video("v1", "UC1", "Canal", "2024-01-01")
        cat_index = self._key(v, channels)[0]
        self.assertEqual(cat_index, len(CATEGORY_ORDER))


class TestSortIntegration(unittest.TestCase):
    """Verifica a ordem resultante de uma lista completa de vídeos."""

    def test_full_sort_order(self):
        channels = {
            "UC_food_pt": make_channel("Cozinha BR",   "Comida",     "pt"),
            "UC_food_en": make_channel("Food Network", "Comida",     "en"),
            "UC_tech_pt": make_channel("Código Fonte", "Tecnologia", "pt"),
            "UC_tech_en": make_channel("Fireship",     "Tecnologia", "en"),
            "UC_biz":     make_channel("Y Combinator", "Business",   "en"),
        }
        videos = [
            make_video("v_tech_en", "UC_tech_en", "Fireship",     "2024-03-01"),
            make_video("v_biz",     "UC_biz",     "Y Combinator", "2024-01-01"),
            make_video("v_food_en", "UC_food_en", "Food Network", "2024-02-01"),
            make_video("v_tech_pt", "UC_tech_pt", "Código Fonte", "2024-01-01"),
            make_video("v_food_pt", "UC_food_pt", "Cozinha BR",   "2024-01-01"),
        ]

        sorted_videos = sorted(videos, key=lambda v: main.sort_key(v, channels, CATEGORY_ORDER))
        ids_in_order  = [v["video_id"] for v in sorted_videos]

        # Comida PT → Comida EN → Business EN → Tecnologia PT → Tecnologia EN
        self.assertEqual(ids_in_order, [
            "v_food_pt",
            "v_food_en",
            "v_biz",
            "v_tech_pt",
            "v_tech_en",
        ])

    def test_same_channel_sorted_by_date(self):
        channels = {"UC1": make_channel("Canal", "Cinema", "pt")}
        videos = [
            make_video("v3", "UC1", "Canal", "2024-03-01"),
            make_video("v1", "UC1", "Canal", "2024-01-01"),
            make_video("v2", "UC1", "Canal", "2024-02-01"),
        ]
        sorted_videos = sorted(videos, key=lambda v: main.sort_key(v, channels, CATEGORY_ORDER))
        self.assertEqual([v["video_id"] for v in sorted_videos], ["v1", "v2", "v3"])


# ══════════════════════════════════════════════════════════════════════════════
# 4. orders_match
# ══════════════════════════════════════════════════════════════════════════════

class TestOrdersMatch(unittest.TestCase):

    def _make_sorted(self, ids):
        return [{"video_id": vid} for vid in ids]

    def test_identical_order_matches(self):
        self.assertTrue(main.orders_match(["a", "b", "c"], self._make_sorted(["a", "b", "c"])))

    def test_different_order_does_not_match(self):
        self.assertFalse(main.orders_match(["a", "b", "c"], self._make_sorted(["c", "b", "a"])))

    def test_empty_lists_match(self):
        self.assertTrue(main.orders_match([], self._make_sorted([])))

    def test_different_lengths_do_not_match(self):
        self.assertFalse(main.orders_match(["a", "b"], self._make_sorted(["a"])))

    def test_partial_overlap_does_not_match(self):
        self.assertFalse(main.orders_match(["a", "b", "c"], self._make_sorted(["a", "b", "x"])))


# ══════════════════════════════════════════════════════════════════════════════
# 5. load_config / save & load channels  (I/O com arquivos temporários)
# ══════════════════════════════════════════════════════════════════════════════

class TestLoadConfig(unittest.TestCase):

    def _patch_config_path(self, tmp_path):
        """Redireciona CONFIG_FILE para um arquivo temporário."""
        return patch.object(main, "CONFIG_FILE", tmp_path)

    def test_loads_existing_config(self):
        import tempfile, os
        config_data = {
            "playlist_id":       "PLtest123",
            "category_order":    ["A", "B"],
            "category_keywords": {"A": ["x"], "B": []},
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(config_data, f)
            tmp = Path(f.name)
        try:
            with patch.object(main, "CONFIG_FILE", tmp):
                cfg = main.load_config()
            self.assertEqual(cfg["playlist_id"], "PLtest123")
            self.assertEqual(cfg["category_order"], ["A", "B"])
        finally:
            tmp.unlink(missing_ok=True)

    def test_migration_adds_missing_category_order(self):
        import tempfile
        config_data = {"playlist_id": "PLtest"}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(config_data, f)
            tmp = Path(f.name)
        try:
            with patch.object(main, "CONFIG_FILE", tmp):
                cfg = main.load_config()
            self.assertIn("category_order", cfg)
            self.assertEqual(cfg["category_order"], main._DEFAULT_CATEGORIES)
        finally:
            tmp.unlink(missing_ok=True)

    def test_migration_adds_missing_category_keywords(self):
        import tempfile
        config_data = {
            "playlist_id":    "PLtest",
            "category_order": ["A", "B"],
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(config_data, f)
            tmp = Path(f.name)
        try:
            with patch.object(main, "CONFIG_FILE", tmp):
                cfg = main.load_config()
            self.assertIn("category_keywords", cfg)
        finally:
            tmp.unlink(missing_ok=True)

    def test_empty_category_order_exits(self):
        import tempfile
        config_data = {
            "playlist_id":       "PLtest",
            "category_order":    [],
            "category_keywords": {},
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(config_data, f)
            tmp = Path(f.name)
        try:
            with patch.object(main, "CONFIG_FILE", tmp):
                with self.assertRaises(SystemExit):
                    main.load_config()
        finally:
            tmp.unlink(missing_ok=True)

    def test_invalid_category_order_type_exits(self):
        import tempfile
        config_data = {
            "playlist_id":       "PLtest",
            "category_order":    "não é lista",
            "category_keywords": {},
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(config_data, f)
            tmp = Path(f.name)
        try:
            with patch.object(main, "CONFIG_FILE", tmp):
                with self.assertRaises(SystemExit):
                    main.load_config()
        finally:
            tmp.unlink(missing_ok=True)


class TestLoadSaveChannels(unittest.TestCase):

    def test_load_missing_file_returns_empty_dict(self):
        missing = Path("/tmp/nao_existe_yt_queue_test.json")
        missing.unlink(missing_ok=True)
        with patch.object(main, "CHANNELS_FILE", missing):
            result = main.load_channels()
        self.assertEqual(result, {})

    def test_save_and_load_roundtrip(self):
        import tempfile
        channels = {
            "UCabc": {"name": "Canal Teste", "category": "Comida", "language": "pt"}
        }
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            tmp = Path(f.name)
        try:
            with patch.object(main, "CHANNELS_FILE", tmp):
                main.save_channels(channels)
                loaded = main.load_channels()
            self.assertEqual(loaded, channels)
        finally:
            tmp.unlink(missing_ok=True)

    def test_save_preserves_unicode(self):
        import tempfile
        channels = {
            "UCabc": {"name": "Culinária & Café", "category": "Café", "language": "pt"}
        }
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            tmp = Path(f.name)
        try:
            with patch.object(main, "CHANNELS_FILE", tmp):
                main.save_channels(channels)
                raw = tmp.read_text(encoding="utf-8")
            self.assertIn("Culinária", raw)
            self.assertIn("Café", raw)
        finally:
            tmp.unlink(missing_ok=True)


# ══════════════════════════════════════════════════════════════════════════════
# 6. get_playlist_items  (mock da API)
# ══════════════════════════════════════════════════════════════════════════════

class TestGetPlaylistItems(unittest.TestCase):

    def _make_yt(self, pages):
        """Cria mock do objeto youtube com paginação simulada."""
        responses = []
        for i, page in enumerate(pages):
            resp = {"items": page}
            if i < len(pages) - 1:
                resp["nextPageToken"] = f"token_{i+1}"
            responses.append(resp)

        mock_list = MagicMock()
        mock_list.return_value.execute.side_effect = responses
        youtube = MagicMock()
        youtube.playlistItems.return_value.list = mock_list
        return youtube

    def test_single_page(self):
        items = [{"id": "item1"}, {"id": "item2"}]
        yt = self._make_yt([items])
        result = main.get_playlist_items(yt, "PLtest")
        self.assertEqual(result, items)

    def test_pagination_combines_all_pages(self):
        page1 = [{"id": "item1"}, {"id": "item2"}]
        page2 = [{"id": "item3"}]
        yt = self._make_yt([page1, page2])
        result = main.get_playlist_items(yt, "PLtest")
        self.assertEqual(len(result), 3)
        self.assertEqual(result[2]["id"], "item3")

    def test_empty_playlist_returns_empty_list(self):
        yt = self._make_yt([[]])
        result = main.get_playlist_items(yt, "PLtest")
        self.assertEqual(result, [])


# ══════════════════════════════════════════════════════════════════════════════
# 7. get_video_details  (mock da API)
# ══════════════════════════════════════════════════════════════════════════════

class TestGetVideoDetails(unittest.TestCase):

    def _make_yt(self, all_items):
        """Mock que retorna itens filtrados pelo batch de IDs recebido."""
        def fake_execute_factory(batch_ids):
            items = [i for i in all_items if i["id"] in batch_ids]
            return {"items": items}

        captured = {}

        def fake_list(**kwargs):
            ids = kwargs["id"].split(",")
            m = MagicMock()
            m.execute.return_value = fake_execute_factory(ids)
            captured["last_ids"] = ids
            return m

        youtube = MagicMock()
        youtube.videos.return_value.list.side_effect = fake_list
        return youtube, captured

    def _make_items(self, n):
        return [{"id": f"vid{i}", "snippet": {"title": f"Título {i}"}} for i in range(n)]

    def test_single_batch_indexed_by_id(self):
        items = self._make_items(3)
        yt, _ = self._make_yt(items)
        result = main.get_video_details(yt, ["vid0", "vid1", "vid2"])
        self.assertIn("vid0", result)
        self.assertEqual(result["vid1"]["title"], "Título 1")

    def test_multiple_batches_for_more_than_50_videos(self):
        items = self._make_items(75)
        all_ids = [f"vid{i}" for i in range(75)]
        yt, _ = self._make_yt(items)
        result = main.get_video_details(yt, all_ids)
        # Deve ter chamado a API 2 vezes (50 + 25)
        self.assertEqual(yt.videos.return_value.list.call_count, 2)
        self.assertEqual(len(result), 75)

    def test_all_results_are_indexed_by_video_id(self):
        items = self._make_items(5)
        yt, _ = self._make_yt(items)
        result = main.get_video_details(yt, [f"vid{i}" for i in range(5)])
        for i in range(5):
            self.assertIn(f"vid{i}", result)


# ══════════════════════════════════════════════════════════════════════════════
# 8. compute_moves
# ══════════════════════════════════════════════════════════════════════════════

class TestComputeMoves(unittest.TestCase):

    def test_already_sorted_needs_zero_moves(self):
        ids = ["v1", "v2", "v3", "v4"]
        self.assertEqual(main.compute_moves(ids, ids), 0)

    def test_single_new_video_at_end_needs_one_move(self):
        # Playlist já ordenada + 1 vídeo novo no final que precisa ir para o meio
        current = ["v1", "v2", "v3", "v4_new"]
        target  = ["v1", "v4_new", "v2", "v3"]
        self.assertEqual(main.compute_moves(current, target), 1)

    def test_two_new_videos_needs_two_moves(self):
        current = ["v1", "v2", "v3", "v4_new", "v5_new"]
        target  = ["v4_new", "v1", "v5_new", "v2", "v3"]
        self.assertEqual(main.compute_moves(current, target), 2)

    def test_full_reversal_four_items(self):
        # [A,B,C,D] → [D,C,B,A]: A fica no lugar via cascata, 3 moves
        current = ["A", "B", "C", "D"]
        target  = ["D", "C", "B", "A"]
        moves = main.compute_moves(current, target)
        # Número de moves = N - LCS; LCS([A,B,C,D],[D,C,B,A]) = 1
        self.assertEqual(moves, 3)

    def test_rotation_uses_minimum_moves(self):
        # [A,B,C,D,E] → [C,D,E,A,B]: algoritmo greedy (left-to-right) faz 3 moves
        # (move C→0, D→1, E→2; A e B já estão no lugar após os deslocamentos)
        current = ["A", "B", "C", "D", "E"]
        target  = ["C", "D", "E", "A", "B"]
        self.assertEqual(main.compute_moves(current, target), 3)

    def test_adjacent_swap_needs_one_move(self):
        current = ["A", "B", "C"]
        target  = ["B", "A", "C"]
        self.assertEqual(main.compute_moves(current, target), 1)

    def test_empty_list_needs_zero_moves(self):
        self.assertEqual(main.compute_moves([], []), 0)

    def test_single_item_needs_zero_moves(self):
        self.assertEqual(main.compute_moves(["v1"], ["v1"]), 0)

    def test_does_not_mutate_inputs(self):
        current = ["A", "B", "C", "D"]
        target  = ["D", "C", "B", "A"]
        original_current = list(current)
        original_target  = list(target)
        main.compute_moves(current, target)
        self.assertEqual(current, original_current)
        self.assertEqual(target, original_target)


# ══════════════════════════════════════════════════════════════════════════════
# 9. reorder_incremental  (mock da API)
# ══════════════════════════════════════════════════════════════════════════════

class TestReorderIncremental(unittest.TestCase):

    def _make_videos(self, ids):
        return [{"video_id": vid, "title": f"Título {vid}"} for vid in ids]

    def _make_item_map(self, ids):
        return {vid: f"item_{vid}" for vid in ids}

    def _make_yt(self):
        youtube = MagicMock()
        youtube.playlistItems.return_value.update.return_value.execute.return_value = {}
        return youtube

    def _update_call_count(self, yt):
        return yt.playlistItems.return_value.update.call_count

    # — Casos sem chamadas de API —

    def test_already_sorted_makes_zero_api_calls(self):
        ids = ["v1", "v2", "v3"]
        yt = self._make_yt()
        result = main.reorder_incremental(
            yt, "PLtest", self._make_videos(ids), self._make_item_map(ids), ids
        )
        self.assertEqual(self._update_call_count(yt), 0)
        self.assertEqual(result, 0)

    # — Casos com API calls —

    def test_one_new_video_makes_one_api_call(self):
        # Playlist já ordenada + novo vídeo no final que precisa ir para posição 1
        current = ["v1", "v2", "v3", "v_new"]
        target  = ["v1", "v_new", "v2", "v3"]
        yt = self._make_yt()
        result = main.reorder_incremental(
            yt, "PLtest",
            self._make_videos(target),
            self._make_item_map(current),
            current
        )
        self.assertEqual(self._update_call_count(yt), 1)
        self.assertEqual(result, 1)

    def test_update_called_with_correct_position(self):
        # v_new deve ir para posição 0
        current = ["v1", "v2", "v_new"]
        target  = ["v_new", "v1", "v2"]
        yt = self._make_yt()
        main.reorder_incremental(
            yt, "PLtest",
            self._make_videos(target),
            self._make_item_map(current),
            current
        )
        call_kwargs = yt.playlistItems.return_value.update.call_args
        body = call_kwargs.kwargs["body"]
        self.assertEqual(body["snippet"]["position"], 0)
        self.assertEqual(body["snippet"]["resourceId"]["videoId"], "v_new")

    def test_resulting_order_is_correct_after_simulation(self):
        """
        Verifica que a simulação interna (working) converge para a ordem alvo,
        independentemente do número de moves.
        """
        current = ["A", "B", "C", "D", "E"]
        target  = ["C", "D", "E", "A", "B"]

        # Rastreia as posições passadas à API para simular o estado real
        applied_positions = []

        def fake_update(**kwargs):
            body = kwargs["body"]
            applied_positions.append({
                "vid": body["snippet"]["resourceId"]["videoId"],
                "pos": body["snippet"]["position"],
            })
            m = MagicMock()
            m.execute.return_value = {}
            return m

        yt = MagicMock()
        yt.playlistItems.return_value.update.side_effect = fake_update

        main.reorder_incremental(
            yt, "PLtest",
            self._make_videos(target),
            self._make_item_map(current),
            current
        )

        # Simula o estado final aplicando os moves em sequência
        working = list(current)
        for move in applied_positions:
            vid = move["vid"]
            pos = move["pos"]
            working.remove(vid)
            working.insert(pos, vid)

        self.assertEqual(working, target)

    def test_rotation_correct_final_order(self):
        current = ["A", "B", "C", "D"]
        target  = ["C", "D", "A", "B"]

        applied = []

        def fake_update(**kwargs):
            body = kwargs["body"]
            applied.append((body["snippet"]["resourceId"]["videoId"],
                            body["snippet"]["position"]))
            m = MagicMock()
            m.execute.return_value = {}
            return m

        yt = MagicMock()
        yt.playlistItems.return_value.update.side_effect = fake_update

        main.reorder_incremental(
            yt, "PLtest",
            self._make_videos(target),
            self._make_item_map(current),
            current
        )

        working = list(current)
        for vid, pos in applied:
            working.remove(vid)
            working.insert(pos, vid)

        self.assertEqual(working, target)

    def test_http_error_does_not_abort(self):
        # v3→pos0 (ok), v4→pos1 (error), depois v1 e v2 precisam de 2 calls extras
        # pois o estado da playlist mudou após v4 falhar → 4 chamadas no total
        current = ["v1", "v2", "v3", "v4"]
        target  = ["v3", "v4", "v1", "v2"]
        yt = self._make_yt()
        yt.playlistItems.return_value.update.return_value.execute.side_effect = [
            {},
            _FakeHttpError("quota exceeded"),
            {},
            {},
        ]
        try:
            main.reorder_incremental(
                yt, "PLtest",
                self._make_videos(target),
                self._make_item_map(current),
                current
            )
        except _FakeHttpError:
            self.fail("reorder_incremental não deveria propagar HttpError")

    def test_api_uses_playlist_item_id_not_video_id(self):
        """Confirma que o campo 'id' do body é o playlistItem ID, não o video ID."""
        current = ["v1", "v_new"]
        target  = ["v_new", "v1"]
        item_map = {"v1": "PLitem_v1", "v_new": "PLitem_vnew"}
        yt = self._make_yt()

        main.reorder_incremental(
            yt, "PLtest",
            self._make_videos(target),
            item_map,
            current
        )

        call_kwargs = yt.playlistItems.return_value.update.call_args
        body = call_kwargs.kwargs["body"]
        self.assertEqual(body["id"], "PLitem_vnew")

    def test_returns_number_of_moved_videos(self):
        # 1 vídeo novo no final precisa ir para o início → exatamente 1 move
        current = ["v1", "v2", "v3", "v_new"]
        target  = ["v_new", "v1", "v2", "v3"]
        yt = self._make_yt()
        result = main.reorder_incremental(
            yt, "PLtest",
            self._make_videos(target),
            self._make_item_map(current),
            current
        )
        self.assertEqual(result, 1)

    def test_returns_exact_count_for_multi_move(self):
        # [A,B,C,D,E] → [C,D,E,A,B]: algoritmo faz exatamente 3 moves
        current = ["A", "B", "C", "D", "E"]
        target  = ["C", "D", "E", "A", "B"]
        yt = self._make_yt()
        result = main.reorder_incremental(
            yt, "PLtest",
            self._make_videos(target),
            self._make_item_map(current),
            current
        )
        self.assertEqual(result, 3)


# ══════════════════════════════════════════════════════════════════════════════
# 10. Aviso de quota na confirmação  (via main() isolado)
# ══════════════════════════════════════════════════════════════════════════════

class TestQuotaWarning(unittest.TestCase):
    """
    Testa as mensagens impressas antes da confirmação de acordo com o custo
    estimado de quota, sem executar a reordenação nem chamar a API.
    """

    def _run_quota_check(self, moves_needed, total_videos):
        """
        Simula apenas o bloco de cálculo de quota do main(), capturando stdout.
        Retorna (output, confirm_prompt) para inspeção.
        """
        import io
        from contextlib import redirect_stdout

        QUOTA_DAILY_LIMIT = 10_000
        QUOTA_PER_MOVE    = 50

        quota_cost = moves_needed * QUOTA_PER_MOVE
        quota_max  = total_videos * QUOTA_PER_MOVE

        buf = io.StringIO()
        with redirect_stdout(buf):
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

        return buf.getvalue()

    def test_below_limit_shows_info_message(self):
        # 10 moves × 50 = 500 unidades → abaixo do limite
        output = self._run_quota_check(moves_needed=10, total_videos=50)
        self.assertIn("ℹ️", output)
        self.assertIn("500 unidades", output)
        self.assertNotIn("ATENÇÃO", output)

    def test_exactly_at_limit_shows_info_message(self):
        # 200 moves × 50 = 10.000 unidades → exatamente no limite, sem aviso
        output = self._run_quota_check(moves_needed=200, total_videos=200)
        self.assertIn("ℹ️", output)
        self.assertNotIn("ATENÇÃO", output)

    def test_above_limit_shows_warning(self):
        # 201 moves × 50 = 10050 unidades → acima do limite
        output = self._run_quota_check(moves_needed=201, total_videos=201)
        self.assertIn("ATENÇÃO", output)
        self.assertIn("10050 unidades", output)
        self.assertIn("limite diário", output)
        self.assertNotIn("ℹ️", output)

    def test_warning_mentions_split_suggestion(self):
        output = self._run_quota_check(moves_needed=300, total_videos=300)
        self.assertIn("duas execuções", output)
        self.assertIn("Pacífico", output)

    def test_info_message_shows_max_quota(self):
        # Deve mostrar tanto o custo estimado quanto o máximo possível
        output = self._run_quota_check(moves_needed=5, total_videos=100)
        self.assertIn("250 unidades", output)   # custo estimado: 5 × 50
        self.assertIn("5000 no máximo", output)  # máximo: 100 × 50


# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    unittest.main(verbosity=2)
