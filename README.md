# weather_push
通过方糖（ServerChan）自动推送和风天气到微信

## 准备工作
- Python 3.8+
- 环境变量（运行前先在终端导出）
  - `SERVERCHAN_KEY`：你的方糖发送密钥（例如 `SCTxxxxxxxxxx`）
  - `HEFENG_KID`：凭据 kid，用于 JWT Header（若只设置了 `HEFENG_KEY` 也会作为 kid 读取）
  - `HEFENG_PROJECT_ID`：项目 ID（JWT 的 sub）
  - `HEFENG_PRIVATE_KEY` 或 `HEFENG_PRIVATE_KEY_PATH`：用于签发 JWT 的私钥（PEM，Ed25519）
- 默认城市：集美（24.5729,118.0973）、浦城（27.9236,118.5395）。可通过命令修改或直接编辑 `cities.json`（推荐使用经纬度）。
- 若仅有名称，脚本会尝试调用和风 Geo API 自动补全经纬度/ID 并回写到 `cities.json`。

## 安装依赖
无需额外依赖，使用标准库即可运行。

## 使用
```bash
# 列出当前城市
python weather_push.py list

# 添加 / 删除城市（推荐经纬度）
python weather_push.py add 24.5729,118.0973 集美
python weather_push.py remove 24.5729,118.0973

# 运行推送（默认 3 天预报），未带子命令时默认执行 run
export SERVERCHAN_KEY=SCTxxxx
export HEFENG_KID=your_kid   # 或 export HEFENG_KEY=your_kid
export HEFENG_PROJECT_ID=your_project_id
export HEFENG_PRIVATE_KEY_PATH=/path/to/your/private_key.pem  # 未设置时会尝试读取仓库根目录的 ed25519-private.pem
python weather_push.py           # 或 python weather_push.py run
python weather_push.py --dry-run # 等价于 python weather_push.py run --dry-run

# 只打印内容，不发送
python weather_push.py run --dry-run

# 指定城市并覆盖配置（支持经纬度或 ID，可选名称）
python weather_push.py run --cities 24.5729,118.0973 27.9236,118.5395 --days 3
python weather_push.py run --cities 24.5729,118.0973:集美 27.9236,118.5395:浦城 --days 3
```

推送内容采用 Markdown 适配微信，标题示例：`每日天气播报 2024-05-01`。每个城市包含：
- 实况（weather/now + air/now）：当前温度、体感温度（有返回时）、湿度、天气、风向风力、AQI（含等级/分级）
- 预报（weather/3d）：默认 3 天的最高/最低温、白天/夜间天气、白天风向风力
- AQI 分级参考：0-50 优；51-100 良；101-150 轻度污染；151-200 中度污染；201-300 重度污染；301-500 严重污染
- JWT 鉴权：运行时使用 `HEFENG_KID`、`HEFENG_PROJECT_ID` 与 Ed25519 私钥签 EdDSA JWT（默认有效期 10 分钟，iat 提前 30 秒，无 `nbf`），请求通过 `Authorization: Bearer <token>` 发送，无需再传 `key` 参数。
- 注意：和风 JWT 要求 RS256（RSA）密钥；若使用项目根目录的 `ed25519-private.pem`，请确保它是 RSA 私钥或更换为 RSA 私钥。

## 定时任务（每天早上 6 点）
使用 crontab：
```bash
crontab -e
# 添加一行，注意替换路径为你的仓库路径
0 6 * * * SERVERCHAN_KEY=SCTxxxx HEFENG_KID=your_kid HEFENG_PROJECT_ID=your_project_id HEFENG_PRIVATE_KEY_PATH=/path/to/your/private_key.pem python /home/you/code/weather_push/weather_push.py run >> /home/you/code/weather_push/weather.log 2>&1
```

## 城市列表
- 手动维护 `cities.json`，格式示例（包含经纬度 location 与名称，可选 id）：
```json
{
  "cities": [
    {
      "location": "24.5729,118.0973",
      "name": "集美"
    },
    {
      "location": "27.9236,118.5395",
      "name": "浦城"
    }
  ]
}
```
- 如果查询报错，请参考 `cityList.csv` 或和风 Geo API（location lookup）确认经纬度或 ID，并在 `cities.json` 中填写对应关系。
