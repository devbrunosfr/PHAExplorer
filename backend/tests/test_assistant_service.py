from __future__ import annotations

import json
import shutil
from pathlib import Path
from urllib.request import Request

import pytest

from backend.app import create_app
from backend.assistant_service import AssistantService

ROOT = Path(__file__).resolve().parents[2]


def service(**config):
    return AssistantService(root=ROOT, config=config)


def test_sqlite_catalog_loads_all_records_aliases_and_project_documents():
    assistant = service()
    assert assistant.db_ready is True
    assert len(assistant.objects) == 2554
    assert len(assistant.by_id) == 2554
    assert len(assistant.alias_records) == 7057
    assert len(assistant.knowledge_docs) == 21
    assert len(assistant.top_questions) == 5
    assert len(assistant.visual_objects) == 32
    assert assistant.metadata["snapshot_retrieved_at"].startswith("2026-11-26")
    assert len({obj["spkid"] for obj in assistant.objects}) == 2554
    assert set(assistant.objects[0]["rawFields"]) == {
        "spkid", "full_name", "pdes", "kind", "neo", "pha", "epoch", "equinox", "e", "a", "i", "om", "w", "ma", "q", "per", "diameter", "H", "moid"
    }


def test_basic_sun_and_earth_questions_use_project_knowledge_without_ollama():
    assistant = service()
    sun = assistant.chat("O que é o Sol?")
    assert sun["intent"] == "project_knowledge"
    assert "estrela no centro do Sistema Solar" in sun["answer"]
    assert any(source["url"] == "https://science.nasa.gov/sun/" for source in sun["sources"])

    earth = assistant.chat("Pode explicar a Terra?")
    assert earth["intent"] == "project_knowledge"


def test_general_astronomy_mass_facts_work_without_ollama_and_resolve_pronouns():
    assistant = service(OLLAMA_MODEL="")
    sun = assistant.chat("Qual é a massa do Sol?")
    assert sun["intent"] == "astronomy_general"
    assert "1,989 × 10³⁰ kg" in sun["answer"]
    assert "base local" not in sun["answer"].casefold()
    assert "catálogo" not in sun["answer"].casefold()
    assert sun["disclaimer"] == "Informação astronômica geral."

    earth = assistant.chat(
        "Qual a massa dela?",
        "mass-follow-up",
        [
            {"role": "user", "content": "O que é a Terra?"},
            {"role": "assistant", "content": "A Terra é um planeta rochoso."},
        ],
    )
    assert earth["intent"] == "astronomy_general"
    assert "5,972 × 10²⁴ kg" in earth["answer"]


def test_standalone_moid_question_is_not_contaminated_by_diameter_history():
    assistant = service(OLLAMA_MODEL="")
    previous = assistant.chat("Quais são os asteroides com maiores diâmetros?", "moid-after-diameter")
    history = [
        {"role": "user", "content": "Quais são os asteroides com maiores diâmetros?"},
        {"role": "assistant", "content": previous["answer"]},
    ]
    result = assistant.chat("O que é MOID?", "moid-after-diameter", history)
    assert result["intent"] == "project_knowledge"
    assert "distância mínima geométrica" in result["answer"]
    assert "não é a distância atual" in result["answer"]


def test_diameter_word_alone_does_not_trigger_top_five_ranking():
    result = service(OLLAMA_MODEL="").chat("Diâmetro")
    assert result["intent"] != "diameter_ranking"
    assert result["cards"] == []


def test_largest_moid_ranking_does_not_use_diameter_values():
    result = service(OLLAMA_MODEL="").chat("5 asteroides com maiores MOID")
    assert result["intent"] == "moid_ranking"
    assert len(result["cards"]) == 5
    assert "MOID" in result["answer"]
    assert "diâmetro publicado" not in result["answer"]


