"""Which model a phase worker runs on, from the settings and the phase's own `## Model`."""


def default_model(settings):
    """The model a phase runs on when its heading names none: the first worker model, else the
    first orchestrator model, else the first implementation model."""
    for key in ("workerModels", "orchestratorModels", "implModels"):
        models = settings.get(key) or []
        if models:
            return models[0]
    return None


def allowed_models(settings):
    """The models a phase heading or an override may name: workerModels, else implModels."""
    return list(settings.get("workerModels") or settings.get("implModels") or [])


def resolve_model(phase_model, settings, failed_attempt_found):
    """(model, source) the worker is spawned on. A phase heading wins only when that model is an
    allowed worker model and the phase has no recorded failed attempt."""
    default = default_model(settings)
    if not phase_model:
        return default, "default"
    if failed_attempt_found:
        return default, "default-after-failure"
    if phase_model not in allowed_models(settings):
        return default, "default-not-allowed"
    return phase_model, "phase"
