import json
import logging
import sys
from PyQt6.QtWidgets import QFrame, QVBoxLayout, QLabel, QHBoxLayout, QPushButton
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QPoint, QTimer, QRect
from PyQt6.QtGui import QFont, QPalette, QColor
from utils import get_icon

def tr_def(key, english_default, russian_default=None):
    from translations import tr, get_language
    val = tr(key)
    if val != key:
        return val
    if get_language() == "ru" and russian_default is not None:
        return russian_default
    return english_default

class TranslationWorker(QThread):
    finished = pyqtSignal(str, dict)  # (original, translation_details)
    error = pyqtSignal(str)

    def __init__(self, text, target_lang="en", provider="google"):
        super().__init__()
        self.text = text
        self.target_lang = target_lang
        self.provider = provider

    def run(self):
        cleaned = self.text.strip()
        if not cleaned:
            self.finished.emit(self.text, {"translation": ""})
            return

        import ssl
        import urllib.error
        import urllib.parse
        import urllib.request
        context = ssl.create_default_context()

        try:
            if self.provider in ("freedict", "free_dictionary"):
                url = f"https://api.dictionaryapi.dev/api/v2/entries/en/{urllib.parse.quote(cleaned)}"
                req = urllib.request.Request(
                    url,
                    headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
                )
                with urllib.request.urlopen(req, timeout=5, context=context) as response:
                    data = json.loads(response.read().decode('utf-8'))
                    if data and isinstance(data, list) and len(data) > 0:
                        entry = data[0]
                        phonetic = entry.get("phonetic", "")
                        audio_url = ""
                        phonetics = entry.get("phonetics", [])
                        for ph in phonetics:
                            if not phonetic and ph.get("text"):
                                phonetic = ph.get("text")
                            if not audio_url and ph.get("audio"):
                                audio_url = ph.get("audio")

                        parts_of_speech = {}
                        synonyms_dict = {}
                        first_def = ""

                        meanings = entry.get("meanings", [])
                        for meaning in meanings:
                            pos = meaning.get("partOfSpeech", "general")
                            defs = []
                            for d in meaning.get("definitions", []):
                                def_text = d.get("definition", "")
                                if def_text:
                                    if not first_def:
                                        first_def = def_text
                                    example = d.get("example")
                                    if example:
                                        defs.append(f"{def_text} <i>(e.g., \"{example}\")</i>")
                                    else:
                                        defs.append(def_text)
                            if defs:
                                parts_of_speech[pos] = defs

                            syn_list = meaning.get("synonyms", [])
                            if syn_list:
                                synonyms_dict[pos] = syn_list

                        translation_text = first_def if first_def else cleaned
                        result = {
                            "translation": translation_text,
                            "parts_of_speech": parts_of_speech,
                            "synonyms": synonyms_dict,
                            "phonetic": phonetic,
                            "audio_url": audio_url,
                            "provider": "freedict"
                        }
                        self.finished.emit(cleaned, result)
                    else:
                        self.error.emit(tr_def("translator.no_definitions", "No definitions found", "Определения не найдены"))
                return

            # Default to google
            url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl={self.target_lang}&dt=t&dt=bd&dt=ss&q={urllib.parse.quote(cleaned)}"
            req = urllib.request.Request(
                url,
                headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
            )
            with urllib.request.urlopen(req, timeout=5, context=context) as response:
                data = json.loads(response.read().decode('utf-8'))
                if data and data[0]:
                    translated = "".join([part[0] for part in data[0] if part[0]])
                    
                    parts_of_speech = {}
                    if len(data) > 1 and data[1]:
                        for entry in data[1]:
                            if len(entry) >= 2:
                                pos = entry[0]
                                words = entry[1]
                                if pos and words:
                                    parts_of_speech[pos] = words
                                    
                    synonyms = {}
                    if len(data) > 11 and data[11]:
                        for entry in data[11]:
                            if len(entry) >= 2:
                                pos = entry[0]
                                syn_list = []
                                for item in entry[1]:
                                    if item and isinstance(item, list) and len(item) > 0:
                                        syn_list.extend(item[0])
                                if pos and syn_list:
                                    synonyms[pos] = syn_list

                    result = {
                        "translation": translated,
                        "parts_of_speech": parts_of_speech,
                        "synonyms": synonyms,
                        "provider": "google"
                    }
                    self.finished.emit(cleaned, result)
                else:
                    self.error.emit(tr_def("translator.empty_response", "Empty response from translation API", "Пустой ответ от сервиса перевода"))
        except urllib.error.HTTPError as e:
            logging.error(f"HTTPError {e.code} for provider {self.provider}: {e}")
            if e.code == 404:
                msg = tr_def("translator.word_not_found", "Word not found in dictionary", "Слово не найдено в словаре")
            elif e.code == 502:
                msg = tr_def("translator.bad_gateway", "Server unavailable (502 Bad Gateway)", "Сервер недоступен (502 Bad Gateway)")
            elif e.code in (500, 503, 504):
                msg = tr_def("translator.server_error", f"Server error ({e.code})", f"Ошибка сервера ({e.code})")
            elif e.code == 429:
                msg = tr_def("translator.too_many_requests", "Too many requests (429)", "Слишком много запросов (429)")
            else:
                msg = tr_def("translator.http_error", f"HTTP Error {e.code}", f"Ошибка HTTP {e.code}")
            self.error.emit(msg)
        except urllib.error.URLError as e:
            logging.error(f"URLError for provider {self.provider}: {e}")
            msg = tr_def("translator.network_error", "Network connection error", "Ошибка сетевого соединения")
            self.error.emit(msg)
        except Exception as e:
            logging.error(f"Translation error: {e}")
            self.error.emit(str(e))