def test_generic_ranking_supports_largest_and_smallest_orbital_periods():
    assistant = service(OLLAMA_MODEL="")
    largest = assistant.chat("5 asteroides com maiores períodos")
    smallest = assistant.chat("5 asteroides com menores períodos")
    assert largest["intent"] == "field_ranking"
    assert smallest["intent"] == "field_ranking"
    assert len(largest["cards"]) == 5
    assert len(smallest["cards"]) == 5
    assert "Período orbital" in largest["answer"]
    assert "Período orbital" in smallest["answer"]
    assert largest["cards"][0]["object_id"] != smallest["cards"][0]["object_id"]


def test_generic_ranking_supports_plural_semimajor_axis_and_rejects_non_astronomy_risk():
    assistant = service(OLLAMA_MODEL="")
    axis = assistant.chat("5 asteroides com maiores semieixos maiores")
    engineering = assistant.chat("O que significa risco em engenharia?")
    assert axis["intent"] == "field_ranking"
    assert len(axis["cards"]) == 5
    assert "Semieixo maior" in axis["answer"]
    assert engineering["intent"] == "out_of_scope"
    assert engineering["cards"] == []


def test_generic_ranking_accepts_natural_orbital_synonyms_and_formats_values():
    assistant = service(OLLAMA_MODEL="")
    duration = assistant.chat("3 asteroides com maior tempo de revolução")
    default_diameter = assistant.chat("Quais são os maiores asteroides?")
    assert duration["intent"] == "field_ranking"
    assert len(duration["cards"]) == 3
    assert "Período orbital" in duration["answer"]
    assert "," in duration["answer"]
    assert default_diameter["intent"] == "diameter_ranking"
    assert "Interpretei ‘maiores asteroides’ como maior diâmetro." in default_diameter["answer"]


def test_classification_followup_does_not_become_moid_ranking():
    assistant = service(OLLAMA_MODEL="")
    first = assistant.chat("5 asteroides com maiores períodos", "classification-followup")
    result = assistant.chat(
        "Mas quais categorias eles são classificados?",
        "classification-followup",
        [
            {"role": "user", "content": "5 asteroides com maiores períodos"},
            {"role": "assistant", "content": first["answer"]},
        ],
    )
    assert result["intent"] == "project_knowledge"
    assert result["cards"] == []
    assert "NEO" in result["answer"]
    assert "PHA" in result["answer"]
    assert "MOID" not in result["answer"]


@pytest.mark.parametrize("word", ["risco", "impacto", "classificador", "classificação", "categoria", "diâmetro"])
def test_ambiguous_domain_word_alone_requests_clarification(word):
    result = service(OLLAMA_MODEL="").chat(word)
    assert result["intent"] == "clarification_needed"
    assert result["cards"] == []


def test_explain_earth_does_not_trigger_current_distance_after_diameter_ranking():
    assistant = service(OLLAMA_MODEL="")
    first = assistant.chat("Quais são os asteroides com maiores diâmetros?", "earth-after-ranking")
    result = assistant.chat(
        "Agora explique a Terra.",
        "earth-after-ranking",
        [
            {"role": "user", "content": "Quais são os asteroides com maiores diâmetros?"},
            {"role": "assistant", "content": first["answer"]},
        ],
    )
    assert result["intent"] not in {"current_position_unavailable", "diameter_ranking"}
    assert result["cards"] == []


@pytest.mark.parametrize("question", [
    "Qual é o maior planeta do Sistema Solar?",
    "A Terra é real?",
    "Qual o tamanho da Terra?",
    "O que significa risco em engenharia?",
    "Qual foi o impacto científico da descoberta?",
    "Quais são as características da Terra?",
    "Mostre como funciona o Sol.",
    "Hoje explique a Terra.",
    "Visualize o conceito de MOID.",
])
def test_ambiguous_trigger_words_do_not_activate_catalog_scene_or_distance_flows(question):
    result = service(OLLAMA_MODEL="").chat(question)
    assert result["intent"] not in {"diameter_ranking", "current_position_unavailable", "risk_ranking", "moid_ranking", "scene_list"}
    assert result["cards"] == []


