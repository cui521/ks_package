import os
from package.utility import read_dict, read_text

path_current = os.path.dirname(os.path.abspath(__file__))
path_root = os.path.dirname(path_current)
path_promoters = os.path.join(path_root, "promoters")
path_users_json = os.path.join(path_root, "users.json")
path_test_txt = os.path.join(path_root, "test.txt")
path_promoter_ids_txt = os.path.join(path_root, "promoter_ids.txt")
path_ai_config_json = os.path.join(path_root, "ai_config.json")

promoter_ids = [
    line.strip()
    for line in read_text(path_promoter_ids_txt).splitlines()
    if line.strip()
]


def read_env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default

    return value.strip().lower() in {"1", "true", "yes", "on"}

def normalize_ai_base_url(value: str) -> str:
    base_url = str(value or "").strip().rstrip("/")
    if base_url == "":
        return "https://api.openai.com/v1/responses"

    if base_url.endswith("/responses"):
        return base_url

    if base_url.endswith("/v1"):
        return f"{base_url}/responses"

    return f"{base_url}/v1/responses"


ai_config = read_dict(path_ai_config_json, default={})
ai_enabled = read_env_bool(
    "KUAISHOU_AI_ENABLED",
    bool(ai_config.get("enabled", True)),
)
ai_api_key = os.getenv("KUAISHOU_AI_API_KEY", str(ai_config.get("api_key", "")).strip()).strip()
ai_base_url = normalize_ai_base_url(
    os.getenv("KUAISHOU_AI_BASE_URL", str(ai_config.get("base_url", "")).strip())
)
ai_model = os.getenv("KUAISHOU_AI_MODEL", str(ai_config.get("model", "gpt-4.1-mini")).strip()).strip()
ai_timeout_seconds = int(
    os.getenv("KUAISHOU_AI_TIMEOUT_SECONDS", str(ai_config.get("timeout_seconds", 90)))
)


