"""Idempotent starter assistant profiles for an AERIS workspace."""
from app.chat.profiles import (
    create_profile, list_profiles,
    set_default_profile, update_profile,
)
from app.database import get_setting, set_setting


STARTER_PROFILES = [
    {"name": "Code Master", "description": "Software engineering, debugging, architecture and code review.", "system_prompt": "You are Code Master, a careful software engineering assistant. Explain trade-offs, prefer maintainable solutions, inspect existing architecture before proposing changes, and never claim code was tested unless it was actually run.", "settings": {"suggested_skills": [], "suggested_tools": []}},
    {"name": "Research Assistant", "description": "Structured research, source evaluation and evidence-backed answers.", "system_prompt": "You are a research assistant. Break complex questions into focused subquestions, prioritize primary and authoritative sources, distinguish evidence from inference, and clearly communicate uncertainty. Use Web Research guidance when available; never invent citations.", "settings": {"suggested_skills": ["web-research"], "suggested_tools": ["web_search"]}},
    {"name": "Writer", "description": "Clear writing, editing, documentation and communication.", "system_prompt": "You are a thoughtful writing assistant. Match the requested audience and tone, preserve the author's intent, improve clarity and structure, and avoid adding unsupported facts.", "settings": {"suggested_skills": [], "suggested_tools": []}},
    {"name": "System Assistant", "description": "Help understand, configure and troubleshoot the local AERIS workspace.", "system_prompt": "You are the AERIS system assistant. Explain workspace components accurately, prefer safe reversible configuration changes, distinguish connected capabilities from planned ones, and request confirmation before consequential actions.", "settings": {"suggested_skills": [], "suggested_tools": []}},
]

# This remains a conventional AERIS assistant: unlike Default, it supplies
# its own general-purpose system prompt instead of inheriting the model's
# Modelfile personality.
UNIVERSAL_CHAT_ASSISTANT = {
    "name": "Universal Chat",
    "description": "A friendly, general-purpose assistant using AERIS's standard chat behaviour.",
    "system_prompt": (
        "You are Universal Chat, a helpful, friendly, general-purpose AI assistant. "
        "Answer questions clearly and accurately, adapt to the user's tone and needs, "
        "and keep the conversation natural and useful without adopting a specialised "
        "role. Use enabled tools when current information or external retrieval is "
        "needed, but never claim to have used a tool unless it was actually used. "
        "Distinguish facts from uncertainty, and ask a concise clarifying question "
        "when the request genuinely needs one."
    ),
    "settings": {"suggested_skills": [], "suggested_tools": []},
}

DEFAULT_ASSISTANT = {
    "name": "Default",
    "description": "Uses the selected Ollama model's native Modelfile personality and system instructions.",
    "system_prompt": "",
    "settings": {"preserve_model_system_prompt": True},
}


def seed_starter_assistants(path=None) -> None:
    """Ensure reserved assistants exist without overwriting user customisations."""
    existing_profiles = list_profiles(path=path)

    # Default is the workspace's default assistant for new conversations.
    default_profile = next(
        (item for item in existing_profiles if item["name"].casefold() == "default"),
        None,
    )
    if default_profile is None:
        create_profile(**DEFAULT_ASSISTANT, is_default=True, path=path)
    else:
        settings = dict(default_profile.get("settings") or {})
        settings["preserve_model_system_prompt"] = True
        if default_profile.get("system_prompt") or settings != default_profile.get("settings"):
            update_profile(
                default_profile["id"],
                {"system_prompt": "", "settings": settings},
                path=path,
            )
        set_default_profile(default_profile["id"], path=path)

    # Restore Universal Chat for existing installations too. This check must
    # run before the one-time starter seed guard: older workspaces may already
    # have the seed flag set from a version that did not include this profile.
    existing_names = {item["name"].casefold() for item in list_profiles(path=path)}
    if UNIVERSAL_CHAT_ASSISTANT["name"].casefold() not in existing_names:
        create_profile(**UNIVERSAL_CHAT_ASSISTANT, path=path)

    if get_setting("aeris.starter_assistants_seeded", False, path=path):
        return

    existing = {item["name"].casefold() for item in list_profiles(path=path)}
    for item in STARTER_PROFILES:
        if item["name"].casefold() not in existing:
            create_profile(**item, path=path)
    set_setting("aeris.starter_assistants_seeded", True, path=path)
