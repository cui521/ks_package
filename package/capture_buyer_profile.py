from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

from .buyer_profile_store import build_profile_path, build_raw_text_path


SOURCE_PAGE = "快手小店生意通 -> 用户 -> 买家分析 -> 达人分销"
WINDOW_KEYWORD = "快手小店生意通"

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def encode_powershell(script: str) -> str:
    return base64.b64encode(script.encode("utf-16le")).decode("ascii")


def run_powershell(script: str) -> str:
    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-EncodedCommand",
            encode_powershell(script),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
        creationflags=CREATE_NO_WINDOW,
    )
    return completed.stdout.strip()


def capture_document_text(
    window_keyword: str = WINDOW_KEYWORD,
    browser_names: tuple[str, ...] = ("chrome", "msedge"),
) -> tuple[str, str, str]:
    browser_array = ", ".join(f"'{name}'" for name in browser_names)
    script = f"""
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

$keyword = {window_keyword!r}
$browserNames = @({browser_array})
$targets = foreach ($name in $browserNames) {{
    Get-Process -Name $name -ErrorAction SilentlyContinue |
        Where-Object {{ $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle -like "*$keyword*" }}
}}

if (-not $targets) {{
    throw "未找到已打开的快手小店生意通窗口，请先打开买家分析 -> 达人分销页面。"
}}

$target = $targets | Select-Object -First 1
$root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$target.MainWindowHandle)
if ($null -eq $root) {{
    throw "无法读取浏览器窗口的 UI Automation 根节点。"
}}

$condition = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::Document
)
$documents = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $condition)
if ($documents.Count -eq 0) {{
    throw "页面正文尚未就绪，请把买家分析页面停留在前台后重试。"
}}

$document = $documents.Item(0)
try {{
    $pattern = $document.GetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern)
}} catch {{
    throw "当前页面不支持正文文本读取，请刷新页面后再试。"
}}

$text = $pattern.DocumentRange.GetText(-1)
$payload = @{{
    processName = $target.ProcessName
    windowTitleBase64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($target.MainWindowTitle))
    textBase64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($text))
}}

$payload | ConvertTo-Json -Compress
"""
    payload = json.loads(run_powershell(script))
    text = base64.b64decode(payload["textBase64"]).decode("utf-8")
    window_title = base64.b64decode(payload["windowTitleBase64"]).decode("utf-8")
    process_name = str(payload["processName"])
    return text, window_title, process_name


def normalize_lines(raw_text: str) -> list[str]:
    text = (
        raw_text.replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\uFFFC", "\n")
        .replace("\xa0", " ")
        .replace("\u200b", "")
        .replace("\u200e", "")
        .replace("\u200f", "")
    )
    lines: list[str] = []
    for raw_line in text.split("\n"):
        line = re.sub(r"\s+", " ", raw_line).strip()
        if line:
            lines.append(line)
    return lines


def joined_text(lines: list[str]) -> str:
    return "\n".join(lines)


def find_line(lines: list[str], value: str, start: int = 0) -> int:
    for index in range(start, len(lines)):
        if lines[index] == value:
            return index
    return -1


def slice_between(lines: list[str], start_label: str, end_label: str) -> list[str]:
    start = find_line(lines, start_label)
    if start == -1:
        return []
    end = find_line(lines, end_label, start + 1)
    if end == -1:
        return lines[start + 1 :]
    return lines[start + 1 : end]


def is_numeric_token(value: str) -> bool:
    token = value.strip()
    return bool(re.fullmatch(r"[￥¥]?[0-9,]+(?:\.\d+)?%?", token)) or token == "-"


def parse_number(value: str) -> int | float | None:
    token = (
        str(value or "")
        .strip()
        .replace("￥", "")
        .replace("¥", "")
        .replace("%", "")
        .replace("人", "")
        .replace(",", "")
    )
    if token in {"", "-", "--"}:
        return None
    if "." in token:
        return float(token)
    return int(token)


def format_price(value: int | float | None) -> str | None:
    if value is None:
        return None
    return f"{float(value):.2f}"


def parse_iso_date(chinese_date: str | None) -> str:
    if not chinese_date:
        return ""
    match = re.search(r"(\d{4})年(\d{2})月(\d{2})日", chinese_date)
    if not match:
        return str(chinese_date)
    return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"


def parse_range_days(stat_range: str) -> str:
    match = re.fullmatch(r"(\d{4}-\d{2}-\d{2})~(\d{4}-\d{2}-\d{2})", stat_range)
    if not match:
        return ""
    start = datetime.strptime(match.group(1), "%Y-%m-%d")
    end = datetime.strptime(match.group(2), "%Y-%m-%d")
    days = (end - start).days + 1
    return f"{days}天"