def test_basic_asteroid_question_is_answered_without_a_catalog_alias():
    result = service().chat("O que é um asteroide?")
    assert result["intent"] == "astronomy_basics"
    assert "corpo menor do Sistema Solar" in result["answer"]
    assert "não produz luz própria" in result["answer"]
    assert result["cards"] == []
    assert any("asteroids" in source["url"] for source in result["sources"])


def test_basic_astronomy_topics_stay_within_the_observatory_scope():
    assistant = service()
    for question, expected in (
        ("O que é a Lua?", "satélite natural da Terra"),
        ("O que é um cometa?", "corpo menor"),
        ("O que é uma estrela?", "plasma"),
        ("O que é uma galáxia?", "sistema de estrelas"),
        ("O que é um buraco negro?", "horizonte de eventos"),
    ):
        result = assistant.chat(question)
        assert result["intent"] == "project_knowledge", question
        assert expected in result["answer"], question


def test_recognizes_name_permanent_provisional_designation_and_spk_id():
    assistant = service()
    for query in ("Quem é Icarus?", "Mostre o 1566", "Encontre 1999 XK136", "Mostre o PHA 20001566"):
        result = assistant.chat(query)
        assert result["intent"] == "object_lookup", query
        assert result["cards"], query

    icarus = assistant.chat("Mostre o PHA 20001566")["cards"][0]
    assert icarus["object_id"] == "20001566"
    assert icarus["display_name"] == "1566 Icarus (1949 MA)"
    assert icarus["focus_available"] is True
    assert icarus["source"]["url"].endswith("sstr=20001566")

    provisional = assistant.chat("Encontre 1999 XK136")["cards"][0]
    assert provisional["display_name"] == "(1999 XK136)"
    assert provisional["catalog_membership"] == "local_database_only"
    assert provisional["focus_available"] is False
    assert provisional["actions"] == []
    assert provisional["provisional_designation"] == "1999 XK136"


def test_object_card_exposes_all_nineteen_fields_and_marks_missing_values():
    result = service().chat("Quais dados vocês têm sobre 1999 XK136?")
    assert result["intent"] == "object_lookup"
    card = result["cards"][0]
    labels = {fact["label"] for fact in card["facts"]}
    assert len(labels) == 19
    assert {"SPK ID", "Nome completo NASA/JPL", "Designação permanente", "Classificação PHA oficial", "MOID: distância mínima entre órbitas"} <= labels
    assert all(fact["value"] not in (None, "") for fact in card["facts"])
    assert card["facts"][4]["value"].startswith("Sim (") or card["facts"][5]["value"].startswith("Sim (")


def test_global_risk_question_uses_all_local_records_and_keeps_moid_limits():
    assistant = service()
    result = assistant.chat("Quais são os asteroides mais perigosos?")
    expected = assistant._closest_moid()
    assert result["intent"] == "risk_ranking"
    assert len(result["cards"]) == 5
    assert [card["object_id"] for card in result["cards"]] == [obj["id"] for obj in expected]
    assert "2.554 registros" in result["answer"]
    assert "menores MOIDs" in result["answer"]
    assert "probabilidade de colisão" in result["answer"]
    assert "classificação de monitoramento" in result["answer"]
    assert all(card["focus_available"] is False for card in result["cards"])


