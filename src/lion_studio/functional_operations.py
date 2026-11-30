"""Shared HTTP and broker descriptions for artifact analysis and change tasks.

The registry remains the data owner. These declarations describe routing only;
they neither authorize an execution nor run compatibility commands.
"""


def _spec(description, required=(), defaults=None, effect="NONE", get=True):
    return {"description": description, "required": list(required),
            "defaults": defaults or {}, "effect": effect, "get": get}


R15_OPERATIONS = {
    "catalog.list": _spec("Baza opisanych artefaktów: wyszukiwanie i filtrowanie"),
    "catalog.detail": _spec("Opis, źródła i relacje wybranego artefaktu", ("artifact_id",)),
    "catalog.analyze": _spec("Analiza funkcjonalności wskazanego artefaktu", ("artifact_id",)),
    "catalog.describe": _spec("Zapisz opis stanu, celu i generacji artefaktu",
                              ("artifact_id", "description"), {"expected_revision": 0}, "DATABASE_CHANGE", False),
    "catalog.resolve": _spec("Rozwiąż tożsamość artefaktu ze sceny lub pliku",
                             effect="DATABASE_CHANGE", get=False),
    "compatibility.rules": _spec("Reguły zgodności po zmianie artefaktu"),
    "compatibility.save-rule": _spec("Zapisz regułę i wymagane zadania zgodności", ("rule",),
                                     {"expected_revision": 0}, "DATABASE_CHANGE", False),
    "compatibility.evaluate": _spec("Porównaj aktualny lub planowany stan i utwórz zadania zgodności",
                                    ("snapshot_id",), effect="DATABASE_CHANGE", get=False),
    "compatibility.observe": _spec("Wykryj zmienione pliki względem baz i uaktualnij zadania",
                                   effect="DATABASE_CHANGE", get=False),
    "compatibility.tasks": _spec("Zadania zgodności i podstawa ich utworzenia"),
    "compatibility.update-task": _spec("Zaktualizuj stan zadania z jawnym dowodem",
                                       ("id", "expected_revision", "status"), effect="DATABASE_CHANGE", get=False),
}


def observe_source_change(workspace, source_root, receipt):
    """An advisory after a committed source effect can never hide its receipt.

    Failed observation is returned explicitly and can be retried from the UI.
    The source owner still owns its effect, journal and reconciliation.
    """
    from .compatibility_tasks import CompatibilityTasks
    try:
        paths = [receipt["path"]] if receipt.get("path") else receipt.get("paths")
        result = CompatibilityTasks(workspace, source_root).observe(paths=paths, receipt=receipt)
        summary = result.get("summary", {})
        status = ("NEEDS_RETRY" if summary.get("failed_scopes") else "PARTIAL"
                  if summary.get("omitted_scopes") or summary.get("complete_within_baselines") is False
                  else "RECORDED")
        return {"status": status, **result}
    except Exception as error:
        return {"status": "NEEDS_RETRY", "error": str(error),
                "retry_operation": "compatibility.observe", "runtime_effect": "NONE"}
