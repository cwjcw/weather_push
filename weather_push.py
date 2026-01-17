#!/usr/bin/env python3
"""
Fetch 3-day HeFeng weather and push to ServerChan (方糖酱).
Environment:
- SERVERCHAN_KEY: ServerChan Turbo send key (e.g. SCTxxxxxxx)
- HEFENG_KID: JWT key id for HeFeng API (falls back to HEFENG_KEY if unset)
- HEFENG_KEY: API key (used as `key` query param when JWT is unavailable). If it looks
  like a host (contains qweatherapi.com), it will be treated as base host.
- HEFENG_PRIVATE_KEY_PATH: Path to private key PEM used to sign JWT (default: ed25519-private.pem)
- HEFENG_PRIVATE_KEY: Inline PEM string (optional)
- HEFENG_PROJECT_ID: Project ID used as JWT `sub`
Optional:
- HEFENG_HOST: Override base host (default: api.qweather.com; devapi.qweather.com for key mode)
"""
import argparse
import datetime as dt
import gzip
import json
import os
import sys
import time
import typing as t
import urllib.error
import urllib.parse
import urllib.request

import jwt


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CITIES_FILE = os.path.join(BASE_DIR, "cities.json")
DEFAULT_DAYS = 3
WEATHER_PATH = "/v7/weather/3d"
NOW_PATH = "/v7/weather/now"
AIR_PATH = "/v7/air/now"


def load_cities(path: str) -> t.List[dict]:
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("cities", [])


def parse_cli_cities(raw_values: t.List[str]) -> t.List[dict]:
    cities: t.List[dict] = []
    for raw in raw_values:
        if ":" in raw:
            location, name = raw.split(":", 1)
        else:
            location, name = raw, raw
        cities.append({"location": location.strip(), "name": name.strip()})
    return cities


def detect_base_url() -> t.Tuple[str, t.Optional[str]]:
    """Return (base_url, api_key_if_needed)."""
    env_key = os.getenv("HEFENG_KEY", "").strip()
    env_host = os.getenv("HEFENG_HOST", "").strip()

    api_key: t.Optional[str] = None
    host = ""

    # If HEFENG_KEY looks like a host, treat it as such.
    if env_host:
        host = env_host
    elif "qweatherapi.com" in env_key or env_key.startswith("http"):
        host = env_key
    else:
        api_key = env_key or None

    if not host:
        # devapi supports key query param; api uses JWT header.
        host = "https://api.qweather.com" if not api_key else "https://devapi.qweather.com"

    if not host.startswith("http"):
        host = "https://" + host

    return host.rstrip("/"), api_key


def load_private_key() -> t.Tuple[t.Optional[str], t.Optional[str]]:
    inline = os.getenv("HEFENG_PRIVATE_KEY")
    if inline:
        return inline, "inline"

    path = os.getenv("HEFENG_PRIVATE_KEY_PATH") or "ed25519-private.pem"
    if not os.path.exists(path):
        return None, None
    with open(path, "r", encoding="utf-8") as f:
        return f.read(), path


def guess_algorithm(key_text: str, source: t.Optional[str]) -> str:
    first_line = key_text.strip().splitlines()[0] if key_text else ""
    lower_source = (source or "").lower()

    if "BEGIN RSA" in first_line:
        return "RS256"
    if "BEGIN EC" in first_line:
        return "ES256"
    if "ed25519" in lower_source or "BEGIN OPENSSH PRIVATE KEY" in first_line:
        return "EdDSA"
    if "BEGIN PRIVATE KEY" in first_line:
        # Ambiguous PKCS8; default to EdDSA when filename hints, otherwise RS256.
        return "EdDSA" if "ed25519" in lower_source else "RS256"
    return "HS256"


def build_jwt_token(kid: str, sub: str, private_key: str, alg: str) -> str:
    now = int(time.time())
    payload = {
        "sub": sub,
        # 提前 30 秒避免时钟漂移
        "iat": now - 30,
        "exp": now + 600,
    }
    headers = {"kid": kid}
    try:
        return jwt.encode(payload, private_key, algorithm=alg, headers=headers)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            f"Failed to sign JWT with alg={alg}. Check key type or install cryptography for {alg} support."
        ) from exc


