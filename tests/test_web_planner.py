"""Offline tests: no provider keys, internet, or real conversations required."""
from iachat.web_planner import plan_web_lookup


def user(content):
    return {"role": "user", "content": content}


def assistant(content):
    return {"role": "assistant", "content": content}


def test_current_question_requests_evidence():
    plan = plan_web_lookup("¿Cuándo juega River?")
    assert (plan.action, plan.reason) == ("search", "current_question")
    assert "River" in plan.query


def test_explicit_research_is_not_limited_to_news():
    plan = plan_web_lookup("Buscá documentación de FastAPI")
    assert plan.action == "search"
    assert plan.reason == "explicit_search"


def test_followup_uses_previous_user_question_as_query_context():
    history = [user("¿Cuándo juega River?"), assistant("No tengo datos")]
    plan = plan_web_lookup("¿Y dónde lo pasan?", history)
    assert plan.action == "search"
    assert plan.reason == "contextual_followup"
    assert "River" in plan.query
    assert "dónde lo pasan" in plan.query


def test_two_referential_followups_keep_original_subject():
    history = [
        user("¿Cuándo juega River?"),
        assistant("Respuesta"),
        user("¿Y dónde lo pasan?"),
        assistant("Respuesta"),
    ]
    plan = plan_web_lookup("¿Y el horario?", history)
    assert plan.action == "search"
    assert "River" in plan.query


def test_unrelated_new_topic_does_not_inherit_old_search():
    history = [
        user("¿Cuándo juega River?"),
        assistant("Respuesta"),
        user("¿Cómo cocinar arroz?"),
        assistant("Respuesta"),
    ]
    assert plan_web_lookup("¿Y dónde?", history).action == "answer"


def test_assistant_text_cannot_trigger_user_web_search():
    history = [assistant("Hoy se publica un resultado")]
    assert plan_web_lookup("¿Y dónde?", history).action == "answer"


def test_no_search_for_thanks_or_timeless_questions():
    history = [user("¿Cuándo juega River?")]
    assert plan_web_lookup("Gracias", history).action == "answer"
    assert plan_web_lookup("Explicame qué es una variable", history).action == "answer"


def test_attachment_does_not_trigger_untrusted_web_access():
    plan = plan_web_lookup("Buscá esta información", has_attachments=True)
    assert plan.action == "answer"


def test_query_is_bounded():
    plan = plan_web_lookup("Buscá " + "documentación " * 100)
    assert plan.action == "search"
    assert len(plan.query) <= 300


def test_old_conversation_does_not_trigger_lookup():
    history = [user("¿Cuándo juega River?")] + [
        assistant("Respuesta"), user("Otro tema")
    ] * 6
    assert plan_web_lookup("¿Y dónde?", history).action == "answer"


def test_sports_scores_and_broadcasts_without_today():
    # These were previously answered without even attempting web lookup.
    for question in (
        "¿Cómo salió la F1?",
        "¿Qué canal pasa River - Racing?",
        "¿Quién ganó el Gran Premio?",
        "¿Dónde transmiten el partido?",
        "¿Qué pasó en el GP de Mónaco?",
    ):
        plan = plan_web_lookup(question)
        assert plan.action == "search", question
        assert plan.reason == "current_question", question


def test_sports_heuristic_does_not_browse_unrelated_questions():
    for question in (
        "¿Cómo salió la torta?",
        "¿Qué canal pasa por el barrio?",
        "Explicá las reglas del fútbol",
    ):
        assert plan_web_lookup(question).action == "answer", question


def test_a_question_that_names_an_entity_searches():
    """A name or a case number is a reason to look it up, whatever the topic."""
    for question in (
        "¿Quién preside actualmente el Banco Central?",
        "¿Qué dice la resolución 204/2026 del ministerio?",
    ):
        assert plan_web_lookup(question).action == "search", question


def test_who_questions_search_like_other_fact_questions():
    plan = plan_web_lookup("¿Quién inventó el teléfono?")
    assert (plan.action, plan.reason) == ("search", "local_intent")
    # Social questions are still chat, not a web lookup.
    assert plan_web_lookup("¿Quién sos?").action == "answer"


