# ks_package

`ks_package` 是一个用于快手小店达人数据抓取、整理导出和网页报告展示的本地工具集。

当前仓库已经做过公开前清理，不包含真实账号 Cookie、API Key、达人数据、买家画像和导出结果。敏感配置请在本地自行补充。

## 主要功能

- 按 `promoter_ids.txt` 中的达人 ID 抓取达人信息
- 读取本地账号 Cookie，发起登录态请求
- 导出 Excel 结果
- 生成本地网页报告并在浏览器中查看
- 支持接入 AI 做达人分析和买家匹配

## 目录说明

- `package/`: Python 主程序
- `web_report_daren_match/`: 网页报告前端文件
- `start_launcher.bat`: 启动桌面/本地启动器
- `start_web_report.bat`: 启动网页报告服务
- `ai_config.example.json`: AI 配置示例
- `users.example.json`: 登录账号配置示例
- `promoter_ids.example.txt`: 达人 ID 列表示例

## 本地准备

1. 安装 Python。
2. 在项目根目录准备以下本地文件：

```text
ai_config.json
users.json
promoter_ids.txt
```

3. 可直接参考示例文件复制填写：

```text
ai_config.example.json -> ai_config.json
users.example.json -> users.json
promoter_ids.example.txt -> promoter_ids.txt
```

## 配置说明

### `users.json`

用于保存本地账号信息和 Cookie，结构示例见 `users.example.json`。

### `promoter_ids.txt`

每行一个达人 ID，例如：

```text
123456789
987654321
```

### `ai_config.json`

用于 AI 分析功能，字段示例见 `ai_config.example.json`。

如果不需要 AI，可以把：

```json
{
  "enabled": false
}
```

或直接留空 key。

## 启动方式

### 1. 启动启动器

```bat
start_launcher.bat
```

### 2. 启动网页报告

```bat
start_web_report.bat
```

### 3. 直接运行主程序

```powershell
python -m package
```

## 注意事项

- 仓库默认忽略了 `users.json`、`ai_config.json`、`promoter_ids.txt`、导出结果和抓包文件。
- 不要把真实 Cookie、账号信息或 API Key 提交到公开仓库。
- 当前代码里部分中文文本存在历史编码问题，如需对外长期维护，后续可以再统一整理编码和文案。

## 公开仓库建议

如果后续继续公开维护，建议补充：

- `requirements.txt`
- 更明确的依赖安装说明
- 示例数据或截图
- 主要模块的调用流程说明
