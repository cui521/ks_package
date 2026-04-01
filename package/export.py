import os, glob, time
from openpyxl.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side, numbers
from openpyxl.packaging.core import DocumentProperties
from openpyxl.utils import get_column_letter

from .cell import CellItem
from .env import path_root
from .utility import get_value_by_path, read_dict

# styles
font_title = Font(name="Microsoft YaHei", size=12, bold=True, color="000000")
font_content = Font(name="Microsoft YaHei", size=12, bold=False, color="000000")
border_0 = Border(left=Side(style='thin'), right=Side(style='thin'), top=Side(style='thin'), bottom=Side(style='thin'))
fill_0 = PatternFill(start_color="E8F0FE", end_color="E8F0FE", fill_type="solid")
alignment_center = Alignment(horizontal="center", vertical="center")

def export_xlsx_v1():
    json_files = glob.glob(f"{path_root}\\promoters\\*.json")
    if len(json_files) == 0:
        return

    export_dir = f"{path_root}\\export"
    month = time.localtime().tm_mon
    day = time.localtime().tm_mday
    prefix = f"{month}.{day}-"
    next_index = 1

    if os.path.exists(export_dir):
        for name in os.listdir(export_dir):
            stem, ext = os.path.splitext(name)
            if ext.lower() != ".xlsx":
                continue
            if stem.startswith(prefix) is not True:
                continue

            suffix = stem[len(prefix):]
            if suffix.isdigit():
                next_index = max(next_index, int(suffix) + 1)

    export_date = time.strftime("%Y-%m-%d %H:%M:%S",time.localtime())
    export_path = f"{export_dir}\\{prefix}{next_index}.xlsx"
    wb = Workbook()

    properties = wb.properties # type: DocumentProperties
    properties.title = "快手快分销"
    properties.subject = "加入快手电商，让生活再好一点"
    properties.description = f"创建时间: {export_date}"
    properties.creator = "@regex_export_v3"

    sheet = wb.active # type: Worksheet
    items = [
        CellItem("达人", 30, ["达人信息", "姓名"], numbers.FORMAT_TEXT), 
        CellItem("快手ID", 20, ["达人信息", "快手ID"], numbers.FORMAT_TEXT), 
        CellItem("数据更新于", 15, ["达人信息", "数据更新于"], numbers.FORMAT_DATE_YYYYMMDD2),
        CellItem("粉丝数", 15, ["概况", "粉丝数"], numbers.FORMAT_TEXT), 
        CellItem("推广商品数", 15, ["概况", "推广商品数"], numbers.FORMAT_TEXT),
        CellItem("合作店铺数", 15, ["概况", "合作店铺数"], numbers.FORMAT_NUMBER),
        CellItem("总销售额", 15, ["概况", "总销售额"], numbers.FORMAT_TEXT),
        CellItem("带货直播次数", 15, ["概况", "带货直播次数"], numbers.FORMAT_NUMBER),
        CellItem("场均销售额", 15, ["概况", "场均销售额"], numbers.FORMAT_TEXT),
        CellItem("进入直播间人数", 15, ["概况", "进入直播间人数"], numbers.FORMAT_TEXT),
        CellItem("直播GPM", 15, ["概况", "直播GPM"], numbers.FORMAT_TEXT),
        CellItem("带货视频数量", 15, ["概况", "带货视频数量"], numbers.FORMAT_NUMBER),
        CellItem("带货视频播放量", 15, ["概况", "带货视频播放量"], numbers.FORMAT_TEXT),
        CellItem("带货短视频销售额", 20, ["概况", "带货短视频销售额"], numbers.FORMAT_TEXT),
        CellItem("单视频平均观看人数", 20, ["概况", "单视频平均销售额"], numbers.FORMAT_TEXT),
        CellItem("视频GPM", 10, ["概况", "视频GPM"], numbers.FORMAT_TEXT),
        CellItem("商品匹配度", 15, ["达人匹配度", "商品匹配度"], numbers.FORMAT_NUMBER),
        CellItem("粉丝匹配度", 15, ["达人匹配度", "粉丝匹配度"], numbers.FORMAT_NUMBER),
        CellItem("历史带货匹配", 15, ["达人匹配度", "历史带货匹配"], numbers.FORMAT_NUMBER),
        CellItem("总销售额", 15, ["带货分析_近30天", "总销售额"], numbers.FORMAT_TEXT),
        CellItem("推广商品数量", 15, ["带货分析_近30天", "推广商品数量"], numbers.FORMAT_NUMBER),
        CellItem("合作店铺数量", 15, ["带货分析_近30天", "合作店铺数量"], numbers.FORMAT_NUMBER),
        CellItem("平均客单价", 15, ["带货分析_近30天", "平均客单价"], numbers.FORMAT_NUMBER),
        CellItem("场均观看人数", 15, ["带货分析_近30天", "场均观看人数"], numbers.FORMAT_NUMBER),
        CellItem("场均销售额", 15, ["带货分析_近30天", "场均销售额"], numbers.FORMAT_TEXT),
        CellItem("支付GMV(近3个月)", 20, ["推广效果_近3个月", "支付GMV总和"], numbers.FORMAT_TEXT),
        CellItem("支付GMV(历史总计)", 20, ["推广效果_GMV历史", "历史总GMV"], numbers.FORMAT_TEXT)
    ] # type: list[CellItem]

    for i, cell_item in enumerate(items):
        sheet.column_dimensions[get_column_letter(i+1)].width = cell_item.width
        cell = sheet.cell(row=1, column=i+1, value=cell_item.title)
        cell.data_type = "s"
        cell.number_format = numbers.FORMAT_TEXT
        cell.font = font_title
        cell.border = border_0
        cell.alignment = alignment_center

    sheet.freeze_panes = "A2"

    for i, json_files in enumerate(json_files):
        cur_row_index = sheet.max_row+1
        for j, cell_item in enumerate(items):
            data = read_dict(json_files)
            value = get_value_by_path(data, cell_item.path)

            if cell_item.number_format == numbers.FORMAT_NUMBER and isinstance(value, int) or isinstance(value, float):
                cell = sheet.cell(row=cur_row_index, column=j+1, value=value)   
                cell.data_type = "n"
            else:
                cell = sheet.cell(row=cur_row_index, column=j+1, value=str(value))
                cell.data_type = "s"

            cell.number_format = cell_item.number_format
            cell.font = cell_item.font
            cell.border = cell_item.border
            cell.alignment = cell_item.alignment_center
            if i%2==0:
                cell.fill = cell_item.fill

    dirname = os.path.dirname(export_path)
    if not os.path.exists(dirname):      
        os.makedirs(dirname)

    wb.save(export_path)
    print(f"保存文件: {export_path}")