def test_local_decision_searches_without_any_model_call():
    """The reaction is decided locally: no provider call before the answer."""
    from iachat.web_planner import plan_web_lookup_semantic

    class NoCall:
        def answer(self, messages):
            raise AssertionError("the plan must not call the provider")

    questions = (
        "¿A cuánto está el litro de nafta en YPF?",
        "¿Qué requisitos pide ANSES para tramitar la asignación?",
        "¿Quién preside actualmente el Banco Central?",
        "¿Qué versión de Python recomienda Django para instalarlo?",
        "¿Dónde consigo el repuesto original del Fiat Cronos?",
        "¿Cuáles son los horarios de atención del Registro Civil?",
        "¿Qué dice la resolución 204/2026 del ministerio?",
        "¿Cuándo abren las inscripciones de la universidad?",
    )

    for question in questions:
        plan = plan_web_lookup_semantic(question, (), NoCall())
        assert plan.action == "search", question
        assert plan.query == question, question
        assert plan.reason == "local_intent", question


def test_self_contained_requests_stay_offline():
    from iachat.web_planner import plan_web_lookup_semantic

    class NoCall:
        def answer(self, messages):
            raise AssertionError("the plan must not call the provider")

    for question in (
        "Traducí al italiano: buenos días",
        "Resumí este párrafo: El agua se evapora y forma nubes.",
        "Calculá 23 por 47.",
        "Escribí un mensaje amable para mi vecino.",
        "Explicá cómo funciona la recursión.",
        "Hola, ¿cómo estás?",
    ):
        assert plan_web_lookup_semantic(question, (), NoCall()).action == "answer", question


def test_local_followup_borrows_the_recent_question_and_stays_bounded():
    from iachat.web_planner import plan_web_lookup_semantic

    context = "Últimas novedades " + "de la patente del auto " * 20
    plan = plan_web_lookup_semantic(
        "¿Y dónde se paga?", [user(context), assistant("Respuesta")],
    )
    assert plan.action == "search"
    assert plan.reason == "contextual_followup"
    assert plan.query.startswith("Últimas novedades")
    assert len(plan.query) == 300


def test_a_provider_outage_cannot_change_the_local_decision():
    from iachat.web_planner import plan_web_lookup_semantic

    class Down:
        """A provider that fails: it is never asked, so nothing changes."""

        def answer(self, messages):
            raise RuntimeError("providers_unavailable")

    assert plan_web_lookup_semantic("¿Cuánto cuesta renovar el DNI?", (), Down()).action == "search"
    assert plan_web_lookup_semantic("Buscá información sobre un trámite", (), Down()).action == "search"
    assert plan_web_lookup_semantic("Gracias", (), Down()).action == "answer"


def test_semantic_does_not_send_attachments_to_classifier():
    from iachat.web_planner import plan_web_lookup_semantic

    class NoCall:
        def answer(self, messages):
            raise AssertionError("attachments must not reach classifier")

    assert plan_web_lookup_semantic("Buscá esto", (), NoCall(), has_attachments=True).action == "answer"


def test_informational_requests_without_question_marks():
    from iachat.web_planner import plan_web_lookup_semantic

    for question in (
        "Decime cuánto cuesta la renovación del DNI",
        "Necesito saber los requisitos de ingreso a la universidad",
        "Quiero saber qué exige el decreto 140/2026",
    ):
        plan = plan_web_lookup_semantic(question)
        assert plan.action == "search", question

    # Ordinary chat never searches.
    assert plan_web_lookup_semantic("Hola").action == "answer"


def test_indirect_requests_without_question_marks():
    """Any topic can be recognised by intent, not a sports/domain word list."""
    from iachat.web_planner import plan_web_lookup_semantic

    questions = (
        "Averiguá si el trámite requiere turno",
        "Confirmame qué versión admite esta biblioteca",
        "Revisá cómo se solicita la habilitación comercial",
    )
    for question in questions:
        plan = plan_web_lookup_semantic(question)
        assert plan.action == "search", question
        assert plan.query == question, question


def test_a_translation_asks_nothing_from_the_web():
    from iachat.web_planner import plan_web_lookup_semantic

    plan = plan_web_lookup_semantic("Traducí cómo se dice buen día en italiano")
    assert plan.action == "answer"
    assert plan.reason == "self_contained"


