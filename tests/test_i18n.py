"""The browser's dictionaries: every interface string has a Russian text, and the templates for server messages are sound."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import i18n_keys  # noqa: E402

RU = ROOT / "web" / "src" / "i18n" / "locales" / "ru"
PARAM = re.compile(r"\{(\w+)(?::\w+)?\}")


def _json(name: str) -> dict:
    def no_duplicates(pairs):
        keys = [k for k, _ in pairs]
        assert len(keys) == len(set(keys)), f"duplicate keys in {name}: {sorted({k for k in keys if keys.count(k) > 1})}"
        return dict(pairs)
    return json.loads((RU / name).read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)


def test_every_interface_string_is_translated():
    plain, plural = i18n_keys.used_keys()
    d = _json("ui.json")
    assert sorted(k for k in plain if not isinstance(d.get(k), str)) == []
    assert sorted(k for k in plural if not isinstance(d.get(k), list)) == []


def test_plural_entries_have_the_three_russian_forms():
    for key, value in _json("ui.json").items():
        if isinstance(value, list):
            assert len(value) == 3 and all(value), key
        else:
            assert value.strip(), key


def test_interface_translations_keep_the_parameters():
    for key, value in _json("ui.json").items():
        wanted = set(PARAM.findall(key))
        for text in value if isinstance(value, list) else [value]:
            assert set(PARAM.findall(text)) <= wanted | {"n"}, key
            if not isinstance(value, list):
                assert set(PARAM.findall(text)) == wanted, key


def test_server_templates_only_use_parameters_they_capture():
    for key, value in _json("server.json").items():
        captured = set(PARAM.findall(key))
        used = set(re.findall(r"\{(\w+)\}", value)) | set(re.findall(r"\[(\w+):", value))
        assert used <= captured, (key, used - captured)


def test_news_sentences_of_the_server_have_a_template():
    """Every kind of news the server can compose is matched by a Russian template."""
    from footballuniverse.api import business

    class Names:
        str_cols = {"name": ["Eredivisie"]}

        def row(self, _):
            return 0

    class World:
        tables = {"comps": Names()}

    templates = []
    for key in _json("server.json"):
        if "{" not in key:
            continue
        parts = re.split(r"\{\w+(?::\w+)?\}", key)
        templates.append(re.compile("^" + ".+?".join(re.escape(p) for p in parts) + "$"))
    kinds = ["PlayerTransferred", "ContractRenewed", "PreContractSigned", "FinancialCrisis", "FinancialRecovery", "DebtRestructured",
             "ClubBankrupt", "ClubLiquidated", "SuccessorFounded", "ProfessionalStatusLost", "StaffSacked", "StaffAppointed",
             "StaffResigned", "StaffMoved", "InfrastructureStarted", "InfrastructureCompleted", "OwnerChanged", "PlayerRetired",
             "YouthIntake", "SeasonEnded", "CupWon", "YouthSeasonEnded", "InvestmentStarted", "InvestmentEnded"]
    for kind in kinds:
        sentence = business._sentence(World(), kind, "Jan Jansen", "Ajax", "PSV", 1, 5, "stadium")
        assert any(t.match(sentence) for t in templates), (kind, sentence)