def test_moid_and_diameter_questions_compare_the_complete_database():
    assistant = service()
    moid = assistant.chat("Quais asteroides passam perto da Terra?")
    assert moid["intent"] == "moid_ranking"
    assert [card["object_id"] for card in moid["cards"]] == [obj["id"] for obj in assistant._closest_moid()]
    assert "não informa distância atual" in moid["answer"]

    largest = assistant.chat("Quais são os maiores asteroides?")
    assert largest["intent"] == "diameter_ranking"
    assert "340 de 2.554" in largest["answer"]
    assert [card["object_id"] for card in largest["cards"]] == [obj["id"] for obj in assistant._largest()]

    top_three = assistant.chat("Três asteroides com o maior diâmetro")
    assert top_three["intent"] == "diameter_ranking"
    assert len(top_three["cards"]) == 3
    assert "Os 3 maiores valores" in top_three["answer"]
    assert [card["object_id"] for card in top_three["cards"]] == [obj["id"] for obj in assistant._largest(3)]

    top_two = assistant.chat("Quais são os 2 maiores asteroides por diâmetro?")
    assert len(top_two["cards"]) == 2

    top_five = assistant.chat("Cinco asteroides com maior diâmetro")
    assert len(top_five["cards"]) == 5


def test_five_leigo_topics_and_ml_score_are_routed_to_project_documents():
    assistant = service()
    pha = assistant.chat("O que significa PHA?")
    assert pha["intent"] == "project_knowledge"
    assert "não significa que uma colisão esteja prevista" in pha["answer"]

    orbit = assistant.chat("O que é excentricidade orbital?")
    assert orbit["intent"] == "project_knowledge"
    assert "excentricidade da órbita" in orbit["answer"]
    assert "sem unidade" in orbit["answer"]

    scene = assistant.chat("A cena está em escala real e como foco um objeto?")
    assert scene["intent"] == "scene_explanation"
    assert "escala" in scene["answer"].lower()
    assert "foco" in scene["answer"].lower()

    ml = assistant.chat("O score do modelo ML é chance de impacto?")
    assert ml["intent"] == "project_knowledge"
    assert "não é probabilidade de impacto" in ml["answer"]
    assert "modelo sbdb-reconstructed-v1" in ml["answer"]


def test_catalog_list_separates_scene_from_search_database():
    assistant = service()
    result = assistant.chat("Quais asteroides estão disponíveis no projeto?")
    assert result["intent"] == "catalog_list"
    assert "2.554 registros" in result["answer"]
    assert "32" in result["answer"]
    assert "20001566" in {obj["spkid"] for obj in assistant.objects}
    scene = assistant.chat("Quais asteroides estão disponíveis na cena?")
    assert scene["intent"] == "scene_list"
    assert "32 asteroides" in scene["answer"]
    assert all(obj["name"] in scene["answer"] for obj in assistant.visual_objects)


def test_current_position_is_not_confused_with_moid():
    result = service().chat("Qual é a distância atual de Icarus da Terra?")
    assert result["intent"] == "current_position_unavailable"
    assert "não calcula posição ou distância atual" in result["answer"]
    assert "MOID" in result["answer"]
    assert "tempo real" in result["disclaimer"]


def test_unknown_asteroid_is_not_fabricated_and_nonproject_question_is_out_of_scope():
    result = service().chat("Fale sobre o asteroide inventado Xylophor-999")
    assert result["intent"] == "not_found"
    assert result["cards"] == []
    assert "alias foi inventado" in result["disclaimer"]
    assert service().chat("Quem ganhou o campeonato?")["intent"] == "out_of_scope"


def test_ollama_receives_complete_record_relevant_documents_and_authoritative_base(monkeypatch):
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({"message": {"content": "Icarus tem parâmetros orbitais no registro NASA/JPL."}}).encode()

    def fake_urlopen(request, timeout):
        assert isinstance(request, Request)
        captured["timeout"] = timeout
        captured["body"] = json.loads(request.data.decode())
        return FakeResponse()

    monkeypatch.setattr("backend.assistant_service.urllib.request.urlopen", fake_urlopen)
    result = service(OLLAMA_MODEL="llama3.2", OLLAMA_TIMEOUT_SECONDS=12).chat("Qual é o diâmetro de Icarus?")
    assert result["answer"] == "Icarus tem parâmetros orbitais no registro NASA/JPL."
    assert captured["timeout"] == 12
    prompt = captured["body"]["messages"][1]["content"]
    policy = captured["body"]["messages"][0]["content"]
    assert "resposta_base" in prompt
    assert "1566 Icarus (1949 MA)" in prompt
    assert '"full_name": "1566 Icarus (1949 MA)"' in prompt
    assert '"diameter"' in prompt
    assert "perguntas_leigas_prioritarias" in prompt
    assert "conhecimento astronômico geral confiável" in policy + prompt
    assert "Nunca invente nem altere campos" in prompt
    assert captured["body"]["options"]["temperature"] == 0.1
    assert captured["body"]["options"]["num_ctx"] >= 8192


