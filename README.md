# weather_push
通过方糖（ServerChan）自动推送和风天气到微信

## 准备工作
- Python 3.8+
- 环境变量（运行前先在终端导出）
  - `SERVERCHAN_KEY`：你的方糖发送密钥（例如 `SCTxxxxxxxxxx`）
  - `HEFENG_KID`：凭据 kid，用于 JWT Header（若只设置了 `HEFENG_KEY` 也会作为 kid 读取）
  - `HEFENG_PROJECT_ID`：项目 ID（JWT 的 sub）
  - `HEFENG_PRIVATE_KEY` 或 `HEFENG_PRIVATE_KEY_PATH`：用于签发 JWT 的私钥（PEM，Ed25519）
  - `HEFENG_HOST`：可选，自定义和风 API Host（默认自动判断）
  - `HEFENG_KEY`：API Key（当不使用 JWT 时走 `devapi.qweather.com`），或专属域名（如 `xxx.qweatherapi.com`）
- 默认城市：集美（24.5729,118.0973）、浦城（27.9236,118.5395）。可通过命令修改或直接编辑 `cities.json`（推荐使用经纬度）。
- 注意：经纬度顺序为 `经度,纬度`（lon,lat）。

## 安装依赖
需要 PyJWT（已包含在 `.venv`），EdDSA 需要 `cryptography`。

## 使用
```bash
# 运行推送（默认 3 天预报）
export SERVERCHAN_KEY=SCTxxxx
export HEFENG_KID=your_kid   # 或 export HEFENG_KEY=your_kid
export HEFENG_PROJECT_ID=your_project_id
export HEFENG_PRIVATE_KEY_PATH=/path/to/your/private_key.pem  # 未设置时会尝试读取仓库根目录的 ed25519-private.pem
python weather_push.py
python weather_push.py --dry-run

# 只打印内容，不发送
python weather_push.py --dry-run

# 指定城市并覆盖配置（支持经纬度或 ID，可选名称）
python weather_push.py --cities 118.0973,24.5729 118.5395,27.9236 --days 3
python weather_push.py --cities 118.0973,24.5729:集美 118.5395,27.9236:浦城 --days 3
```

推送内容采用 Markdown 适配微信，标题示例：`每日天气播报 2024-05-01`。每个城市包含：
- 实况（weather/now）：天气、气温、体感、湿度、风力/风速、能见度、气压等
- 空气质量（air/now）：AQI、等级、污染物
- 预报（weather/3d）：按日期表格展示 3 天预报（含风、降水、UV、日出日落等）
- JWT 鉴权：使用 `HEFENG_KID`、`HEFENG_PROJECT_ID` 与 Ed25519 私钥签 EdDSA JWT（有效期 10 分钟，iat 提前 30 秒），请求通过 `Authorization: Bearer <token>` 发送，无需再传 `key` 参数。

## 定时任务（每天早上 6 点）
使用 crontab：
```bash
crontab -e
# 添加一行，注意替换路径为你的仓库路径
0 6 * * * SERVERCHAN_KEY=SCTxxxx HEFENG_KID=your_kid HEFENG_PROJECT_ID=your_project_id HEFENG_PRIVATE_KEY_PATH=/path/to/your/private_key.pem python /home/you/code/weather_push/weather_push.py >> /home/you/code/weather_push/weather.log 2>&1
```

## 城市列表
- 手动维护 `cities.json`，格式示例（包含经纬度 location 与名称，可选 id）：
```json
{
  "cities": [
    {
      "location": "118.0973,24.5729",
      "name": "集美"
    },
    {
      "location": "118.5395,27.9236",
      "name": "浦城"
    }
  ]
}
```
- 如果查询报错，请参考 `cityList.csv` 或和风 Geo API（location lookup）确认经纬度或 ID，并在 `cities.json` 中填写对应关系。