def test_pasted_text_with_current_words_stays_offline():
    """Quoted news/fixtures are user data, not a request for fresh facts."""
    from iachat.web_planner import plan_web_lookup_semantic

    class NeverClassify:
        def answer(self, messages):
            raise AssertionError("self-contained transformations need no model classification")

    for prompt in (
        "Traducí al inglés: ¿Cuándo juega River?",
        "Resumí esta noticia: Hoy anunciaron un cambio de horarios.",
        "Reescribí este mensaje: Últimas noticias, llego tarde.",
        "Corregí el texto: ¿Quién ganó el partido?",
        "Mejorá este párrafo: La cotización de hoy no está confirmada.",
    ):
        plan = plan_web_lookup(prompt)
        assert plan.action == "answer", prompt
        assert plan.reason == "self_contained_text", prompt
        assert plan_web_lookup_semantic(prompt, (), NeverClassify()).action == "answer"

    # A request to retrieve news rather than transform supplied text still searches.
    assert plan_web_lookup("Resumí las últimas noticias del diario").action == "search"


def test_short_entity_clarification_inherits_only_immediate_user_search():
    history = [
        user("¿Cuándo juega River?"),
        assistant("No pude precisar el equipo. ¿A cuál te referís?"),
    ]
    plan = plan_web_lookup("River Plate.", history)
    assert plan.action == "search"
    assert plan.reason == "clarification_followup"
    assert "¿Cuándo juega River?" in plan.query
    assert "River Plate." in plan.query
    assert "No pude precisar" not in plan.query


def test_short_clarification_does_not_turn_any_chat_into_web_search():
    assert plan_web_lookup("River Plate.", [
        user("¿Cuándo juega River?"), assistant("No tengo la respuesta."),
    ]).action == "answer"
    assert plan_web_lookup("River Plate.", [
        user("Explicá la fotosíntesis"), assistant("¿Qué parte?"),
    ]).action == "answer"
    assert plan_web_lookup("Gracias", [
        user("¿Cuándo juega River?"), assistant("¿A cuál te referís?"),
    ]).action == "answer"
    assert plan_web_lookup("River Plate.", [
        user("¿Cuándo juega River?"), assistant("¿A cuál te referís?"),
        user("Otro tema"), assistant("¿Cuál?"),
    ]).action == "answer"


def test_plain_statement_can_need_facts_without_a_question_mark():
    """A statement about something real asks for help as much as a question."""
    from iachat.web_planner import plan_web_lookup_semantic

    plan = plan_web_lookup_semantic("Tengo los auriculares Xiaomi earbuds 6")
    assert plan.action == "search"
    assert plan.query == "Tengo los auriculares Xiaomi earbuds 6"
    assert plan.reason == "local_intent"

    # Chat is not a topic: no search.
    assert plan_web_lookup_semantic("Gracias").action == "answer"


def test_conversational_checks_do_not_spend_classifier_or_search():
    from iachat.web_planner import plan_web_lookup_semantic

    class NoModel:
        def answer(self, messages):
            raise AssertionError("a conversational check must use only the answer model")

    for message in (
        "Probando si anda IAchat con mi cuenta de mail",
        "Estoy probando si me contestás",
        "Testeando si funciona la aplicación",
        "Hola",
        "¿Podés responderme?",
    ):
        assert plan_web_lookup_semantic(message, (), NoModel()).action == "answer", message

    # A genuinely changing fact is still searchable even with test-like phrasing.
    assert plan_web_lookup(
        "Probando si la cotización del dólar cambió hoy"
    ).action == "search"


def test_two_independent_schedule_questions_split_without_duplication():
    from iachat.web_planner import split_independent_search_questions
    assert split_independent_search_questions(
        "¿Cuándo juega River y cuándo corre la Fórmula 1?"
    ) == ["Cuándo juega River?", "cuándo corre la Fórmula 1?"]
    assert split_independent_search_questions(
        "¿Cuándo juegan River y Boca?"
    ) == ["¿Cuándo juegan River y Boca?"]
    assert split_independent_search_questions(
        "Probando si anda IAchat con mi cuenta de mail"
    ) == ["Probando si anda IAchat con mi cuenta de mail"]


def test_writing_request_answers_from_knowledge_without_search():
    plan = plan_web_lookup(
        "Necesito un texto de la historia del rock progresivo, que no tenga menos de 1000 palabras"
    )
    assert (plan.action, plan.reason) == ("answer", "general_content")


def test_writing_request_about_today_still_searches():
    plan = plan_web_lookup("Escribime un texto sobre las noticias de hoy")
    assert plan.action == "search"
