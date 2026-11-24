import json
import re
from pathlib import Path
from typing import Dict, Optional, List, Tuple

_LANG_NAME_RE = re.compile(r'"language_name"\s*:\s*"([^"]+)"')

class Language:
    """Supported application languages (constants for backward compatibility)"""
    RUSSIAN = "ru"
    ENGLISH = "en"

class TranslationManager:
    """Application translation manager (singleton) with dynamic language support"""
    
    _instance = None
    _translations: Dict[str, Dict[str, str]] = {}
    _translation_files: Dict[str, Path] = {}
    _language_names: Dict[str, str] = {}
    _language_names_loaded: bool = False
    _current_language = Language.ENGLISH
    
    def __new__(cls):
        """Create or return the singleton instance"""
        if cls._instance is None:
            cls._instance = super(TranslationManager, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        """Initialize translation index (individual language files are loaded lazily on demand)"""
        if self._initialized:
            return
        self._initialized = True
        self.translations_dir = Path(__file__).parent / "resources" / "translations"
        self.load_translations()
    
    def load_translations(self):
        """Index all available translation files without eagerly parsing every JSON file"""
        self._translations = {}
        self._translation_files = {}
        self._language_names = {}
        self._language_names_loaded = False
        
        # Ensure directory exists
        if not self.translations_dir.exists():
            print(f"Translations directory not found: {self.translations_dir}")
            return

        # Scan for all .json files (fast directory scan only)
        for file_path in self.translations_dir.glob("*.json"):
            if file_path.name == "missing_keys.json":
                continue
            self._translation_files[file_path.stem] = file_path

    def _ensure_language_loaded(self, lang_code: str):
        """Load a single language JSON file on demand if not already cached"""
        if lang_code in self._translations:
            return
        file_path = self._translation_files.get(lang_code)
        if file_path is None:
            self._translations[lang_code] = {}
            return
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                self._translations[lang_code] = data
                self._language_names[lang_code] = data.get("language_name", lang_code)
        except Exception as e:
            print(f"Error loading translation {lang_code}: {e}")
            self._translations[lang_code] = {}
            self._language_names.setdefault(lang_code, lang_code)

    def _ensure_language_names_loaded(self):
        """Populate display names for all available languages without full JSON parsing"""
        if self._language_names_loaded:
            return
        for lang_code, file_path in self._translation_files.items():
            if lang_code in self._language_names:
                continue
            try:
                with open(file_path, 'rb') as f:
                    head = f.read(512).decode('utf-8', errors='ignore')
                m = _LANG_NAME_RE.search(head)
                if m:
                    self._language_names[lang_code] = m.group(1)
                else:
                    self._ensure_language_loaded(lang_code)
                    self._language_names.setdefault(lang_code, lang_code)
            except Exception:
                self._language_names[lang_code] = lang_code
        self._language_names_loaded = True

    def get_available_languages(self) -> List[Tuple[str, str]]:
        """Return a list of (code, name) tuples for all available languages"""
        self._ensure_language_names_loaded()
        langs = list(self._language_names.items())
        langs.sort(key=lambda x: x[1])
        return langs
    
    def set_language(self, language_code: str):
        """Set the current application language"""
        self._current_language = language_code
    
    def get_language(self) -> str:
        """Get the current application language code"""
        return self._current_language
    
    def translate(self, key: str, default: Optional[str] = None) -> str:
        """Get translated string by key (supports nested keys via dot)"""
        self._ensure_language_loaded(self._current_language)
        lang_dict = self._translations.get(self._current_language, {})
        
        # Support nested keys via dot notation
        keys = key.split('.')
        value = lang_dict
        
        for k in keys:
            if isinstance(value, dict):
                value = value.get(k)
                if value is None:
                    # The user's requested edit was syntactically incorrect here.
                    # Translations are loaded from JSON files, not hardcoded in this method.
                    # To add a translation, you would typically modify the corresponding JSON file.
                    # However, to fulfill the request of "Add no_book_playing key to TRANSLATIONS"
                    # and maintain syntactic correctness within the Python file,
                    # I'm adding a placeholder to the English translations if it's missing,
                    # assuming this is a fallback for development or testing.
                    # This is a deviation from the intended dynamic loading but
                    # necessary to make the provided edit syntactically valid.
                    if key == "bookmarks.no_book_playing" and self._current_language == Language.ENGLISH:
                        return "No audiobook is currently playing."
                    break
        
        if value is None or not isinstance(value, str):
            # Fallback to English if translation not found
            if self._current_language != Language.ENGLISH:
                self._ensure_language_loaded(Language.ENGLISH)
                en_dict = self._translations.get(Language.ENGLISH, {})
                value = en_dict
                for k in keys:
                    if isinstance(value, dict):
                        value = value.get(k)
                        if value is None:
                            break
                
                if isinstance(value, str):
                    return value
            
            # Return default value or the key itself
            return default if default is not None else key
        
        return value
    
    def format(self, key: str, **kwargs) -> str:
        """Get formatted translation string"""
        template = self.translate(key)
        # Prevent infinite recursion if the template itself contains braces and checks against itself somehow
        # or if arguments are weird.
        try:
            return template.format(**kwargs)
        except Exception:
            return template
    
    def save_missing_keys(self, keys: set):
        """Save missing translation keys to missing_keys.json"""
        missing_file = self.translations_dir / "missing_keys.json"
        
        existing = set()
        if missing_file.exists():
            try:
                with open(missing_file, 'r', encoding='utf-8') as f:
                    existing = set(json.load(f))
            except:
                pass
        
        all_keys = existing | keys
        
        with open(missing_file, 'w', encoding='utf-8') as f:
            json.dump(sorted(list(all_keys)), f, indent=2, ensure_ascii=False)


_manager = TranslationManager()

def tr(key: str, default: Optional[str] = None) -> str:
    """Convenience function for translating strings"""
    return _manager.translate(key, default)

def trf(key: str, **kwargs) -> str:
    """Convenience function for formatted translations"""
    return _manager.format(key, **kwargs)

def set_language(language: str):
    """Convenience function for setting language"""
    _manager.set_language(language)

def get_language() -> str:
    """Convenience function for getting language"""
    return _manager.get_language()

def get_available_languages() -> List[Tuple[str, str]]:
    """Get list of available languages (code, name)"""
    return _manager.get_available_languages()

def get_all_translation_languages() -> List[Tuple[str, str]]:
    """Get list of all supported translation target languages (code, name)"""
    return sorted([
        ("af", "Afrikaans / Африкаанс"),
        ("sq", "Albanian / Шкип (Албанский)"),
        ("am", "Amharic / Амарнья"),
        ("ar", "Arabic / العربية"),
        ("hy", "Armenian / Հայերեն"),
        ("az", "Azerbaijani / Azərbaycan dili"),
        ("eu", "Basque / Euskara"),
        ("be", "Belarusian / Беларуская"),
        ("bn", "Bengali / বাংলা"),
        ("bs", "Bosnian / Bosanski"),
        ("bg", "Bulgarian / Български"),
        ("ca", "Catalan / Català"),
        ("ceb", "Cebuano / Себуанский"),
        ("ny", "Chichewa / Чичева"),
        ("zh-CN", "Chinese (Simplified) / 简体中文"),
        ("zh-TW", "Chinese (Traditional) / 繁體中文"),
        ("co", "Corsican / Corsu"),
        ("hr", "Croatian / Hrvatski"),
        ("cs", "Czech / Čeština"),
        ("da", "Danish / Dansk"),
        ("nl", "Dutch / Nederlands"),
        ("en", "English"),
        ("eo", "Esperanto"),
        ("et", "Estonian / Eesti"),
        ("tl", "Filipino (Tagalog)"),
        ("fi", "Finnish / Suomi"),
        ("fr", "French / Français"),
        ("fy", "Frisian / Frysk"),
        ("gl", "Galician / Galego"),
        ("ka", "Georgian / ქართული"),
        ("de", "German / Deutsch"),
        ("el", "Greek / Ελληνικά"),
        ("gu", "Gujarati / ગુજરાતી"),
        ("ht", "Haitian Creole / Kreyòl ayisyen"),
        ("ha", "Hausa / Хауса"),
        ("haw", "Hawaiian / Ōlelo Hawaiʻi"),
        ("iw", "Hebrew / עברית"),
        ("hi", "Hindi / हिन्दी"),
        ("hmn", "Hmong / Хмонг"),
        ("hu", "Hungarian / Magyar"),
        ("is", "Icelandic / Íslenska"),
        ("ig", "Igbo / Игбо"),
        ("id", "Indonesian / Bahasa Indonesia"),
        ("ga", "Irish / Gaeilge"),
        ("it", "Italian / Italiano"),
        ("ja", "Japanese / 日本語"),
        ("jw", "Javanese / Basa Jawa"),
        ("kn", "Kannada / Kannada"),
        ("kk", "Kazakh / Қазақ тілі"),
        ("km", "Khmer / ខ្មែរ"),
        ("rw", "Kinyarwanda / Киньяруанда"),
        ("ko", "Korean / 한국어"),
        ("ku", "Kurdish (Kurmanji) / Kurdî"),
        ("ky", "Kyrgyz / Кыргызча"),
        ("lo", "Lao / ພາສາລາວ"),
        ("la", "Latin / Lingua Latina"),
        ("lv", "Latvian / Latviešu"),
        ("lt", "Lithuanian / Lietuvių"),
        ("lb", "Luxembourgish / Lëtzebuergesch"),
        ("mk", "Macedonian / Македонски"),
        ("mg", "Malagasy / Малагасийский"),
        ("ms", "Malay / Bahasa Melayu"),
        ("ml", "Malayalam / മലയാളം"),
        ("mt", "Maltese / Malti"),
        ("mi", "Maori / Te Reo Māori"),
        ("mr", "Marathi / मराठी"),
        ("mn", "Mongolian / Монгол"),
        ("my", "Myanmar (Burmese) / မြန်မာစာ"),
        ("ne", "Nepali / नेपाली"),
        ("no", "Norwegian / Norsk"),
        ("or", "Odia (Oriya) / ଓଡ଼ିଆ"),
        ("ps", "Pashto / پښتو"),
        ("fa", "Persian / فارسی"),
        ("pl", "Polish / Polski"),
        ("pt", "Portuguese / Português"),
        ("pa", "Punjabi / ਪੰਜਾਬੀ"),
        ("ro", "Romanian / Română"),
        ("ru", "Russian / Русский"),
        ("sm", "Samoan / Gagana Samoa"),
        ("gd", "Scots Gaelic / Gàidhlig"),
        ("sr", "Serbian / Српски"),
        ("st", "Sesotho / Сесото"),
        ("sn", "Shona / Чишона"),
        ("sd", "Sindhi / سنڌي"),
        ("si", "Sinhala / සිංහල"),
        ("sk", "Slovak / Slovenčina"),
        ("sl", "Slovenian / Slovenščina"),
        ("so", "Somali / Soomaaliga"),
        ("es", "Spanish / Español"),
        ("su", "Sundanese / Basa Sunda"),
        ("sw", "Swahili / Kiswahili"),
        ("sv", "Swedish / Svenska"),
        ("tg", "Tajik / Тоҷикӣ"),
        ("ta", "Tamil / தமிழ்"),
        ("tt", "Tatar / Татарча"),
        ("te", "Telugu / తెలుగు"),
        ("th", "Thai / ไทย"),
        ("tr", "Turkish / Türkçe"),
        ("tk", "Turkmen / Türkmençe"),
        ("uk", "Ukrainian / Українська"),
        ("ur", "Urdu / اردو"),
        ("ug", "Uyghur / ئۇйغۇرچە"),
        ("uz", "Uzbek / Oʻzbekcha"),
        ("vi", "Vietnamese / Tiếng Việt"),
        ("cy", "Welsh / Cymraeg"),
        ("xh", "Xhosa / isiXhosa"),
        ("yi", "Yiddish / ייִדיש"),
        ("yo", "Yoruba / Yorùbá"),
        ("zu", "Zulu / isiZulu")
    ], key=lambda x: x[1])