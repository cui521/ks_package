import argparse
import json
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import requests

from .buyer_profile_store import resolve_latest_buyer_profile_path


ROOT = Path(__file__).resolve().parent.parent
PATH_AI_CONFIG = ROOT / "ai_config.json"
PATH_PROMOTERS = ROOT / "promoters"
PATH_EXPORT = ROOT / "export"


def load_json(path: Path) -> Any:
    text = path.read_text(encoding="utf-8")
    return json.loads(text)


def create_http_session() -> requests.Session:
    session = requests.Session()
    session.trust_env = False
    session.proxies = {"http": None, "https": None}
    return session


def normalize_base_url(value: str) -> str:
    base_url = str(value or "").strip().rstrip("/")
    if not base_url:
        return "https://api.openai.com/v1/responses"
    if base_url.endswith("/responses"):
        return base_url
    if base_url.endswith("/v1"):
        return f"{base_url}/responses"
    return f"{base_url}/v1/responses"


def chat_completions_url(base_url: str) -> str:
    parsed = urlsplit(base_url)
    path = parsed.path.rstrip("/")
    if path.endswith("/responses"):
        path = path[: -len("/responses")] + "/chat/completions"
    elif path.endswith("/v1"):
        path = f"{path}/chat/completions"
    else:
        path = "/v1/chat/completions"
    return urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


def extract_text(response_json: dict[str, Any]) -> str:
    output_text = response_json.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        return output_text.strip()

    for item in response_json.get("output", []):
        for content in item.get("content", []):
            text = content.get("text")
            if isinstance(text, str) and text.strip():
                return text.strip()

    for choice in response_json.get("choices", []):
        message = choice.get("message", {})
        content = message.get("content")
        if isinstance(content, str) and content.strip():
            return content.strip()
        if isinstance(content, list):
            for item in content:
                if isinstance(item, dict):
                    text = item.get("text")
                    if isinstance(text, str) and text.strip():
                        return text.strip()

    return ""


def strip_code_block(content: str) -> str:
    content = content.strip()
    if content.startswith("```") and content.endswith("```"):
        lines = content.splitlines()
        if len(lines) >= 3:
            return "\n".join(lines[1:-1]).strip()
    return content


def load_promoter_candidates(selected_ids: list[str] | None = None) -> list[dict[str, Any]]:
    selected_id_set = {str(item).strip() for item in (selected_ids or []) if str(item).strip()}
    candidates = []
    for path in sorted(PATH_PROMOTERS.glob("*.json")):
        if selected_id_set and path.stem not in selected_id_set:
            continue
        data = load_json(path)
        ai = data.get("ai_analysis") or {}
        summary = str(ai.get("summary", "")).strip()
        if not summary:
            continue

        candidates.append(
            {
                "promoter_id": path.stem,
                "ai_summary": summary,
                "recommendation_level": ai.get("recommendation_level", ""),
                "fit_score": ai.get("fit_score", ""),
                "risk_points": ai.get("risk_points", [])[:4],
                "cooperation_advice": ai.get("cooperation_advice", [])[:3],
            }
        )
    return candidates


def build_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "buyer_summary": {"type": "string"},
            "top_matches": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "promoter_id": {"type": "string"},
                        "match_score": {"type": "number"},
                        "tier": {"type": "string"},
                        "reason": {"type": "string"},
                        "risk": {"type": "string"},
                    },
                    "required": [
                        "promoter_id",
                        "match_score",
                        "tier",
                        "reason",
                        "risk",
                    ],
                    "additionalProperties": False,
                },
            },
            "low_priority": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "promoter_id": {"type": "string"},
                        "reason": {"type": "string"},
                    },
                    "required": ["promoter_id", "reason"],
                    "additionalProperties": False,
                },
            },
            "strategy": {"type": "string"},
        },
        "required": ["buyer_summary", "top_matches", "low_priority", "strategy"],
        "additionalProperties": False,
    }


def build_prompt(buyer_profile: dict[str, Any], promoters: list[dict[str, Any]]) -> str:
    return (
        "你是电商选品和达人投放分析助手。"
        "请基于当前“达人分销买家画像”重新分析达人库，不要沿用旧的店铺自销判断。"
        "重点看：食品/零食/特产适配度、短视频承接能力、女性与31-40岁人群匹配、"
        "北方/下沉市场匹配、低客单价格带、合作风险。"
        "请优先输出最值得现在测试的达人。"
        "\n\n当前买家画像:\n"
        f"{json.dumps(buyer_profile, ensure_ascii=False, indent=2)}"
        "\n\n达人库摘要:\n"
        f"{json.dumps(promoters, ensure_ascii=False, indent=2)}"
    )


