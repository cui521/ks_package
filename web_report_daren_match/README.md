# 网页版达人分析

现在这个目录不只是静态展示页，也支持直接输入达人 ID 查询。

启动方式：

```powershell
python -m package.web_app --open-browser
```

打开后可以：

- 输入单个达人 ID 直接查询
- 批量粘贴多行 ID
- 导入 `txt / csv` 文件批量跑
- 自动调用现有抓取流程、AI 分析和买家画像重排

如果只是想刷新当前页面数据，也可以执行：

```powershell
python -m package.build_web_report
```

主要文件：

- `index.html` 页面结构
- `styles.css` 主样式
- `query.css` 查询交互样式
- `app.js` 前端交互逻辑
- `report-data.js` 当前页面默认数据
