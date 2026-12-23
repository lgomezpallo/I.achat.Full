from iachat.web import HTML


def test_user_bubble_is_rendered_before_the_chat_request():
    bubble = HTML.index("var sent=add('user',text)")
    request = HTML.index("fetch('/api/chat',{method:'POST'")
    assert bubble < request


def test_send_can_be_aborted_and_offers_a_stop_control():
    assert "activeController=new AbortController()" in HTML
    assert "signal:activeController.signal" in HTML
    assert 'id="stopSend"' in HTML
    assert "err.name==='AbortError'" in HTML


def test_waiting_state_shows_elapsed_seconds_without_spamming_screen_readers():
    assert "function startWaiting(" in HTML
    assert "function stopWaiting(" in HTML
    assert "timer.setAttribute('aria-hidden','true')" in HTML


def test_alerts_are_replaced_by_non_blocking_toasts():
    assert "function notify(" in HTML
    assert 'id="toasts"' in HTML
    assert HTML.count("alert(") == 1  # only the window.alert fallback


def test_draft_is_kept_per_conversation():
    assert "function draftKey(){return 'iachat.draft.'" in HTML
    assert "'iachat.draft.'+(activeUser||'admin')+'.'+(conversationId||'new')" in HTML
    assert "function clearDraft(" in HTML


def test_unfinished_answer_offers_a_continue_action():
    assert "function looksUnfinished(" in HTML
    assert "addAction(last,'Continuar',continueAnswer)" in HTML
    assert "Continuá tu respuesta anterior exactamente donde quedó" in HTML


def test_voice_mode_loops_listen_answer_and_speak():
    assert 'id="voiceMode"' in HTML
    assert "function startListening()" in HTML
    assert "function voiceSpeak(" in HTML
    assert "window.stopVoiceMode=function()" in HTML
    assert "if(window.stopVoiceMode)window.stopVoiceMode();" in HTML


def test_conversations_can_be_selected_and_bulk_deleted():
    assert 'id="selectConversations"' in HTML
    assert 'id="bulkDelete"' in HTML
    assert "function deleteSelectedConversations(" in HTML
    assert "function setSelecting(" in HTML
    assert "selectedIds" in HTML
    assert "/api/conversations/" in HTML


def test_clicking_outside_closes_drawers():
    assert "document.addEventListener('pointerdown'" in HTML
    assert "!drawer.contains(e.target)" in HTML
    assert "!settingsDrawer.contains(e.target)" in HTML
    assert "function closeHistoryDrawer(" in HTML


def test_find_bar_and_theme_toggle_are_wired():
    for element in ('find', 'findBar', 'findInput', 'findStatus', 'findPrev', 'findNext', 'findClose'):
        assert f'id="{element}"' in HTML
    assert "function jumpToFind(" in HTML
    assert 'id="themeToggle"' in HTML
    assert "html[data-theme=light]" in HTML
