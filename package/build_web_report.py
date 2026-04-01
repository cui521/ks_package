import argparse
import json
from pathlib import Path
from typing import Any

from .buyer_profile_store import resolve_latest_buyer_profile_path, resolve_match_result_path


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT_DIR = ROOT / "web_report_daren_match"


def get_default_buyer_profile_path() -> Path:
    return resolve_latest_buyer_profile_path()


def get_default_match_result_path(buyer_profile_path: Path | None = None) -> Path | None:
    return resolve_match_result_path(buyer_profile_path or get_default_buyer_profile_path())


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def get_promoter_path(promoter_id: str) -> Path:
    return ROOT / "promoters" / f"{promoter_id}.json"


def get_dict_value(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    return value if isinstance(value, dict) else {}


def get_list_value(data: dict[str, Any], key: str) -> list[Any]:
    value = data.get(key)
    return value if isinstance(value, list) else []


def compact_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def compact_int(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)

    text = compact_text(value).replace(",", "")
    if not text:
        return 0
    try:
        return int(float(text))
    except ValueError:
        return 0


def extract_promoter_snapshot(promoter_id: str) -> dict[str, Any]:
    data = load_json(get_promoter_path(promoter_id))

    promoter_info = get_dict_value(data, "达人信息")
    overview = get_dict_value(data, "概况")
    audience = get_dict_value(data, "粉丝特性分析_标签")
    recent = get_dict_value(data, "带货分析_近30天")
    food = get_dict_value(data, "带货商品_食品饮料类")
    categories = get_list_value(data, "热销类目top3")
    effect_3m = get_dict_value(data, "推广效果_近3个月")
    effect_history = get_dict_value(data, "推广效果_GMV历史")
    query_count_3m = compact_int(effect_history.get("累计记录数") or effect_3m.get("记录数"))
    query_start_date = compact_text(effect_history.get("最近查询开始日期"))
    query_end_date = compact_text(effect_history.get("最近查询结束日期"))

    recent_store_gmv_fen = compact_int(
        effect_3m.get("支付GMV总和_分") or effect_history.get("最近查询3个月GMV_分")
    )
    history_store_gmv_fen = compact_int(
        effect_history.get("历史总GMV_分") or effect_3m.get("历史总GMV_分")
    )
    has_store_sales = recent_store_gmv_fen > 0 or history_store_gmv_fen > 0

    food_items = []
    for item in get_list_value(food, "itemList")[:3]:
        if not isinstance(item, dict):
            continue
        food_items.append(
            {
                "title": compact_text(item.get("itemTitle")),
                "price": compact_text(item.get("itemPriceStr")),
                "sale": compact_text(item.get("itemSale")),
                "shortVideoCount": compact_text(item.get("shortVideoCount")),
                "liveStreamCount": compact_text(item.get("liveStreamCount")),
            }
        )

    audience_cards = []
    for key in ["性别", "年龄", "城市", "地域", "客单价"]:
        labels = [compact_text(label) for label in get_list_value(audience, key) if compact_text(label)]
        if not labels:
            continue
        audience_cards.append({"title": key, "labels": labels})

    category_cards = []
    for item in categories:
        if not isinstance(item, dict):
            continue
        category_cards.append(
            {
                "name": compact_text(item.get("类目")),
                "avgPrice": compact_text(item.get("均价")),
                "sales": compact_text(item.get("销售额")),
            }
        )

    return {
        "promoterId": promoter_id,
        "name": compact_text(promoter_info.get("姓名")) or promoter_id,
        "updatedAt": compact_text(promoter_info.get("数据更新于")),
        "overview": {
            "fans": compact_text(overview.get("粉丝数")),
            "promotedProducts": compact_text(overview.get("推广商品数")),
            "shops": compact_text(overview.get("合作店铺数")),
            "distributionSales": compact_text(overview.get("分销销售额")),
            "liveCount": compact_text(overview.get("带货直播次数")),
            "avgLiveSales": compact_text(overview.get("场均销售额")),
            "videoCount": compact_text(overview.get("带货视频数量")),
            "videoViews": compact_text(overview.get("带货视频播放量")),
            "shortVideoSales": compact_text(overview.get("带货短视频销售额")),
            "avgVideoSales": compact_text(overview.get("单视频平均销售额")),
        },
        "recent": {
            "sales": compact_text(recent.get("总销售额")),
            "avgLiveSales": compact_text(recent.get("场均销售额")),
            "avgLiveViews": compact_text(recent.get("场均观看人数")),
            "avgCustomerPrice": compact_text(recent.get("平均客单价")),
        },
        "foodCount": compact_text(food.get("total")),
        "foodItems": food_items,
        "categories": category_cards,
        "audience": audience_cards,
        "storeGmv": {
            "recent3m": compact_text(effect_3m.get("支付GMV总和") or effect_history.get("最近查询3个月GMV")),
            "historyTotal": compact_text(effect_history.get("历史总GMV") or effect_3m.get("历史总GMV")),
            "recent3mFen": recent_store_gmv_fen,
            "historyTotalFen": history_store_gmv_fen,
            "hasSales": has_store_sales,
        },
        "queryStats": {
            "queryCount3m": query_count_3m,
            "queryStartDate": query_start_date,
            "queryEndDate": query_end_date,
        },
    }


def build_report_data_from_objects(
    buyer_profile: dict[str, Any],
    match_result: dict[str, Any],
) -> dict[str, Any]:
    top_matches = []
    for item in match_result.get("top_matches", []):
        if not isinstance(item, dict):
            continue
        promoter_id = compact_text(item.get("promoter_id"))
        if not promoter_id:
            continue
        promoter = extract_promoter_snapshot(promoter_id)
        top_matches.append(
            {
                **promoter,
                "matchScore": item.get("match_score", 0),
                "tier": compact_text(item.get("tier")),
                "reason": compact_text(item.get("reason")),
                "risk": compact_text(item.get("risk")),
            }
        )

    low_priority = []
    for item in match_result.get("low_priority", []):
        if not isinstance(item, dict):
            continue
        promoter_id = compact_text(item.get("promoter_id"))
        if not promoter_id:
            continue
        promoter = extract_promoter_snapshot(promoter_id)
        low_priority.append(
            {
                "promoterId": promoter_id,
                "name": promoter.get("name", promoter_id),
                "reason": compact_text(item.get("reason")),
                "audience": promoter.get("audience", []),
                "overview": promoter.get("overview", {}),
                "storeGmv": promoter.get("storeGmv", {}),
                "queryStats": promoter.get("queryStats", {}),
            }
        )

    meta = get_dict_value(match_result, "_meta")

    return {
        "reportTitle": "达人分销买家画像 x 达人匹配报告",
        "buyerProfile": {
            "profileName": compact_text(buyer_profile.get("profile_name")),
            "sourcePage": compact_text(buyer_profile.get("source_page")),
            "capturedAt": compact_text(buyer_profile.get("captured_at")),
            "pageUpdatedAt": compact_text(buyer_profile.get("page_updated_at")),
            "segment": compact_text(buyer_profile.get("selected_segment")),
            "pathSource": compact_text(buyer_profile.get("selected_path_source")),
            "statRange": compact_text(buyer_profile.get("stat_range")),
            "compareRange": compact_text(buyer_profile.get("compare_range")),
            "businessContext": get_dict_value(buyer_profile, "business_context"),
            "coreMetrics": get_dict_value(buyer_profile, "core_metrics"),
            "crowdProfile": get_dict_value(buyer_profile, "crowd_profile"),
            "topCities": get_list_value(buyer_profile, "top_cities")[:8],
            "topProducts": get_list_value(buyer_profile, "top_products")[:4],
        },
        "analysis": {
            "buyerSummary": compact_text(match_result.get("buyer_summary")),
            "strategy": compact_text(match_result.get("strategy")),
            "model": compact_text(meta.get("model")),
            "analyzedAt": compact_text(meta.get("analyzed_at")),
            "buyerProfileName": compact_text(meta.get("buyer_profile")),
        },
        "topMatches": top_matches,
        "lowPriority": low_priority,
    }


def build_report_data(buyer_profile_path: Path, match_result_path: Path) -> dict[str, Any]:
    buyer_profile = load_json(buyer_profile_path)
    match_result = load_json(match_result_path)
    return build_report_data_from_objects(buyer_profile, match_result)


def build_data_script(payload: dict[str, Any]) -> str:
    json_text = json.dumps(payload, ensure_ascii=False, indent=2)
    return f"window.REPORT_DATA = {json_text};\n"


def main() -> None:
    default_buyer_profile = get_default_buyer_profile_path()
    default_match_result = get_default_match_result_path(default_buyer_profile)

    parser = argparse.ArgumentParser(description="Build a static web report for promoter analysis.")
    parser.add_argument("--buyer-profile", default=str(default_buyer_profile), help="Path to buyer profile JSON.")
    parser.add_argument(
        "--match-result",
        default=str(default_match_result) if default_match_result else "",
        help="Path to AI match result JSON.",
    )
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="Output web report directory.")
    args = parser.parse_args()

    buyer_profile_path = Path(args.buyer_profile).resolve()
    output_dir = Path(args.output_dir).resolve()

    if args.match_result:
        match_result_path = Path(args.match_result).resolve()
        payload = build_report_data(buyer_profile_path, match_result_path)
    else:
        payload = build_report_data_from_objects(load_json(buyer_profile_path), {})
    output_path = output_dir / "report-data.js"
    write_text(output_path, build_data_script(payload))
    print(json.dumps({"report_data_js": str(output_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
