from openpyxl.styles import Font, Alignment, PatternFill, Border, Side, numbers

class CellItem:
    def __init__(self, *args, **kwargs):

        self.title = "N/A"
        self.width = 10
        self.path = []
        self.number_format = numbers.FORMAT_GENERAL
        self.font = Font(name="Microsoft YaHei", size=12, bold=False, color="000000")
        self.alignment_center = Alignment(horizontal="center", vertical="center")
        self.border = Border(left=Side(style='thin'), right=Side(style='thin'), top=Side(style='thin'), bottom=Side(style='thin'))
        self.fill = PatternFill(start_color="E8F0FE", end_color="E8F0FE", fill_type="solid")

        if args:
            names = ["title", "width", "path", "number_format", "font", "alignment_center", "border", "fill"]
            for i, arg in enumerate(args):
                setattr(self, names[i], arg)

        if kwargs:
            self.title = kwargs.get("title", self.title)
            self.width = kwargs.get("width", self.width)
            self.path = kwargs.get("path", self.path)
            self.number_format = kwargs.get("number_format", self.number_format)
            self.font = kwargs.get("font", self.font)
            self.alignment_center = kwargs.get("alignment_center", self.alignment_center)
            self.border = kwargs.get("border", self.border)
            self.fill = kwargs.get("fill", self.fill)