def test_two_turn_history_rewrites_reference_and_reaches_ollama(monkeypatch):
    assistant = service()
    searched = []
    captured = {}
    original_search = assistant._knowledge_search

    def tracking_search(text, limit=4):
        searched.append(text)
        return original_search(text, limit)

    monkeypatch.setattr(assistant, "_knowledge_search", tracking_search)
    monkeypatch.setattr(assistant, "_rewrite_query", lambda message, history: "Quais são os dados de 1566 Icarus?")
    monkeypatch.setattr(
        assistant,
        "_ollama",
        lambda message, context, history=None: captured.update(message=message, history=history, context=context) or "A massa do Sol é aproximadamente 1,989 × 10^30 kg.",
    )
    history = [
        {"role": "user", "content": "Qual é o diâmetro de Icarus?"},
        {"role": "assistant", "content": "Icarus é um asteroide catalogado pela NASA/JPL."},
    ]

    result = assistant.chat("Quais são os dados dele?", "two-turn", history)

    assert any("icarus" in query.casefold() for query in searched)
    assert captured["history"] == history
    assert captured["message"] == "Quais são os dados dele?"
    assert "massa do Sol" in result["answer"]


def test_ranking_and_out_of_scope_questions_do_not_call_ollama(monkeypatch):
    calls = []
    monkeypatch.setattr("backend.assistant_service.urllib.request.urlopen", lambda *args, **kwargs: calls.append(args))
    assistant = service(OLLAMA_MODEL="llama3.2")
    assert assistant.chat("Quais são os asteroides mais perigosos?")["intent"] == "risk_ranking"
    assert assistant.chat("Quem ganhou o campeonato?")["intent"] == "out_of_scope"
    assert calls == []