def request_analysis(
    api_key: str,
    base_url: str,
    model: str,
    timeout_seconds: int,
    buyer_profile: dict[str, Any],
    promoters: list[dict[str, Any]],
) -> dict[str, Any]:
    prompt = build_prompt(buyer_profile, promoters)
    schema = build_schema()
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": model,
        "input": [
            {
                "role": "system",
                "content": [
                    {
                        "type": "input_text",
                        "text": "你擅长买家画像分析、达人筛选、投放优先级排序和风险判断。",
                    }
                ],
            },
            {
                "role": "user",
                "content": [{"type": "input_text", "text": prompt}],
            },
        ],
        "text": {
            "format": {
                "type": "json_schema",
                "name": "buyer_promoter_match",
                "schema": schema,
                "strict": True,
            }
        },
    }

    with create_http_session() as session:
        response = session.post(
            base_url,
            headers=headers,
            json=payload,
            timeout=timeout_seconds,
        )
        response.raise_for_status()
        content = extract_text(response.json())

        if not content:
            fallback_payload = {
                "model": model,
                "messages": [
                    {
                        "role": "system",
                        "content": "你擅长买家画像分析、达人筛选、投放优先级排序和风险判断。",
                    },
                    {"role": "user", "content": prompt},
                ],
                "response_format": {"type": "json_object"},
            }
            response = session.post(
                chat_completions_url(base_url),
                headers=headers,
                json=fallback_payload,
                timeout=timeout_seconds,
            )
            response.raise_for_status()
            content = extract_text(response.json())

    if not content:
        raise ValueError("AI response did not contain text output")

    result = json.loads(strip_code_block(content))
    result["_meta"] = {
        "model": model,
        "analyzed_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
        "buyer_profile": buyer_profile.get("profile_name", ""),
    }
    return result


def render_markdown(result: dict[str, Any]) -> str:
    lines = ["# 达人重分析结果", ""]
    lines.append("## 买家画像摘要")
    lines.append(result.get("buyer_summary", ""))
    lines.append("")
    lines.append("## 优先达人")
    for item in result.get("top_matches", []):
        lines.append(
            f"- `{item['promoter_id']}` | 分数 `{item['match_score']}` | {item['tier']} | {item['reason']} | 风险：{item['risk']}"
        )
    lines.append("")
    lines.append("## 低优先级")
    for item in result.get("low_priority", []):
        lines.append(f"- `{item['promoter_id']}` | {item['reason']}")
    lines.append("")
    lines.append("## 策略")
    lines.append(result.get("strategy", ""))
    lines.append("")
    return "\n".join(lines)


def save_outputs(buyer_profile_path: Path, result: dict[str, Any]) -> tuple[Path, Path]:
    PATH_EXPORT.mkdir(parents=True, exist_ok=True)
    stem = buyer_profile_path.stem
    json_path = PATH_EXPORT / f"{stem}_promoter_match.json"
    md_path = PATH_EXPORT / f"{stem}_promoter_match.md"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(result), encoding="utf-8")
    return json_path, md_path


def analyze_promoters_against_buyer_profile(
    buyer_profile_path: Path,
    selected_ids: list[str] | None = None,
    output_stem: str | None = None,
) -> tuple[dict[str, Any], Path | None, Path | None]:
    buyer_profile_path = Path(buyer_profile_path).resolve()
    buyer_profile = load_json(buyer_profile_path)
    ai_config = load_json(PATH_AI_CONFIG)
    promoters = load_promoter_candidates(selected_ids=selected_ids)

    if not promoters:
        raise ValueError("No promoter candidates with AI analysis were found for the selected IDs")

    result = request_analysis(
        api_key=str(ai_config.get("api_key", "")).strip(),
        base_url=normalize_base_url(str(ai_config.get("base_url", "")).strip()),
        model=str(ai_config.get("model", "gpt-4.1-mini")).strip(),
        timeout_seconds=int(ai_config.get("timeout_seconds", 90)),
        buyer_profile=buyer_profile,
        promoters=promoters,
    )

    json_path = None
    md_path = None
    if output_stem is not None:
        PATH_EXPORT.mkdir(parents=True, exist_ok=True)
        json_path = PATH_EXPORT / f"{output_stem}.json"
        md_path = PATH_EXPORT / f"{output_stem}.md"
        json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        md_path.write_text(render_markdown(result), encoding="utf-8")
    else:
        json_path, md_path = save_outputs(buyer_profile_path, result)

    return result, json_path, md_path


def main() -> None:
    default_buyer_profile = resolve_latest_buyer_profile_path()
    parser = argparse.ArgumentParser(description="Re-analyze promoters against a buyer profile.")
    parser.add_argument(
        "--buyer-profile",
        default=str(default_buyer_profile),
        help="Path to buyer profile JSON.",
    )
    args = parser.parse_args()

    result, json_path, md_path = analyze_promoters_against_buyer_profile(Path(args.buyer_profile))
    print(json.dumps({"json": str(json_path), "markdown": str(md_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