def find_following_value(
    lines: list[str],
    label: str,
    start: int,
    end: int,
) -> int | float | None:
    index = find_line(lines, label, start)
    if index == -1 or index >= end:
        return None
    for cursor in range(index + 1, min(index + 6, end)):
        token = lines[cursor]
        if is_numeric_token(token):
            return parse_number(token)
    return None


def extract_pair_after_label(lines: list[str], label: str) -> dict[str, Any]:
    index = find_line(lines, label)
    if index == -1 or index + 2 >= len(lines):
        return {}
    value = lines[index + 1]
    ratio_line = lines[index + 2]
    match = re.search(r"占比\s*([0-9.]+)%", ratio_line)
    return {
        "主导": value,
        "占比": parse_number(match.group(1)) if match else None,
    }


def clean_product_name(value: str) -> str:
    name = str(value or "").strip().replace("…", "")
    if len(name) >= 12:
        head = name[:6]
        repeat_at = name.find(head, 6)
        if repeat_at >= 6:
            name = name[:repeat_at].strip()
    return name


def build_price_band_hint(top_products: list[dict[str, Any]], core_metrics: dict[str, Any]) -> list[str]:
    values: list[str] = []
    seen: set[str] = set()

    for product in top_products:
        price = format_price(product.get("price"))
        if price and price not in seen:
            seen.add(price)
            values.append(price)
        if len(values) >= 2:
            break

    customer_price = format_price(core_metrics.get("客单价"))
    if customer_price and customer_price not in seen:
        seen.add(customer_price)
        values.append(customer_price)

    return values[:3]


def infer_product_theme(top_products: list[dict[str, Any]], core_metrics: dict[str, Any]) -> str:
    names = " ".join(str(item.get("name", "")) for item in top_products[:5])
    parts: list[str] = []

    if "山西" in names and ("烤馍" in names or "纯碱" in names):
        parts.append("山西纯碱烤馍")
    if any(keyword in names for keyword in ["零食", "特产", "早餐", "代餐"]):
        parts.append("零食特产")
    price = core_metrics.get("客单价")
    if isinstance(price, (int, float)) and price <= 30:
        parts.append("低客单快消食品")

    return "、".join(parts) if parts else "达人分销买家分析页自动采集"


def parse_core_metrics(lines: list[str]) -> dict[str, Any]:
    section_start = find_line(lines, "核心数据")
    section_end = find_line(lines, "用户路径分析", section_start + 1)
    if section_start == -1:
        return {}
    if section_end == -1:
        section_end = len(lines)

    metric_names = [
        "成交用户数",
        "首购用户数",
        "复购用户数",
        "客单价",
        "人均成交件数",
        "直播间引导成交用户数",
        "带货短视频引导成交用户数",
    ]
    metrics: dict[str, Any] = {}
    for name in metric_names:
        value = find_following_value(lines, name, section_start, section_end)
        if value is not None:
            metrics[name] = value
    return metrics


def infer_selected_path_source(core_metrics: dict[str, Any]) -> str:
    live_value = core_metrics.get("直播间引导成交用户数")
    video_value = core_metrics.get("带货短视频引导成交用户数")
    if live_value == 0 and isinstance(video_value, (int, float)) and video_value > 0:
        return "短视频"
    if video_value == 0 and isinstance(live_value, (int, float)) and live_value > 0:
        return "直播间"
    return "未识别"