class TranslationPopup(QFrame):
    mouseLeft = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        # Main Layout
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(12, 10, 12, 10)
        self.layout.setSpacing(6)

        self.setObjectName("TranslationPopup")

        self.current_original = None
        self.current_translation = None

        # Top row layout for original text and dictionary button
        self.top_layout = QHBoxLayout()
        self.top_layout.setContentsMargins(0, 0, 0, 0)
        self.top_layout.setSpacing(6)
        self.layout.addLayout(self.top_layout)

        # Original Text Label
        self.original_label = QLabel(self)
        self.original_label.setObjectName("translationPopupOriginalLabel")
        self.original_label.setWordWrap(True)
        # Apply premium styling
        self.original_label.setStyleSheet("color: #ffffff; font-size: 11pt; font-weight: bold;")
        self.top_layout.addWidget(self.original_label, 1)

        # Listen pronunciation button
        self.pronounce_btn = QPushButton(self)
        self.pronounce_btn.setObjectName("pronounceBtn")
        self.pronounce_btn.setFixedSize(30, 30)
        self.pronounce_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.pronounce_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pronounce_btn.setIcon(get_icon("volume_medium"))
        self.top_layout.addWidget(self.pronounce_btn, 0, Qt.AlignmentFlag.AlignTop)
        self.pronounce_btn.clicked.connect(self._on_pronounce_btn_clicked)
        self.pronounce_btn.hide()

        # Add to dictionary button
        self.dict_btn = QPushButton(self)
        self.dict_btn.setObjectName("dictBtn")
        self.dict_btn.setFixedSize(30, 30)
        self.dict_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.dict_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.top_layout.addWidget(self.dict_btn, 0, Qt.AlignmentFlag.AlignTop)
        self.dict_btn.clicked.connect(self._on_dict_btn_clicked)
        self.dict_btn.hide()

        # Translation Text Label
        self.translation_label = QLabel(self)
        self.translation_label.setObjectName("translationPopupTranslationLabel")
        self.translation_label.setWordWrap(True)
        self.translation_label.setTextFormat(Qt.TextFormat.RichText)
        self.translation_label.setStyleSheet("font-size: 10.5pt;")
        self.layout.addWidget(self.translation_label)

        self.active_workers = []
        self._memory_cache = {}
        self.last_anchor_pos = QPoint()
        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(self.hide)

    def paintEvent(self, event):
        from PyQt6.QtGui import QPainter, QPen
        from styles import StyleManager
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        # Try to get background and border color dynamically from StyleManager
        try:
            _, bg_color = StyleManager.get_theme_property("popup_background")
            _, border_color = StyleManager.get_theme_property("popup_border")
        except Exception:
            bg_color = QColor(55, 55, 55) # Fallback to a solid dark gray
            border_color = QColor(128, 128, 128)
            
        # Ensure they are opaque
        bg_color = QColor(bg_color.red(), bg_color.green(), bg_color.blue(), 255)
        border_color = QColor(border_color.red(), border_color.green(), border_color.blue(), 255)
        
        painter.setBrush(bg_color)
        painter.setPen(QPen(border_color, 1))
        
        rect = self.rect()
        adjusted_rect = QRect(rect.x(), rect.y(), rect.width() - 1, rect.height() - 1)
        painter.drawRoundedRect(adjusted_rect, 3.0, 3.0)


    def _get_db(self):
        """Retrieve the database manager from parent elements."""
        p = self.parent()
        while p:
            if hasattr(p, "db_manager") and p.db_manager:
                return p.db_manager
            if hasattr(p, "db") and p.db:
                return p.db
            if hasattr(p, "player_window") and p.player_window:
                player = p.player_window
                if player and hasattr(player, "db_manager") and player.db_manager:
                    return player.db_manager
                if player and hasattr(player, "db") and player.db:
                    return player.db
            p = p.parent()
        return None

    def show_translation(self, text, target_lang="en", provider="google", anchor_pos=QPoint()):
        """Starts asynchronous translation and positions the popup above anchor_pos."""
        logging.debug(f"show_translation called with text='{text}', target_lang='{target_lang}', provider='{provider}'")
        
        # Clean up old running workers by disconnecting signals to avoid updates
        for worker in list(self.active_workers):
            if worker.isRunning():
                try:
                    worker.finished.disconnect()
                    worker.error.disconnect()
                except TypeError:
                    pass
            else:
                try:
                    self.active_workers.remove(worker)
                except ValueError:
                    pass

        self.last_anchor_pos = anchor_pos
        cleaned = text.strip()
        if not cleaned:
            self.original_label.setText(text)
            self.translation_label.setText("")
            self.dict_btn.hide()
            self.pronounce_btn.hide()
            self.adjustSize()
            self.position_popup(anchor_pos)
            self.show()
            self.raise_()
            return

        cache_key = (cleaned, target_lang, provider)

        # 1. Check L1 Memory Cache
        if cache_key in self._memory_cache:
            logging.info(f"Translation cache hit (L1 memory) for: '{cleaned}' -> '{target_lang}' ({provider})")
            self.original_label.setText(text)
            self.show()
            self.raise_()
            self._on_translation_success(text, self._memory_cache[cache_key])
            return

        # 2. Check L2 Database Cache
        db = self._get_db()
        if db:
            cached_result = db.get_cached_translation(cleaned, target_lang, provider)
            if cached_result:
                logging.info(f"Translation cache hit (L2 database) for: '{cleaned}' -> '{target_lang}' ({provider})")
                self._memory_cache[cache_key] = cached_result
                self.original_label.setText(text)
                self.show()
                self.raise_()
                self._on_translation_success(text, cached_result)
                return

        # Cache miss - proceed to async translation
        self.original_label.setText(text)
        self.translation_label.setText("...")
        self.dict_btn.hide()
        self.pronounce_btn.hide()
        self.adjustSize()
        self.position_popup(anchor_pos)
        self.show()
        self.raise_()

        worker = TranslationWorker(text, target_lang, provider)
        
        # Create safe wrappers for connection
        def on_success(orig, trans, w=worker):
            try:
                if w in self.active_workers:
                    self.active_workers.remove(w)
            except ValueError:
                pass
            
            # Save to L1 and L2 caches
            self._memory_cache[cache_key] = trans
            db_inst = self._get_db()
            if db_inst:
                db_inst.save_cached_translation(cleaned, target_lang, trans, provider=provider)

            self._on_translation_success(orig, trans)
            
        def on_error(err, w=worker):
            try:
                if w in self.active_workers:
                    self.active_workers.remove(w)
            except ValueError:
                pass
            self._on_translation_error(err)

        worker.finished.connect(on_success)
        worker.error.connect(on_error)
        self.active_workers.append(worker)
        worker.start()

    def _on_translation_success(self, original, result_dict):
        translation = result_dict.get("translation", "")
        parts_of_speech = result_dict.get("parts_of_speech", {})
        synonyms = result_dict.get("synonyms", {})
        phonetic = result_dict.get("phonetic", "")
        self.current_audio_url = result_dict.get("audio_url", "")
        
        # Build HTML content
        html = ""
        if phonetic:
            html += f"<div style='color: #a0a0a0; font-size: 9pt; font-style: italic; margin-bottom: 2px;'>[{phonetic.strip('[]/')}]</div>"
        html += f"<div style='color: #FFD700; font-weight: bold;'>{translation}</div>"
        
        # 1. Parts of Speech translations / definitions
        pos_lines = []
        for pos_name, words in parts_of_speech.items():
            translated_pos = tr_def(f"translator.{pos_name}", pos_name.capitalize(), pos_name.capitalize())
            if isinstance(words, list):
                word_list_str = "<br/>".join(words[:4])
            else:
                word_list_str = str(words)
            pos_lines.append(
                f"<tr>"
                f"<td style='color: #888888; font-weight: bold; padding-right: 8px; vertical-align: top; font-size: 9.5pt;'>{translated_pos}:</td>"
                f"<td style='color: #eaeaea; font-size: 9.5pt;'>{word_list_str}</td>"
                f"</tr>"
            )
            
        if pos_lines:
            html += f"<table style='margin-top: 6px; margin-bottom: 6px; font-size: 9.5pt; width: 100%;'>"
            html += "".join(pos_lines)
            html += "</table>"
            
        # 2. Synonyms
        all_synonyms = []
        for pos_name, syn_list in synonyms.items():
            if isinstance(syn_list, list):
                all_synonyms.extend(syn_list)
            
        # Remove duplicates while maintaining order
        seen = set()
        unique_synonyms = [x for x in all_synonyms if not (x in seen or seen.add(x))]
        
        if unique_synonyms:
            label_synonyms = tr_def("translator.synonyms", "Synonyms", "Синонимы")
            syn_str = ", ".join(unique_synonyms[:8])
            
            if pos_lines:
                html += f"<hr style='border: 0; border-top: 1px solid #555555; margin: 4px 0;'/>"
            html += f"<div style='font-size: 9pt; color: #a0a0a0; margin-top: 4px;'>"
            html += f"<b style='color: #888888;'>{label_synonyms}:</b> {syn_str}"
            html += f"</div>"

        self.translation_label.setText(html)
        
        # Dictionary button configuration
        self.current_original = original.strip()
        self.current_translation = translation.strip()
        
        db = self._get_db()
        is_added = False
        if db and self.current_original:
            is_added = db.is_in_dictionary(self.current_original)
            
        if is_added:
            self.dict_btn.setIcon(get_icon("check"))
            self.dict_btn.setToolTip(tr_def("translator.already_in_dictionary", "Already in dictionary", "Уже в словаре"))
            self.dict_btn.setProperty("added", "true")
        else:
            self.dict_btn.setIcon(get_icon("add"))
            self.dict_btn.setToolTip(tr_def("translator.add_to_dictionary", "Add to dictionary", "Добавить в словарь"))
            self.dict_btn.setProperty("added", "false")
            
        self.dict_btn.style().unpolish(self.dict_btn)
        self.dict_btn.style().polish(self.dict_btn)
        self.dict_btn.show()

        tooltip_pronounce = tr_def("translator.listen_pronunciation", "Listen pronunciation", "Прослушать произношение")
        self.pronounce_btn.setToolTip(tooltip_pronounce)
        self.pronounce_btn.show()

        self.adjustSize()
        if hasattr(self, "last_anchor_pos") and self.last_anchor_pos:
            self.position_popup(self.last_anchor_pos)
        self.raise_()

    def _on_translation_error(self, err_msg):
        self.translation_label.setText(f"<div style='color: #ff6b6b;'>{err_msg if err_msg else 'Translation failed'}</div>")
        self.current_original = None
        self.current_translation = None
        self.dict_btn.hide()
        self.pronounce_btn.hide()
        self.adjustSize()
        if hasattr(self, "last_anchor_pos") and self.last_anchor_pos:
            self.position_popup(self.last_anchor_pos)
        self.raise_()

    def _on_dict_btn_clicked(self):
        db = self._get_db()
        if not db or not self.current_original:
            return
        
        is_added = db.is_in_dictionary(self.current_original)
        if is_added:
            db.remove_from_dictionary(self.current_original)
            self.dict_btn.setIcon(get_icon("add"))
            self.dict_btn.setToolTip(tr_def("translator.add_to_dictionary", "Add to dictionary", "Добавить в словарь"))
            self.dict_btn.setProperty("added", "false")
        else:
            db.add_to_dictionary(self.current_original, self.current_translation)
            self.dict_btn.setIcon(get_icon("check"))
            self.dict_btn.setToolTip(tr_def("translator.already_in_dictionary", "Already in dictionary", "Уже в словаре"))
            self.dict_btn.setProperty("added", "true")
            
        self.dict_btn.style().unpolish(self.dict_btn)
        self.dict_btn.style().polish(self.dict_btn)
        self.dict_btn.update()
        
        self.adjustSize()
        if hasattr(self, "last_anchor_pos") and self.last_anchor_pos:
            self.position_popup(self.last_anchor_pos)

    def _on_pronounce_btn_clicked(self):
        if not self.current_original:
            return

        if sys.platform != "win32":
            self._pronounce_unix(self.current_original)
            return

        if not hasattr(self, "tts"):
            try:
                import comtypes.client
                self.tts = comtypes.client.CreateObject("SAPI.SpVoice")
            except Exception as e:
                logging.error(f"Failed to initialize SAPI.SpVoice: {e}")
                self.tts = None

        if self.tts:
            try:
                import re
                is_cyrillic = bool(re.search(r'[\u0400-\u04FF]', self.current_original))
                target_lang = "419" if is_cyrillic else "409"
                try:
                    voices = self.tts.GetVoices()
                    for i in range(voices.Count):
                        voice = voices.Item(i)
                        if target_lang in voice.GetAttribute("Language"):
                            self.tts.Voice = voice
                            break
                except Exception:
                    pass

                # SVSFlagsAsync (1) | SVSFPurgeBeforeSpeak (2)
                self.tts.Speak(self.current_original, 3)
            except Exception as e:
                logging.error(f"Error during speech synthesis: {e}")

    def _pronounce_unix(self, text: str):
        """Pronounce text on Linux/Unix using espeak-ng, espeak, or spd-say."""
        import re
        import shutil
        import subprocess

        lang = "ru" if re.search(r'[\u0400-\u04FF]', text) else "en"
        try:
            for binary in ("espeak-ng", "espeak"):
                exe = shutil.which(binary)
                if exe:
                    subprocess.Popen(
                        [exe, "-v", lang, "--", text],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    return
            spd_say = shutil.which("spd-say")
            if spd_say:
                subprocess.Popen(
                    [spd_say, "-l", lang, "--", text],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
        except Exception as e:
            logging.error(f"Error during Unix speech synthesis: {e}")

    def position_popup(self, anchor_pos):
        """Move the popup to be centered horizontally above the anchor point."""
        self.adjustSize()
        w = self.width()
        h = self.height()
        
        # Determine current screen based on anchor point
        from PyQt6.QtWidgets import QApplication
        screen = QApplication.screenAt(anchor_pos)
        if not screen:
            screen = QApplication.primaryScreen()
            
        screen_geo = screen.availableGeometry()

        target_x = anchor_pos.x() - w // 2
        # Align bottom of popup near the top of the word/phrase (with a tiny 4px safety gap)
        target_y = anchor_pos.y() - h - 4

        # Clamp inside screen boundary
        margin = 15
        target_x = max(screen_geo.left() + margin, min(target_x, screen_geo.right() - w - margin))
        target_y = max(screen_geo.top() + margin, min(target_y, screen_geo.bottom() - h - margin))

        self.move(target_x, target_y)

    def leaveEvent(self, event):
        from PyQt6.QtGui import QCursor
        # Only handle leave event if mouse is actually outside the popup geometry
        if not self.rect().contains(self.mapFromGlobal(QCursor.pos())):
            self.hide()
            self.mouseLeft.emit()
        super().leaveEvent(event)

    def enterEvent(self, event):
        self.hide_timer.stop()
        super().enterEvent(event)

    def hideEvent(self, event):
        super().hideEvent(event)
        parent = self.parent()
        if parent and hasattr(parent, "_apply_secondary_visibility"):
            parent._apply_secondary_visibility()

    def _cleanup_workers(self):
        """Disconnect and safely clean up active translation worker threads."""
        for worker in list(self.active_workers):
            try:
                worker.finished.disconnect()
            except TypeError:
                pass
            try:
                worker.error.disconnect()
            except TypeError:
                pass
            if worker.isRunning():
                worker.requestInterruption()
                worker.quit()
                if not worker.wait(500):
                    orphan_list = getattr(self, "_orphan_workers", None)
                    if orphan_list is None:
                        self._orphan_workers = []
                        orphan_list = self._orphan_workers
                    orphan_list.append(worker)
                    super(TranslationWorker, worker).finished.connect(
                        lambda w=worker: orphan_list.remove(w) if w in orphan_list else None
                    )
            try:
                self.active_workers.remove(worker)
            except ValueError:
                pass

    def closeEvent(self, event):
        self._cleanup_workers()
        super().closeEvent(event)