def test_health_is_cached_sanitized_and_never_probes_ollama(monkeypatch):
    calls = []

    def forbidden_probe(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("public health must not probe Ollama")

    monkeypatch.setattr("backend.assistant_service.urllib.request.urlopen", forbidden_probe)
    assistant = service(
        OLLAMA_MODEL="private-model-name",
        OLLAMA_BASE_URL="http://user:secret@internal.example:11434",
    )
    health = assistant.health()
    assert health == {
        "status": "fallback",
        "ollama_configured": True,
        "ollama_reachable": None,
        "model_available": None,
        "database_ready": True,
    }
    health["database_ready"] = False
    assert assistant.health()["database_ready"] is True
    assert calls == []
    serialized = json.dumps(assistant.health())
    assert "private-model-name" not in serialized
    assert "internal.example" not in serialized
    assert "secret" not in serialized
    assert "database_records" not in assistant.health()


def test_snapshot_fallback_still_supports_scene_if_database_is_absent(tmp_path):
    shutil.copytree(ROOT / "data" / "snapshot", tmp_path / "data" / "snapshot")
    shutil.copytree(ROOT / "data" / "assistant", tmp_path / "data" / "assistant", ignore=shutil.ignore_patterns("*.sqlite3"))
    assistant = AssistantService(root=tmp_path)
    assert assistant.db_ready is False
    assert len(assistant.objects) == 32
    assert assistant.chat("Mostre 20001566")["intent"] == "object_lookup"


def test_flask_http_routes_expose_database_health_and_project_answers():
    app = create_app({"TESTING": True, "RATE_LIMIT_REQUESTS": 100, "OLLAMA_MODEL": ""})
    client = app.test_client()
    health = client.get("/api/assistant/health").get_json()
    assert health["database_ready"] is True
    assert "database_records" not in health
    assert "model" not in health
    assert "base_url" not in health

    sun = client.post("/api/assistant/chat", json={"message": "O que é o Sol?"})
    assert sun.status_code == 200
    assert "estrela no centro do Sistema Solar" in sun.get_json()["answer"]

    record = client.post("/api/assistant/chat", json={"message": "Mostre 20001566"})
    assert record.status_code == 200
    assert record.get_json()["cards"][0]["object_id"] == "20001566"


@pytest.mark.parametrize("question", [
    "“Os maiores asteroides” significa os de maior massa?",
    "Os maiores asteroides significa os de maior massa?",
    "quer dizer maiores asteroides em massa?",
])
def test_meaning_question_about_largest_asteroids_is_not_a_ranking(question):
    result = service(OLLAMA_MODEL="").chat(question)
    assert result["intent"] == "term_clarification"
    assert result["cards"] == []
    assert "massa" in result["answer"] and "diâmetro" in result["answer"]


def test_mass_ranking_request_explains_missing_mass_data():
    result = service(OLLAMA_MODEL="").chat("Quais os 5 asteroides com maior massa?")
    assert result["intent"] == "term_clarification"
    assert result["cards"] == []
    assert "não traz" in result["answer"]


def test_plain_largest_asteroids_still_ranks_by_diameter():
    result = service(OLLAMA_MODEL="").chat("Quais são os maiores asteroides?")
    assert result["intent"] == "diameter_ranking"
    assert len(result["cards"]) == 5


def test_missing_numeric_designation_is_reported_not_guessed():
    result = service(OLLAMA_MODEL="").chat("O que consta sobre o asteroide 433?")
    assert result["intent"] == "not_found"
    assert result["cards"] == []
    assert "433" in result["answer"] and "PHA" in result["answer"]


def test_risk_ranking_request_returns_ranked_cards_with_moid_caveat():
    result = service(OLLAMA_MODEL="").chat("Faça um ranking de risco.")
    assert result["intent"] == "risk_ranking"
    assert len(result["cards"]) == 5
    assert "probabilidade de colisão" in result["answer"]
    assert "e-05" not in result["answer"]


def test_bare_h_ranking_and_ordering_without_direction():
    assistant = service(OLLAMA_MODEL="")
    h = assistant.chat("Quais têm o maior H?")
    assert h["intent"] == "field_ranking" and len(h["cards"]) == 5
    assert "Magnitude absoluta H" in h["answer"]
    incl = assistant.chat("Liste 8 objetos por inclinação.")
    assert incl["intent"] == "field_ranking" and len(incl["cards"]) == 8
    assert "ordem crescente" in incl["answer"]


def test_aphelion_ranking_is_computed_from_a_and_e():
    assistant = service(OLLAMA_MODEL="")
    result = assistant.chat("Quais têm maior distância no afélio?")
    assert result["intent"] == "field_ranking" and len(result["cards"]) == 5
    top = max(assistant.objects, key=lambda o: o["orbit"]["a"] * (1 + o["orbit"]["e"]))
    assert str(top["name"]) in result["answer"]
    assert "semieixo maior × (1 + excentricidade)" in result["answer"]


def test_order_by_moid_ascending_and_descending():
    assistant = service(OLLAMA_MODEL="")
    asc = assistant.chat("Ordene por MOID crescente.")
    desc = assistant.chat("Ordene por MOID decrescente.")
    assert asc["intent"] == desc["intent"] == "moid_ranking"
    assert "menores valores de MOID" in asc["answer"]
    assert "maiores valores de MOID" in desc["answer"]