def http_get(url: str, headers: t.Optional[dict] = None, params: t.Optional[dict] = None) -> dict:
    query = urllib.parse.urlencode(params or {})
    full_url = f"{url}?{query}" if query else url
    req = urllib.request.Request(full_url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=15) as resp:
        content = resp.read()
        encoding = resp.headers.get("Content-Encoding", "")
    if encoding and "gzip" in encoding:
        try:
            content = gzip.decompress(content)
        except Exception:
            pass
    return json.loads(content.decode("utf-8"))


def fetch_forecast(
    base_url: str, token: t.Optional[str], api_key: t.Optional[str], location: str, days: int
) -> dict:
    headers = {}
    params = {"location": location, "lang": "zh", "unit": "m"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if api_key and not token:
        params["key"] = api_key
    params["days"] = days
    url = base_url + WEATHER_PATH
    return http_get(url, headers=headers, params=params)


def fetch_now(base_url: str, token: t.Optional[str], api_key: t.Optional[str], location: str) -> dict:
    headers = {}
    params = {"location": location, "lang": "zh", "unit": "m"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if api_key and not token:
        params["key"] = api_key
    url = base_url + NOW_PATH
    return http_get(url, headers=headers, params=params)


def fetch_air(base_url: str, token: t.Optional[str], api_key: t.Optional[str], location: str) -> dict:
    headers = {}
    params = {"location": location, "lang": "zh"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if api_key and not token:
        params["key"] = api_key
    url = base_url + AIR_PATH
    return http_get(url, headers=headers, params=params)


def format_now(now_data: dict) -> str:
    if not now_data or now_data.get("code") not in ("200", 200):
        return f"实况获取失败：{now_data}"
    now = now_data.get("now", {})
    text = now.get("text", "")
    temp = now.get("temp", "?")
    feels = now.get("feelsLike")
    humidity = now.get("humidity")
    wind = now.get("windDir", "")
    wind_scale = now.get("windScale", "")
    wind_speed = now.get("windSpeed")
    precip = now.get("precip")
    vis = now.get("vis")
    pressure = now.get("pressure")
    pieces = [f"{text} {temp}℃"]
    if feels:
        pieces.append(f"体感 {feels}℃")
    if humidity:
        pieces.append(f"湿度 {humidity}%")
    if wind or wind_scale or wind_speed:
        wind_part = f"{wind} {wind_scale}级".strip()
        if wind_speed:
            wind_part = (wind_part + f" {wind_speed}km/h").strip()
        pieces.append(wind_part)
    if precip is not None:
        pieces.append(f"降水 {precip}mm")
    if vis:
        pieces.append(f"能见度 {vis}km")
    if pressure:
        pieces.append(f"气压 {pressure}hPa")
    return "实况：" + "，".join(pieces)


def format_air(air_data: dict) -> str:
    if not air_data or air_data.get("code") not in ("200", 200):
        return f"空气获取失败：{air_data}"
    now = air_data.get("now", {})
    aqi = now.get("aqi")
    category = now.get("category", "")
    pm2p5 = now.get("pm2p5")
    pm10 = now.get("pm10")
    no2 = now.get("no2")
    so2 = now.get("so2")
    o3 = now.get("o3")
    co = now.get("co")
    pieces = []
    if aqi:
        pieces.append(f"AQI {aqi}")
    if category:
        pieces.append(f"{category}")
    fine = []
    if pm2p5:
        fine.append(f"PM2.5 {pm2p5}")
    if pm10:
        fine.append(f"PM10 {pm10}")
    if o3:
        fine.append(f"O3 {o3}")
    if no2:
        fine.append(f"NO2 {no2}")
    if so2:
        fine.append(f"SO2 {so2}")
    if co:
        fine.append(f"CO {co}")
    if fine:
        pieces.append(" / ".join(fine))
    return "空气：" + "，".join(pieces)


def air_notes() -> str:
    headers = [
        "AQI数值",
        "空气质量级别",
        "PM2.5",
        "PM10",
        "O3",
        "SO2",
        "NO2",
        "CO",
    ]
    rows = [
        ["0 - 50", "优", "0 - 35", "0 - 50", "0 - 100", "0 - 50", "0 - 40", "0 - 2"],
        ["51 - 100", "良", "35 - 75", "50 - 150", "100 - 160", "50 - 150", "40 - 80", "2 - 4"],
        ["101 - 150", "轻度污染", "75 - 115", "150 - 250", "160 - 215", "150 - 475", "80 - 180", "4 - 14"],
        ["151 - 200", "中度污染", "115 - 150", "250 - 350", "215 - 265", "475 - 800", "180 - 280", "14 - 24"],
        ["201 - 300", "重度污染", "150 - 250", "350 - 420", "265 - 800", "800 - 1600", "280 - 565", "24 - 36"],
        ["301 - 500", "严重污染", "250 - 500", "420 - 600", "800+*", "1600 - 2620", "565 - 940", "36 - 48"],
    ]
    lines = ["| " + " | ".join(headers) + " |"]
    lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    lines.append("注：O3 800+* 为超出表格上限的表示方式。")
    lines.append("指标说明：PM2.5/PM10 为可吸入颗粒物；NO2 二氧化氮；SO2 二氧化硫；CO 一氧化碳；O3 臭氧。")
    return "\n".join(lines)


def format_date_with_weekday(date_str: str) -> str:
    try:
        d = dt.datetime.strptime(date_str, "%Y-%m-%d")
        weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
        return f"{d.strftime('%m-%d')} {weekdays[d.weekday()]}"
    except Exception:
        return date_str

def format_forecast_table(data: dict, days: int) -> str:
    if not data or data.get("code") not in ("200", 200):
        return f"预报获取失败：{data}"

    daily = data.get("daily", [])[:days]
    dates = [format_date_with_weekday(item.get("fxDate", "?")) for item in daily]
    headers = ["项目"] + dates
    rows: list[tuple[str, list[str]]] = []

    def row(label: str, values: list[str]) -> None:
        rows.append((label, values))

    row("天气", [f"{d.get('textDay','')} / {d.get('textNight','')}" for d in daily])
    row("温度", [f"{d.get('tempMin','?')}℃~{d.get('tempMax','?')}℃" for d in daily])
    row(
        "风",
        [
            " ".join(
                p
                for p in [
                    d.get("windDirDay", ""),
                    f"{d.get('windScaleDay','')}级".strip() if d.get("windScaleDay") else "",
                    f"{d.get('windSpeedDay')}km/h" if d.get("windSpeedDay") else "",
                ]
                if p
            )
            for d in daily
        ],
    )
    row("降水", [f"{d.get('precip','?')}mm" for d in daily])
    row("湿度", [f"{d.get('humidity','?')}%" for d in daily])
    row("UV", [str(d.get("uvIndex", "?")) for d in daily])
    row("能见度", [f"{d.get('vis','?')}km" for d in daily])
    row("气压", [f"{d.get('pressure','?')}hPa" for d in daily])
    row("日出/日落", [f"{d.get('sunrise','?')} / {d.get('sunset','?')}" for d in daily])

    lines = ["| " + " | ".join(headers) + " |"]
    lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
    for label, values in rows:
        lines.append("| " + " | ".join([label] + values) + " |")
    return "\n".join(lines)
    daily = data.get("daily", [])[:days]
    for item in daily:
        date = format_date_with_weekday(item.get("fxDate", "?"))
        text_day = item.get("textDay", "")
        text_night = item.get("textNight", "")
        temp_max = item.get("tempMax", "?")
        temp_min = item.get("tempMin", "?")
        wind = item.get("windDirDay", "")
        scale = item.get("windScaleDay", "")
        wind_speed = item.get("windSpeedDay")
        precip = item.get("precip")
        humidity = item.get("humidity")
        uv = item.get("uvIndex")
        sunrise = item.get("sunrise")
        sunset = item.get("sunset")
        vis = item.get("vis")
        pressure = item.get("pressure")

        parts = [
            f"{text_day} / {text_night}",
            f"{temp_min}℃~{temp_max}℃",
        ]
        if wind or scale or wind_speed:
            wind_part = f"{wind} {scale}级".strip()
            if wind_speed:
                wind_part = (wind_part + f" {wind_speed}km/h").strip()
            parts.append(wind_part)
        if precip is not None:
            parts.append(f"降水 {precip}mm")
        if humidity:
            parts.append(f"湿度 {humidity}%")
        if uv:
            parts.append(f"UV {uv}")
        if vis:
            parts.append(f"能见度 {vis}km")
        if pressure:
            parts.append(f"气压 {pressure}hPa")
        if sunrise or sunset:
            parts.append(f"日出 {sunrise or '?'} / 日落 {sunset or '?'}")

        lines.append(f"- {date}：{'，'.join(parts)}")
    return lines


def push_serverchan(title: str, content: str) -> None:
    key = os.getenv("SERVERCHAN_KEY")
    if not key:
        raise RuntimeError("SERVERCHAN_KEY 未设置，无法推送到方糖。")

    payload = urllib.parse.urlencode({"title": title, "desp": content}).encode()
    url = f"https://sctapi.ftqq.com/{key}.send"
    req = urllib.request.Request(url, data=payload, method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    with urllib.request.urlopen(req, timeout=15) as resp:
        resp_data = resp.read()
    result = json.loads(resp_data.decode("utf-8"))
    if result.get("data", {}).get("errno", 0) != 0 and result.get("code") not in (0, 200):
        raise RuntimeError(f"方糖推送失败：{result}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Push 3-day HeFeng forecast to ServerChan.")
    parser.add_argument("--cities", nargs="*", help="location or location:name (default read from cities.json)")
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS, help="forecast days (1-7)")
    parser.add_argument("--dry-run", action="store_true", help="print only, do not push")
    args = parser.parse_args()

    days = max(1, min(args.days, 7))
    cities = parse_cli_cities(args.cities) if args.cities else load_cities(CITIES_FILE)
    if not cities:
        print("未找到城市配置，请使用 --cities 传入或编辑 cities.json")
        return 1

    base_url, api_key = detect_base_url()
    kid = os.getenv("HEFENG_KID") or os.getenv("HEFENG_KEY") or ""
    project_id = os.getenv("HEFENG_PROJECT_ID", "").strip()
    private_key, source = load_private_key()
    token = None
    alg = None

    if private_key and kid and project_id:
        alg = guess_algorithm(private_key, source)
        token = build_jwt_token(kid, project_id, private_key, alg)
    elif not api_key:
        print("缺少 HEFENG_KEY 或私钥/kid/project_id，无法鉴权。")
        return 1

    sections: list[str] = []
    for city in cities:
        name = city.get("name") or city.get("location")
        location = city.get("location") or city.get("id") or ""
        if not location:
            sections.append(f"### {name}\n缺少 location/id\n")
            continue
        try:
            now_data = fetch_now(base_url, token, api_key, location)
            air_data = fetch_air(base_url, token, api_key, location)
            forecast_data = fetch_forecast(base_url, token, api_key, location, days)
            block_lines: list[str] = [f"### {name}"]
            block_lines.append(f"- {format_now(now_data)}")
            block_lines.append(f"- {format_air(air_data)}")
            block_lines.append("预报：")
            block_lines.append("")
            block_lines.append(format_forecast_table(forecast_data, days))
            sections.append("\n".join(block_lines))
        except urllib.error.HTTPError as exc:
            raw = exc.read() if exc.fp else b""
            body = ""
            if raw.startswith(b"\x1f\x8b"):
                try:
                    body = gzip.decompress(raw).decode("utf-8", errors="ignore")
                except Exception:
                    body = raw[:512].decode("utf-8", errors="ignore")
            else:
                body = raw.decode("utf-8", errors="ignore")
            sections.append(f"### {name}\nHTTP {exc.code}: {exc.reason}\n{body}\n")
        except Exception as exc:  # noqa: BLE001
            sections.append(f"### {name}\n获取失败：{exc}\n")

    date_str = dt.datetime.now().strftime("%Y-%m-%d")
    title = f"未来{days}天天气播报 {date_str}"
    content = "> " + air_notes().replace("\n", "\n> ") + "\n\n" + "\n".join(sections)

    print(title)
    print(content)
    if args.dry_run:
        return 0

    try:
        push_serverchan(title, content)
    except Exception as exc:  # noqa: BLE001
        print(f"推送失败：{exc}")
        return 1

    print("推送完成。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
