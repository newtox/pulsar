from pulsar import config
from pulsar.languages import LANGUAGES, language_names, same_language, search


def test_config_survives_a_restart(cfg):
    cfg["target"] = "ja"
    config.save_config(cfg)
    assert config.load_config() == cfg
    assert config.CONFIG_FILE.stat().st_mode & 0o777 == 0o600


def test_broken_values_are_replaced(cfg):
    fixed = config.normalize({"theme": "neon", "target": "la", "seconds": 5, "output": 3, "evil": 1})
    assert (fixed["theme"], fixed["target"], fixed["seconds"], fixed["output"]) == ("dark", "en", 60, "")
    assert "evil" not in fixed


def test_a_broken_file_is_kept(cfg):
    config.save_config(cfg)
    config.CONFIG_FILE.write_text("{")
    assert config.load_config()["target"] == "en"
    assert config.CONFIG_FILE.with_suffix(".json.broken").exists()


def test_search():
    names = LANGUAGES
    assert search(names, "ja")[:2] == ["ja", "jv"]
    assert search(names, "TURK")[0] == "tr" and search(names, "xyz") == []
    assert set(search(names, "")) == set(names)
    assert same_language("pt-BR", "pt-PT") and not same_language("de", "en")


def test_names_are_translated():
    from pulsar import i18n
    assert set(i18n.load_catalog("de")["_languages"]) == set(LANGUAGES)
    try:
        i18n.set_language("de")
        assert language_names()["tr"] == "Türkisch"
        assert search(language_names(), "turk") == ["tr"]
    finally:
        i18n.set_language("en")