def parse_user_path_analysis(lines: list[str], core_metrics: dict[str, Any]) -> dict[str, Any]:
    section = slice_between(lines, "用户路径分析", "人群流向")
    if not section:
        return {}

    data: dict[str, Any] = {
        "selected_source": infer_selected_path_source(core_metrics),
    }
    value_labels = [
        "内容触达用户量",
        "商品点击用户量",
        "创建订单用户量",
        "成交用户量",
    ]
    for label in value_labels:
        index = find_line(section, label)
        if index != -1 and index + 1 < len(section):
            data[label] = parse_number(section[index + 1])

    rates = [parse_number(line) for line in section if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?%", line)]
    if len(rates) >= 4:
        data["内容触达到点击转化率"] = rates[0]
        data["点击到下单转化率"] = rates[1]
        data["下单到成交转化率"] = rates[2]
        data["成交占内容触达转化率"] = rates[3]

    loss_labels = ["非商品兴趣用户", "潜在兴趣用户", "高度可转化用户"]
    loss_map: dict[str, Any] = {}
    for label in loss_labels:
        index = find_line(section, label)
        if index != -1 and index + 2 < len(section):
            loss_map[label] = parse_number(section[index + 2])
    if loss_map:
        data["流失分析"] = loss_map

    click_value = data.get("商品点击用户量")
    order_value = data.get("创建订单用户量")
    deal_value = data.get("成交用户量")
    data["点击到下单说明"] = f"{click_value if click_value is not None else '-'} -> {order_value if order_value is not None else '-'}"
    data["下单到成交说明"] = f"{order_value if order_value is not None else '-'} -> {deal_value if deal_value is not None else '-'}"
    return data


def parse_crowd_flow(lines: list[str]) -> dict[str, Any]:
    section = slice_between(lines, "人群流向", "购买次数分布")
    if not section:
        return {}

    text = "\n".join(section)
    result: dict[str, Any] = {}

    compare_converted = re.search(r"对比日期-本筛选日期被转化购买商品用户\s+([0-9,]+)", text)
    total_buyers_rate = re.search(r"占总购买商品用户\s+([0-9.]+)%", text)
    compare_lost = re.search(r"对比日期-本筛选日期购买流失用户\s+([0-9,]+)", text)
    compare_group = re.search(
        r"对比日期\s+商品点击未购买用户\s+([0-9,]+)\s+>\s+对比日期\s+购买1单用户\s+([0-9,]+)\s+>\s+对比日期\s+购买2单及以上用户\s+([0-9,]+)",
        text,
    )
    current_group = re.search(
        r"([0-9,]+)\s+本筛选日期\s+商品未点击用户\s+([0-9,]+)\s+本筛选日期\s+商品点击未购买用户\s+([0-9,]+)\s+本筛选日期\s+购买1单用户\s+([0-9,]+)\s+本筛选日期\s+购买2单及以上用户",
        text,
    )

    if compare_converted:
        result["对比日期_本筛选日期被转化购买商品用户"] = parse_number(compare_converted.group(1))
    if total_buyers_rate:
        result["占总购买商品用户"] = parse_number(total_buyers_rate.group(1))
    if compare_lost:
        result["对比日期_本筛选日期购买流失用户"] = parse_number(compare_lost.group(1))
    if compare_group:
        result["对比日期"] = {
            "商品点击未购买用户": parse_number(compare_group.group(1)),
            "购买1单用户": parse_number(compare_group.group(2)),
            "购买2单及以上用户": parse_number(compare_group.group(3)),
        }
    if current_group:
        result["本筛选日期"] = {
            "商品未点击用户": parse_number(current_group.group(1)),
            "商品点击未购买用户": parse_number(current_group.group(2)),
            "购买1单用户": parse_number(current_group.group(3)),
            "购买2单及以上用户": parse_number(current_group.group(4)),
        }
    return result


def parse_crowd_profile(lines: list[str]) -> dict[str, Any]:
    text = joined_text(lines)
    result: dict[str, Any] = {}

    non_fan = re.search(r"非粉丝\s+占比([0-9.]+)%", text)
    if non_fan:
        result["非粉丝占比"] = parse_number(non_fan.group(1))

    active_match = re.search(r"买家活跃时间\s+([0-9-]+时)\s+占比([0-9.]+)%", text)
    if active_match:
        result["买家活跃时间"] = {
            "时段": active_match.group(1),
            "占比": parse_number(active_match.group(2)),
        }

    for label in ["性别", "年龄", "省份"]:
        pair = extract_pair_after_label(lines, label)
        if pair:
            result[label] = pair
    return result


def parse_business_context(lines: list[str], top_products: list[dict[str, Any]], core_metrics: dict[str, Any]) -> dict[str, Any]:
    text = joined_text(lines)
    category_match = re.search(
        r"买家全网购买品类偏好VS商家售卖品类\s+排名\s+买家全网购买品类偏好\s+商家售卖品类\s+([^\n]+)\s+([^\n]+)",
        text,
    )
    category_preference = category_match.group(1) if category_match else ""
    seller_category = category_match.group(2) if category_match else ""

    return {
        "category_preference": category_preference,
        "seller_category": seller_category,
        "product_theme": infer_product_theme(top_products, core_metrics),
        "price_band_hint": build_price_band_hint(top_products, core_metrics),
    }


def parse_top_cities(lines: list[str]) -> list[dict[str, Any]]:
    end = find_line(lines, "偏好商品Top100")
    if end == -1:
        return []

    city_indices = [index for index, line in enumerate(lines[:end]) if line == "城市"]
    if not city_indices:
        return []
    start = city_indices[-1] + 1
    section = lines[start:end]

    result: list[dict[str, Any]] = []
    pending_city = ""
    for line in section:
        if line in {"省份", "地域分布"}:
            continue
        if re.fullmatch(r"\d+", line):
            continue

        match = re.fullmatch(r"([0-9.]+)%/([0-9,]+)人", line)
        if match and pending_city:
            result.append(
                {
                    "city": pending_city,
                    "rate": parse_number(match.group(1)),
                    "buyers": parse_number(match.group(2)),
                }
            )
            pending_city = ""
            continue

        pending_city = line

    return result


def parse_top_products(lines: list[str]) -> list[dict[str, Any]]:
    start = find_line(lines, "偏好商品Top100")
    if start == -1:
        return []

    section = lines[start + 1 :]
    stop_labels = {"共 100 条", "页码", "小二"}
    header_labels = {
        "排名",
        "商品名称",
        "成交人数",
        "粉丝占比",
        "女性占比",
        "男性占比",
        "客单价",
        "笔单价",
        "操作",
        "跳至",
        "页",
        "10 条/页",
        "详情",
        "•••",
    }

    result: list[dict[str, Any]] = []
    index = 0
    while index < len(section):
        line = section[index]
        if line in stop_labels:
            break
        if line in header_labels or re.fullmatch(r"\d+", line):
            index += 1
            continue
        if line.startswith("￥"):
            index += 1
            continue
        if index + 1 >= len(section) or not section[index + 1].startswith("￥"):
            index += 1
            continue

        name = clean_product_name(line)
        price = parse_number(section[index + 1])
        value_tokens: list[str] = []
        cursor = index + 2
        while cursor < len(section):
            token = section[cursor]
            if token in stop_labels:
                break
            if token == "详情":
                cursor += 1
                break
            if token in header_labels or re.fullmatch(r"\d+", token):
                cursor += 1
                continue
            value_tokens.append(token)
            if len(value_tokens) >= 6:
                cursor += 1
                break
            cursor += 1

        if len(value_tokens) >= 6:
            result.append(
                {
                    "name": name,
                    "price": price,
                    "buyers": parse_number(value_tokens[0]),
                    "fans_rate": parse_number(value_tokens[1]),
                    "female_rate": parse_number(value_tokens[2]),
                    "male_rate": parse_number(value_tokens[3]),
                    "customer_price": parse_number(value_tokens[4]),
                    "unit_price": parse_number(value_tokens[5]),
                }
            )

        index = cursor

    return result


def parse_profile(raw_text: str) -> dict[str, Any]:
    lines = normalize_lines(raw_text)
    text = joined_text(lines)

    page_updated_match = re.search(r"整体数据更新时间:\s*(\d{4}年\d{2}月\d{2}日)", text)
    stat_range_match = re.search(r"统计时间\s+(\d{4}-\d{2}-\d{2}~\d{4}-\d{2}-\d{2})", text)
    compare_range_match = re.search(r"对比时间\s+(\d{4}-\d{2}-\d{2}~\d{4}-\d{2}-\d{2})", text)

    core_metrics = parse_core_metrics(lines)
    top_products = parse_top_products(lines)

    profile_name = build_profile_path().stem
    captured_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    stat_range = stat_range_match.group(1) if stat_range_match else ""

    return {
        "profile_name": profile_name,
        "source_page": SOURCE_PAGE,
        "captured_at": captured_at,
        "page_updated_at": parse_iso_date(page_updated_match.group(1) if page_updated_match else ""),
        "selected_segment": "达人分销",
        "selected_path_source": infer_selected_path_source(core_metrics),
        "stat_range": stat_range,
        "compare_range": compare_range_match.group(1) if compare_range_match else "",
        "cycle": parse_range_days(stat_range),
        "business_context": parse_business_context(lines, top_products, core_metrics),
        "core_metrics": core_metrics,
        "user_path_analysis": parse_user_path_analysis(lines, core_metrics),
        "crowd_flow": parse_crowd_flow(lines),
        "crowd_profile": parse_crowd_profile(lines),
        "top_cities": parse_top_cities(lines),
        "top_products": top_products,
    }


def capture_current_buyer_profile(
    output_path: Path | None = None,
    save_raw_text: bool = True,
) -> dict[str, Any]:
    raw_text, window_title, process_name = capture_document_text()
    profile = parse_profile(raw_text)

    profile_path = Path(output_path).resolve() if output_path else build_profile_path().resolve()
    raw_text_path = build_raw_text_path(profile_path).resolve()

    profile["profile_name"] = profile_path.stem
    profile["capture_window"] = {
        "browser": process_name,
        "title": window_title,
    }

    profile_path.parent.mkdir(parents=True, exist_ok=True)
    profile_path.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")

    if save_raw_text:
        raw_text_path.parent.mkdir(parents=True, exist_ok=True)
        raw_text_path.write_text(raw_text, encoding="utf-8")

    return {
        "profile": profile,
        "buyer_profile_path": str(profile_path),
        "raw_text_path": str(raw_text_path) if save_raw_text else "",
        "window_title": window_title,
        "browser": process_name,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Capture the current buyer analysis page from Chrome/Edge.")
    parser.add_argument("--output", default="", help="Path to save the buyer profile JSON.")
    parser.add_argument("--skip-raw-text", action="store_true", help="Do not save the raw UI text dump.")
    args = parser.parse_args()

    result = capture_current_buyer_profile(
        output_path=Path(args.output).resolve() if args.output else None,
        save_raw_text=not args.skip_raw_text,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
