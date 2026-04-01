import json
import time
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import requests

from .env import ai_api_key, ai_base_url, ai_enabled, ai_model, ai_timeout_seconds


class PromoterAIAnalyzer:
    def __init__(self):
        self.enabled = bool(ai_enabled and ai_api_key and ai_base_url and ai_model)
        self.api_key = ai_api_key
        self.base_url = ai_base_url
        self.model = ai_model
        self.timeout_seconds = ai_timeout_seconds

    def analyze(self, promoter) -> dict[str, Any] | None:
        if self.enabled is not True:
            return None

        content = self._request_via_responses(promoter)
        if not content:
            content = self._request_via_chat_completions(promoter)
        if not content:
            raise ValueError("AI response did not contain any text output")

        result = json.loads(self._strip_code_block(content))
        if not isinstance(result, dict):
            raise ValueError("AI response JSON must be an object")

        result["_meta"] = {
            "model": self.model,
            "analyzed_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
        }
        return result

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _chat_completions_url(self) -> str:
        parsed = urlsplit(self.base_url)
        path = parsed.path.rstrip("/")
        if path.endswith("/responses"):
            path = path[: -len("/responses")] + "/chat/completions"
        elif path.endswith("/v1"):
            path = f"{path}/chat/completions"
        else:
            path = "/v1/chat/completions"
        return urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))

    def _request_via_responses(self, promoter) -> str:
        payload = self._build_request_payload(promoter)
        response = requests.post(
            self.base_url,
            headers=self._headers(),
            json=payload,
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        return self._extract_response_text(response.json())

    def _request_via_chat_completions(self, promoter) -> str:
        payload = self._build_chat_completions_payload(promoter)
        response = requests.post(
            self._chat_completions_url(),
            headers=self._headers(),
            json=payload,
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        return self._extract_response_text(response.json())

    def _build_request_payload(self, promoter) -> dict[str, Any]:
        promoter_snapshot = self._build_promoter_snapshot(promoter)
        schema = {
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "recommendation_level": {
                    "type": "string",
                    "enum": ["high", "medium", "low", "reject"],
                },
                "fit_score": {"type": "number"},
                "audience_profile": {"type": "string"},
                "core_strengths": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "risk_points": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "suggested_products": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "cooperation_advice": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "next_actions": {
                    "type": "array",
                    "items": {"type": "string"},
                },
            },
            "required": [
                "summary",
                "recommendation_level",
                "fit_score",
                "audience_profile",
                "core_strengths",
                "risk_points",
                "suggested_products",
                "cooperation_advice",
                "next_actions",
            ],
            "additionalProperties": False,
        }
        prompt = (
            "你是电商选品和达人合作分析助手。"
            "请根据给定的达人结构化数据，输出适合商家决策的结论。"
            "不要编造不存在的数据，不确定时请在结论里体现谨慎判断。"
            "fit_score 使用 0 到 100 的数值。"
            "recommendation_level 只能从 high、medium、low、reject 里选一个。"
            "cooperation_advice 和 next_actions 请尽量写得具体可执行。"
            "\n\n达人数据:\n"
            f"{json.dumps(promoter_snapshot, ensure_ascii=False, indent=2)}"
        )

        return {
            "model": self.model,
            "input": [
                {
                    "role": "system",
                    "content": [
                        {
                            "type": "input_text",
                            "text": "你擅长达人带货分析、选品匹配、合作风险判断和运营建议。",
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
                    "name": "promoter_analysis",
                    "schema": schema,
                    "strict": True,
                }
            },
        }

    def _build_chat_completions_payload(self, promoter) -> dict[str, Any]:
        promoter_snapshot = self._build_promoter_snapshot(promoter)
        prompt = (
            "你是电商选品和达人合作分析助手。"
            "请根据给定的达人结构化数据，输出 JSON，不要输出任何额外说明。"
            "JSON 必须包含这些字段："
            "summary, recommendation_level, fit_score, audience_profile, "
            "core_strengths, risk_points, suggested_products, cooperation_advice, next_actions。"
            "recommendation_level 只能是 high、medium、low、reject。"
            "fit_score 是 0 到 100 的数字。"
            "数组字段都输出字符串数组。"
            "\n\n达人数据:\n"
            f"{json.dumps(promoter_snapshot, ensure_ascii=False, indent=2)}"
        )

        return {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": "你擅长达人带货分析、选品匹配、合作风险判断和运营建议。",
                },
                {"role": "user", "content": prompt},
            ],
            "response_format": {"type": "json_object"},
        }

    def _build_promoter_snapshot(self, promoter) -> dict[str, Any]:
        table = promoter.table or {}
        product_block = table.get("带货商品_食品饮料类", {})
        item_list = product_block.get("itemList", []) if isinstance(product_block, dict) else []

        top_items = []
        for item in item_list[:8]:
            if not isinstance(item, dict):
                continue

            top_items.append(
                {
                    "title": item.get("itemTitle", ""),
                    "price": item.get("itemPriceStr", ""),
                    "sale_range": item.get("itemSale", ""),
                    "store": item.get("itemStore", ""),
                    "live_stream_count": item.get("liveStreamCount", 0),
                    "short_video_count": item.get("shortVideoCount", 0),
                }
            )

        return {
            "query_info": table.get("查询信息", {}),
            "promoter_info": table.get("达人信息", {}),
            "overview": table.get("概况", {}),
            "match_score": table.get("达人匹配度", {}),
            "top_categories": table.get("热销类目top3", []),
            "fan_tags": table.get("粉丝特性分析_标签", {}),
            "sales_30d": table.get("带货分析_近30天", {}),
            "pay_gmv_3m": table.get("推广效果_近3个月", {}),
            "history_gmv": table.get("推广效果_GMV历史", {}),
            "food_product_total": product_block.get("total", 0) if isinstance(product_block, dict) else 0,
            "food_top_items": top_items,
        }

    @staticmethod
    def _extract_response_text(response_json: dict[str, Any]) -> str:
        output_text = response_json.get("output_text")
        if isinstance(output_text, str) and output_text.strip():
            return output_text.strip()

        for item in response_json.get("output", []):
            for content in item.get("content", []):
                text = content.get("text")
                if isinstance(text, str) and text.strip():
                    return text.strip()

        choices = response_json.get("choices", [])
        for choice in choices:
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

    @staticmethod
    def _strip_code_block(content: str) -> str:
        content = content.strip()
        if content.startswith("```") and content.endswith("```"):
            lines = content.splitlines()
            if len(lines) >= 3:
                return "\n".join(lines[1:-1]).strip()
        return content
