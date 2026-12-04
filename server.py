#!/usr/bin/env python3
"""
招投标参数对照工具 — 零依赖本地代理
仅用于转发浏览器请求到智谱 API，API Key 只存在于本机 .env，不进前端源码。
用法：python3 server.py
"""
import http.server
import socketserver
import urllib.request
import urllib.error
import ssl
import time
import json
import os
import sys
import mimetypes
import threading
import collections
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent

# ---- TLS 信任根补充 ----
# 精简版 Windows Server 的根证书库常缺 Let's Encrypt 新根（ISRG Root X2），
# 访问使用 LE 新链的站点（如 tokenfuture.si）会报
# SSL: CERTIFICATE_VERIFY_FAILED / unable to get local issuer certificate。
# 这里在系统默认信任根之上「追加」两张 ISRG 根证书（不覆盖系统原有根），
# 火山（DigiCert Global Root G2）等其它链路完全不受影响。
# 证书来源：letsencrypt.org 官方，SHA256 指纹
#   X1 96:BC:EC:06:26:49:76:F3:74:60:77:9A:CF:28:C5:A7:CF:E8:A3:C0:AA:E1:1A:8F:FC:EE:05:C0:BD:DF:08:C6
#   X2 69:72:9B:8E:15:A8:6E:FC:17:7A:57:AF:B7:17:1D:FC:64:AD:D2:8C:2F:CA:8C:F1:50:7E:34:45:3C:CB:14:70
_ISRG_ROOTS = """-----BEGIN CERTIFICATE-----
MIIFazCCA1OgAwIBAgIRAIIQz7DSQONZRGPgu2OCiwAwDQYJKoZIhvcNAQELBQAw
TzELMAkGA1UEBhMCVVMxKTAnBgNVBAoTIEludGVybmV0IFNlY3VyaXR5IFJlc2Vh
cmNoIEdyb3VwMRUwEwYDVQQDEwxJU1JHIFJvb3QgWDEwHhcNMTUwNjA0MTEwNDM4
WhcNMzUwNjA0MTEwNDM4WjBPMQswCQYDVQQGEwJVUzEpMCcGA1UEChMgSW50ZXJu
ZXQgU2VjdXJpdHkgUmVzZWFyY2ggR3JvdXAxFTATBgNVBAMTDElTUkcgUm9vdCBY
MTCCAiIwDQYJKoZIhvcNAQEBBQADggIPADCCAgoCggIBAK3oJHP0FDfzm54rVygc
h77ct984kIxuPOZXoHj3dcKi/vVqbvYATyjb3miGbESTtrFj/RQSa78f0uoxmyF+
0TM8ukj13Xnfs7j/EvEhmkvBioZxaUpmZmyPfjxwv60pIgbz5MDmgK7iS4+3mX6U
A5/TR5d8mUgjU+g4rk8Kb4Mu0UlXjIB0ttov0DiNewNwIRt18jA8+o+u3dpjq+sW
T8KOEUt+zwvo/7V3LvSye0rgTBIlDHCNAymg4VMk7BPZ7hm/ELNKjD+Jo2FR3qyH
B5T0Y3HsLuJvW5iB4YlcNHlsdu87kGJ55tukmi8mxdAQ4Q7e2RCOFvu396j3x+UC
B5iPNgiV5+I3lg02dZ77DnKxHZu8A/lJBdiB3QW0KtZB6awBdpUKD9jf1b0SHzUv
KBds0pjBqAlkd25HN7rOrFleaJ1/ctaJxQZBKT5ZPt0m9STJEadao0xAH0ahmbWn
OlFuhjuefXKnEgV4We0+UXgVCwOPjdAvBbI+e0ocS3MFEvzG6uBQE3xDk3SzynTn
jh8BCNAw1FtxNrQHusEwMFxIt4I7mKZ9YIqioymCzLq9gwQbooMDQaHWBfEbwrbw
qHyGO0aoSCqI3Haadr8faqU9GY/rOPNk3sgrDQoo//fb4hVC1CLQJ13hef4Y53CI
rU7m2Ys6xt0nUW7/vGT1M0NPAgMBAAGjQjBAMA4GA1UdDwEB/wQEAwIBBjAPBgNV
HRMBAf8EBTADAQH/MB0GA1UdDgQWBBR5tFnme7bl5AFzgAiIyBpY9umbbjANBgkq
hkiG9w0BAQsFAAOCAgEAVR9YqbyyqFDQDLHYGmkgJykIrGF1XIpu+ILlaS/V9lZL
ubhzEFnTIZd+50xx+7LSYK05qAvqFyFWhfFQDlnrzuBZ6brJFe+GnY+EgPbk6ZGQ
3BebYhtF8GaV0nxvwuo77x/Py9auJ/GpsMiu/X1+mvoiBOv/2X/qkSsisRcOj/KK
NFtY2PwByVS5uCbMiogziUwthDyC3+6WVwW6LLv3xLfHTjuCvjHIInNzktHCgKQ5
ORAzI4JMPJ+GslWYHb4phowim57iaztXOoJwTdwJx4nLCgdNbOhdjsnvzqvHu7Ur
TkXWStAmzOVyyghqpZXjFaH3pO3JLF+l+/+sKAIuvtd7u+Nxe5AW0wdeRlN8NwdC
jNPElpzVmbUq4JUagEiuTDkHzsxHpFKVK7q4+63SM1N95R1NbdWhscdCb+ZAJzVc
oyi3B43njTOQ5yOf+1CceWxG1bQVs5ZufpsMljq4Ui0/1lvh+wjChP4kqKOJ2qxq
4RgqsahDYVvTH9w7jXbyLeiNdd8XM2w9U/t7y0Ff/9yi0GE44Za4rF2LN9d11TPA
mRGunUHBcnWEvgJBQl9nJEiU0Zsnvgc/ubhPgXRR4Xq37Z0j4r7g1SgEEzwxA57d
emyPxgcYxn/eR44/KJ4EBs+lVDR3veyJm+kXQ99b21/+jh5Xos1AnX5iItreGCc=
-----END CERTIFICATE-----
-----BEGIN CERTIFICATE-----
MIICGzCCAaGgAwIBAgIQQdKd0XLq7qeAwSxs6S+HUjAKBggqhkjOPQQDAzBPMQsw
CQYDVQQGEwJVUzEpMCcGA1UEChMgSW50ZXJuZXQgU2VjdXJpdHkgUmVzZWFyY2gg
R3JvdXAxFTATBgNVBAMTDElTUkcgUm9vdCBYMjAeFw0yMDA5MDQwMDAwMDBaFw00
MDA5MTcxNjAwMDBaME8xCzAJBgNVBAYTAlVTMSkwJwYDVQQKEyBJbnRlcm5ldCBT
ZWN1cml0eSBSZXNlYXJjaCBHcm91cDEVMBMGA1UEAxMMSVNSRyBSb290IFgyMHYw
EAYHKoZIzj0CAQYFK4EEACIDYgAEzZvVn4CDCuwJSvMWSj5cz3es3mcFDR0HttwW
+1qLFNvicWDEukWVEYmO6gbf9yoWHKS5xcUy4APgHoIYOIvXRdgKam7mAHf7AlF9
ItgKbppbd9/w+kHsOdx1ymgHDB/qo0IwQDAOBgNVHQ8BAf8EBAMCAQYwDwYDVR0T
AQH/BAUwAwEB/zAdBgNVHQ4EFgQUfEKWrt5LSDv6kviejM9ti6lyN5UwCgYIKoZI
zj0EAwMDaAAwZQIwe3lORlCEwkSHRhtFcP9Ymd70/aTSVaYgLXTWNLxBo1BfASdW
tL4ndQavEi51mI38AjEAi/V3bNTIZargCyzuFJ0nN6T5U6VR5CmD1/iQMVtCnwr1
/q4AaOeMSQ+2b1tbFfLn
-----END CERTIFICATE-----
"""

def _make_ssl_context():
    try:
        ctx = ssl.create_default_context()
        ctx.load_verify_locations(cadata=_ISRG_ROOTS)
        # 精简系统/框架 Python 常缺 CA 根证书库（macOS 框架版、Windows 精简版），
        # 火山（DigiCert 链）会报 CERTIFICATE_VERIFY_FAILED。certifi 可用时追加加载。
        try:
            import certifi
            ctx.load_verify_locations(certifi.where())
        except Exception:
            pass
        return ctx
    except Exception as e:
        sys.stderr.write(f"[tls] 构建 TLS 上下文失败，回退系统默认: {e}\n")
        return None

_SSL_CTX = _make_ssl_context()

def load_dotenv(path):
    env = {}
    if not path.exists():
        return env
    # utf-8-sig：Windows 上 PowerShell 的 `Set-Content -Encoding UTF8` 会写 BOM，
    # 用普通 utf-8 读会让首行 key 变成 "\ufeffLLM_XXX"，那行配置直接失效（且无任何报错）。
    # utf-8-sig 会自动吃掉 BOM，对无 BOM 的文件行为完全一致。
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
    return env

ENV = load_dotenv(BASE / ".env")


def _cfg(*keys, default=""):
    """按顺序取配置：环境变量 > .env > 默认值。支持新旧两套变量名。"""
    for k in keys:
        v = os.environ.get(k) or ENV.get(k)
        if v:
            return v.strip()
    return default


# ---- 多 provider 配置 ----
# 主 provider（默认/旧 .env）：火山方舟。模型池里不带前缀的条目走这里。
API_KEY = _cfg("LLM_API_KEY", "DEEPSEEK_API_KEY", "ZHIPU_API_KEY")
MODEL = _cfg("LLM_MODEL", "DEEPSEEK_MODEL", "ZHIPU_MODEL", default="glm-4-flash")
PROVIDER = _cfg("LLM_PROVIDER", default="").lower()

_DEFAULT_URLS = {
    "deepseek": "https://api.deepseek.com/v1/chat/completions",
    "zhipu": "https://open.bigmodel.cn/api/paas/v4/chat/completions",
}
if not PROVIDER:
    if MODEL.startswith("deepseek"):
        PROVIDER = "deepseek"
    elif MODEL.startswith("glm") or MODEL.startswith("charglm"):
        PROVIDER = "zhipu"
    else:
        PROVIDER = "custom"

API_URL = _cfg("LLM_BASE_URL") or _DEFAULT_URLS.get(PROVIDER) or _DEFAULT_URLS["zhipu"]
if API_URL and not API_URL.rstrip("/").endswith("/chat/completions"):
    API_URL = API_URL.rstrip("/") + "/chat/completions"

# 可选：DeepSeek 支持关闭思考模式提速（"disabled" / "enabled"）
THINKING = _cfg("LLM_THINKING", default="")

# 附加 provider（如阿里云百炼、TokenFuture）：每个 provider 有自己的 key/url/thinking。
# 模型池条目用 `tag:model` 指定 provider（如 tf:gpt-6.2-sol），无前缀走主 provider。
# 启用的 tag 由 LLM_EXTRA_TAGS 列出（逗号分隔），配置变量：LLM_<TAG>_API_KEY / LLM_<TAG>_BASE_URL / LLM_<TAG>_THINKING
_EXTRA_PROVIDERS = {}
for _tag in [t.strip().upper() for t in _cfg("LLM_EXTRA_TAGS", default="BAILIAN,BAILIAN_KIMI").split(",") if t.strip()]:
    _k = _cfg(f"LLM_{_tag}_API_KEY", default="")
    _u = _cfg(f"LLM_{_tag}_BASE_URL", default="")
    if not _k and _tag == "BAILIAN_KIMI":
        # kimi 专属 tag 未单独配 key 时，继承百炼主 key（只是 thinking 规则不同）
        _k = _cfg("LLM_BAILIAN_API_KEY", default="")
        _u = _cfg("LLM_BAILIAN_BASE_URL", default="")
    if _k and _u:
        if not _u.rstrip("/").endswith("/chat/completions"):
            _u = _u.rstrip("/") + "/chat/completions"
        _EXTRA_PROVIDERS[_tag.lower()] = {
            "key": _k, "url": _u,
            "thinking": _cfg(f"LLM_{_tag}_THINKING", default=""),
        }


def _resolve(model):
    """池条目 → (真实模型名, key, url, thinking)。支持 `bailian:qwen4-max` 前缀。
    注意：只按【第一个】冒号切，否则 `tfds:cn:deepseek-v4-flash` 会被切坏。"""
    tag, real = "", model
    if ":" in model:
        tag, real = model.split(":", 1)
        tag = tag.lower()
    if tag and tag in _EXTRA_PROVIDERS:
        p = _EXTRA_PROVIDERS[tag]
        return real, p["key"], p["url"], p["thinking"]
    return real, API_KEY, API_URL, THINKING


# ---- 供应商并发闸（v3.2.9）----
# TokenFuture 这类中转商有【账号级】并发上限（实测约 3 路），超出的请求不是在本地排队，
# 而是先挂在上游等约 30 秒、等到超时就返回 429 gateway_concurrency_limit。
# 后果：一轮 6 并发里若有 3 路撞限，每路要白等 30s 才切下一个模型，
#      池里有 3 个 tf 模型时最坏 3×30=90s 才轮得到后面的国内模型——这才是"国外模型特别慢"的真凶。
# 对策：本地按 provider 限制在途请求数（信号量），抢不到槽位就【立刻】跳过该 provider，
#      直接落到下一个模型，绝不把 30 秒的等待留给用户。
#      排队改为本地有界排队（默认等 0 秒=直接跳过；可调）。
_PROVIDER_CONC = {}      # tag -> 最大在途数
_PROVIDER_SEM = {}       # tag -> threading.Semaphore
_PROVIDER_STATS = {}     # tag -> {"in_flight":n,"skipped":n,"limit":n}
_PROVIDER_COOL = {}      # tag -> 冷却截止时间戳（跨请求的短期熔断）
_PROVIDER_FAILS = {}     # tag -> 连续失败次数（冷却指数退避用，成功即清零）
_ROUTE_ERRORS = collections.deque(maxlen=12)   # 最近路由失败留痕（/health 可查）
_PROVIDER_LOCK = threading.Lock()


def _provider_cooldown(tag):
    """某 provider 是否处于冷却中（上游刚回过并发限流）。
    冷却期内的新请求【直接跳过】该 provider，不再去撞那 30 秒的等待。
    冷却时长默认 60 秒，由 LLM_<TAG>_COOLDOWN_SEC 调整。"""
    until = _PROVIDER_COOL.get(tag, 0)
    if until > time.time():
        return True
    if until:
        _PROVIDER_COOL.pop(tag, None)
    return False


def _provider_start_cooldown(tag, reason="", fixed=False):
    """失败后进入冷却。连续失败按 2 倍指数退避（60→120→240…上限 1800s），
    成功一次即清零。目的：某条链路在服务器上长期不通时（实测 ECS→TokenFuture
    在国内出口上很不稳定），不要每 60 秒就白试一次、每次拖慢 10-40 秒。

    fixed=True（v3.4.0）：用于「RPM 限流」这类不是链路故障的失败。
    实测场景（商汤 sn，7.5 RPM）：一次批量核验 18 片并发打过去，前几次 429 就把
    冷却推到 120/240/480s，之后所有请求都跳过该通道，只能落余额很薄的付费通道 →
    整批成片变成「AI 未返回判定」。RPM 限流等一个节奏就能过，所以用固定短冷却
    （LLM_<TAG>_RPM_COOLDOWN_SEC，默认 8s），不做指数累加。
    """
    env_key = f"LLM_{tag.upper()}_COOLDOWN_SEC" if tag else "LLM_COOLDOWN_SEC"
    try:
        base = int(_cfg(env_key, default="60"))
    except ValueError:
        base = 60
    fails = _PROVIDER_FAILS.get(tag, 0) + 1
    _PROVIDER_FAILS[tag] = fails
    if fixed:
        rpm_key = f"LLM_{tag.upper()}_RPM_COOLDOWN_SEC" if tag else "LLM_RPM_COOLDOWN_SEC"
        try:
            sec = max(1, int(_cfg(rpm_key, default="8")))
        except ValueError:
            sec = 8
    else:
        try:
            cap = int(_cfg("LLM_COOLDOWN_MAX_SEC", default="1800"))
        except ValueError:
            cap = 1800
        sec = min(max(0, base) * (2 ** min(fails - 1, 6)), cap)
    _PROVIDER_COOL[tag] = time.time() + sec
    return sec


def _provider_on_success(tag):
    """成功一次 → 连续失败计数清零（下次失败重新从 base 开始）。"""
    _PROVIDER_FAILS.pop(tag, None)


def _record_route_error(entry, code, detail):
    """把最近的路由失败留痕，供 /health 远程诊断（不用连服务器看日志）。"""
    try:
        _ROUTE_ERRORS.appendleft({
            "ts": datetime.now().strftime("%H:%M:%S"),
            "model": entry,
            "code": code,
            "detail": str(detail)[:180],
        })
    except Exception:
        pass


# ---- 主动健康探测（v3.3.0）----
# 背景：TokenFuture 的通道会"时不时断开或降级"（平台状态页会变、通道会 502/429）。
# 被动做法是等用户请求撞上再切，代价是那一次请求白等 8 秒甚至 30 秒。
# 主动做法：后台每 LLM_HEALTH_INTERVAL 秒（默认 14400=4小时）用极小请求（max_tokens=1）探一遍
#   每个 provider，挂了就立刻进冷却（后续请求直接跳过），恢复了就自动出冷却。
# 探活结果写进 /health 的 provider_health，可以从外网直接看每个通道当前状态。
_PROVIDER_HEALTH = {}   # tag -> {"ok":bool,"latency_ms":int,"ts":"HH:MM:SS","model":str,"error":str}


def _provider_probe_targets():
    """按池里出现的 provider 顺序，取每个 tag 的首个模型作为探活目标。"""
    seen, out = set(), []
    for entry in MODEL_POOL:
        tag = _provider_tag(entry)
        if tag in seen:
            continue
        seen.add(tag)
        real, key, url, thinking = _resolve(entry)
        probe_model = _cfg(f"LLM_{tag.upper()}_PROBE_MODEL", default="") if tag else ""
        out.append((tag, probe_model or real, key, url, thinking))
    return out


def _health_probe_once():
    timeout = float(_cfg("LLM_HEALTH_TIMEOUT", default="15") or 15)
    for tag, model, key, url, thinking in _provider_probe_targets():
        if not key or not url:
            continue
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": "1"}],
            "max_tokens": 1,
            "temperature": 0,
        }
        if thinking in ("enabled", "disabled"):
            payload["thinking"] = {"type": thinking}
        t0 = time.time()
        ok, err = False, ""
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX) as resp:
                json.loads(resp.read().decode("utf-8"))
                ok = True
        except urllib.error.HTTPError as e:
            err = f"HTTP {e.code}: {e.read().decode('utf-8', 'ignore')[:120]}"
        except Exception as e:
            err = str(e)[:120]
        ms = int((time.time() - t0) * 1000)
        _PROVIDER_HEALTH[tag] = {
            "ok": ok, "latency_ms": ms, "ts": datetime.now().strftime("%H:%M:%S"),
            "model": model, "error": err,
        }
        # 探活失败 → 立刻冷却（非主 provider）；成功 → 清零失败计数、自动出冷却
        if not ok:
            cool = _provider_start_cooldown(tag) if tag else 0
            sys.stderr.write(f"[probe] {tag or 'main'} 不通（{err[:60]}）→ 冷却 {cool}s\n")
            _record_route_error(f"probe:{tag or 'main'}", "PROBE_FAIL", err)
        else:
            _provider_on_success(tag)
            if _PROVIDER_COOL.pop(tag, None) is not None:
                sys.stderr.write(f"[probe] {tag or 'main'} 已恢复，解除冷却\n")


def _health_probe_loop():
    try:
        interval = int(_cfg("LLM_HEALTH_INTERVAL", default="14400"))
    except ValueError:
        interval = 180
    if interval <= 0:
        sys.stderr.write("[probe] LLM_HEALTH_INTERVAL<=0，主动探活已关闭\n")
        return
    time.sleep(3)   # 让服务先起完
    while True:
        try:
            _health_probe_once()
        except Exception as e:
            sys.stderr.write(f"[probe] 探测异常：{e}\n")
        time.sleep(interval)


def _provider_limit(tag):
    """某 provider 的在途上限。tag 为空表示主 provider（火山）。"""
    if tag not in _PROVIDER_CONC:
        with _PROVIDER_LOCK:
            if tag not in _PROVIDER_CONC:
                env_key = f"LLM_{tag.upper()}_MAX_CONCURRENCY" if tag else "LLM_MAX_CONCURRENCY"
                # 默认值：主 provider 6 路（实测火山 6 并发全过）；附加 provider 2 路
                # （实测 TokenFuture 账号级上限约 3 路，且是"排队型"——超出的请求会先
                #  在上游挂 30 秒再回 429。取 2 路留足余量，从根上不触发那条 30 秒等待）。
                default = str(6 if not tag else 2)
                try:
                    lim = int(_cfg(env_key, default=default))
                except ValueError:
                    lim = int(default)
                lim = max(1, lim)
                _PROVIDER_CONC[tag] = lim
                _PROVIDER_SEM[tag] = threading.BoundedSemaphore(lim)
    return _PROVIDER_CONC[tag], _PROVIDER_SEM[tag]


def _provider_wait(tag):
    """抢不到槽位时，本地最多等多少秒再放弃该 provider。
    等 = 保质量（这批仍由该 provider 判，只是排队）；
    不等/等太久 = 保速度（立刻降级到下一个模型，绝不在上游白等 30s）。
    附加 provider（tf）默认只等 8 秒：tf 单发本身就要 10-40s，等超过这个量级
    不如直接降级到国内模型（1-2s 就能返回）。"""
    env_key = f"LLM_{tag.upper()}_QUEUE_WAIT" if tag else "LLM_QUEUE_WAIT"
    default = "8" if tag else "0"
    try:
        return max(0.0, float(_cfg(env_key, default=default)))
    except ValueError:
        return float(default)


def _provider_try_acquire(tag):
    """抢 provider 槽位。抢不到就本地有界排队；等不到返回 False（换下一个模型）。"""
    _, sem = _provider_limit(tag)
    ok = sem.acquire(timeout=_provider_wait(tag))
    with _PROVIDER_LOCK:
        st = _PROVIDER_STATS.setdefault(tag, {"in_flight": 0, "skipped": 0, "limit": 0})
        st["limit"] = _PROVIDER_CONC[tag]
        if ok:
            st["in_flight"] += 1
        else:
            st["skipped"] += 1
    return ok


# ---- v3.4.0：provider 最小调用间隔（限速率，不只是限并发）----
# 背景：并发闸只控「同时在途数」，控不住「每秒发出多少」。
# 商汤 sn 实测：并发超过约 5 路就立刻回 429 rps exhausted；再猛一点会撞 token 窗口，
# 那次请求要在上游挂约 20 秒才回 429 —— 这才是「偶发卡 20 秒」的真凶。
# 这里按 provider 做全局节拍：距上次放行不足 interval 就本地等，等够才发。
_PROVIDER_PACE = {}
_PACE_LOCK = threading.Lock()
_PROVIDER_BUCKET = {}    # v3.5.0：tag -> [令牌数, 上次更新时间]

# v3.4.2：请求级节拍模式（threading.local，同一请求在同一线程内跑完整条池逻辑）。
#   第一轮「快跑」：repair=False → 用 LLM_<TAG>_FAST_INTERVAL_SEC（乐观，宁可部分失败）
#   补跑轮「稳跑」：repair=True  → 用 LLM_<TAG>_MIN_INTERVAL_SEC（慢但几乎不 429）
# 目的：不再让全部请求排同一个慢节拍。第一轮按原逻辑满速跑，只把漏掉的条目拿回来重跑，
#      总时长 ≈ 第一轮满速 + 少量补跑，而不是「片数 × 3 秒」。
_REQ = threading.local()


def _req_repair():
    return bool(getattr(_REQ, "repair", False))


def _req_deep():
    """是否要求「深度模式」（开思考）。默认全关：实测 flash-lite 开思考每条要 10-20s
    且 reasoning 会把 max_tokens 吃光导致 JSON 截断，而判定结果与关思考逐条一致
    （20 行材料 21/21 相同，真实 27 行材料差异全部是开思考那边的超时/未判定）。
    留这个开关是给后续「存疑条目复核」这类小批量、重质量场景用。"""
    return bool(getattr(_REQ, "deep", False))


def _provider_pace(tag):
    """最小调用间隔（秒，0=不限）。快跑模式取 FAST_INTERVAL，未配置时回退到 MIN 的 40%。"""
    try:
        min_iv = max(0.0, float(_cfg(f"LLM_{tag.upper()}_MIN_INTERVAL_SEC", default="0") or 0))
    except ValueError:
        min_iv = 0.0
    if _req_repair():
        return min_iv
    raw = _cfg(f"LLM_{tag.upper()}_FAST_INTERVAL_SEC", default="")
    if raw not in (None, ""):
        try:
            return max(0.0, float(raw))
        except ValueError:
            pass
    # 没显式配快跑节拍：按稳跑节拍的 40% 走（3s → 1.2s），比稳跑快但仍有基本节奏
    return round(min_iv * 0.4, 2) if min_iv > 0 else 0.0


def _provider_burst(tag):
    """令牌桶容量：允许的瞬时突发请求数（上游是按桶计量的，固定间隔反而浪费突发额度）。"""
    try:
        return max(1, int(_cfg(f"LLM_{tag.upper()}_BURST", default="3")))
    except ValueError:
        return 3


def _provider_wait_pace(tag):
    """令牌桶限速（v3.5.0，替换原来的固定最小间隔）。

    原实现「距上次放行不足 interval 就等」等价于 burst=1 的令牌桶：第一发之后
    每一发都硬等一个完整间隔，等于把上游允许的突发全部浪费掉。
    实测商汤 flash-lite 允许约 5 路并发，burst=3 + interval=0.25s 时 18 片
    只需约 4 秒的节拍时间，且不再出现 20 秒的窗口挂起。
    """
    interval = _provider_pace(tag) * _pace_adj(tag)
    if interval <= 0:
        return 0.0
    burst = _provider_burst(tag)
    waited = 0.0
    with _PACE_LOCK:
        now = time.time()
        tok, last = _PROVIDER_BUCKET.get(tag, (float(burst), now))
        tok = min(float(burst), tok + (now - last) / interval)
        if tok < 1.0:
            wait = (1.0 - tok) * interval
            wait = min(wait, interval * burst)
            time.sleep(wait)
            waited = wait
            now = time.time()
            tok = 1.0
        tok -= 1.0
        _PROVIDER_BUCKET[tag] = (max(0.0, tok), now)
        _PROVIDER_PACE[tag] = now
    return waited


def _provider_release(tag):
    _, sem = _provider_limit(tag)
    try:
        sem.release()
    except ValueError:
        pass
    with _PROVIDER_LOCK:
        st = _PROVIDER_STATS.setdefault(tag, {"in_flight": 0, "skipped": 0, "limit": 0})
        st["in_flight"] = max(0, st["in_flight"] - 1)


# ---- v3.5.0：token 预算窗（TPM 守门）----
# 上有硬限的是「每分钟 token 数」，不是请求数。撞上去的代价特别大：
# 请求会先挂约 20 秒，再回 429，然后还要退避重试 —— 一片就能把整批墙钟时间拖长 30 秒。
# 所以本地先按 token 记账，稳稳压在预算内。预算配 LLM_<TAG>_TPM_BUDGET（0=关闭）。
_TOKEN_WIN = {}          # tag -> deque[(ts, tokens)]
_TOKEN_LOCK = threading.Lock()


def _est_tokens(text):
    """粗估 token：中文平均约 1.6 字符/token，不追求精确，只需要保守。"""
    return int(len(text) / 1.6) + 1


def _provider_wait_budget(tag, est):
    """60 秒滑动窗口「双约束」，超了就在本地排队，绝不撞上游。

    ① 请求数（主约束）：商汤 flash-lite 实测 60s 内约 9-10 个请求就 429
       （连发 9 个、累计才 11.5k token 就撞 `tpm/rpm limit`），
       说明真正卡的是 RPM 而不是 token。按 LLM_<TAG>_RPM_LIMIT 记账。
    ② token（次要，默认 0 关闭）：个别通道按 token 计费限流时才开。

    返回累计等待秒数（用于日志）。
    """
    T = tag.upper()
    try:
        rpm = int(_cfg(f"LLM_{T}_RPM_LIMIT", default="0") or 0)
    except ValueError:
        rpm = 0
    try:
        budget = int(_cfg(f"LLM_{T}_TPM_BUDGET", default="0") or 0)
    except ValueError:
        budget = 0
    if (rpm <= 0 and budget <= 0) or est < 0:
        return 0.0
    waited = 0.0
    while True:
        with _TOKEN_LOCK:
            now = time.time()
            dq = _TOKEN_WIN.setdefault(tag, collections.deque())
            while dq and dq[0][0] < now - 60:
                dq.popleft()
            used = sum(t for _, t in dq)
            over_cnt = rpm > 0 and len(dq) >= rpm
            over_tok = budget > 0 and used + est > budget
            if not over_cnt and not over_tok:
                dq.append((now, est))
                return waited
            wait = max(0.2, dq[0][0] + 60 - now + 0.05)
        # 分片等待：每 5s 重新评估，避免一次性睡死
        wait = min(wait, 5.0)
        time.sleep(wait)
        waited += wait


def _provider_tag(entry):
    """池条目 → provider tag（'tf:' → 'tf'；无前缀 → ''主 provider）。"""
    if ":" in entry:
        return entry.split(":", 1)[0].lower()
    return ""


# ---- v3.5.0：429 原地重试 ----
# 旧行为：撞 429 就把该 provider 冷却 8 秒并【落到下一个模型】。对「只有一个主通道」
# （商汤 sn）的场景，这等于把这一片整片丢掉 → 前端只能记为未判定 / 再补跑一轮。
# 实测商汤的 429 分两种：rps exhausted 约 0.1-0.5 秒就回（并发桶满），
# inference exceeds tpm/rpm limit 要挂约 20 秒才回（token 窗口满）。
# 两种都是「等一下就能过」，所以改成：同一模型原地退避重试，重试次数用尽才切下一个模型。
def _entry_retries(tag):
    try:
        return max(1, int(_cfg(f"LLM_{tag.upper()}_RETRIES", default="3")))
    except ValueError:
        return 3


def _retry_sleep(tag, attempt, kind="rate"):
    """撞限流后等多久再重试同一模型。

    商汤实测两种桶，恢复尺度差一个数量级，不能共用一个退避：
      · rps 桶（code 8 / rps exhausted）——并发槽位满，毫秒级就回 429，等 1 秒基本就过；
      · tpm 桶（429001 / insufficient_quota / inference exceeds tpm/rpm limit）——
        每分钟 token 窗口打满，请求要先挂约 20 秒才回 429，窗口按分钟滑动，必须等 10 秒级。
    """
    if kind == "tpm":
        try:
            base = float(_cfg(f"LLM_{tag.upper()}_TPM_RETRY_SLEEP", default="8") or 8)
        except ValueError:
            base = 15.0
        try:
            cap = float(_cfg(f"LLM_{tag.upper()}_TPM_RETRY_SLEEP_MAX", default="25") or 25)
        except ValueError:
            cap = 25.0
        return min(cap, base * (1.6 ** attempt))
    try:
        base = float(_cfg(f"LLM_{tag.upper()}_RETRY_SLEEP", default="1.0") or 1.0)
    except ValueError:
        base = 1.0
    try:
        cap = float(_cfg(f"LLM_{tag.upper()}_RETRY_SLEEP_MAX", default="6") or 6)
    except ValueError:
        cap = 6.0
    return min(cap, base * (2 ** attempt))


# ---- v3.5.0：自适应节拍（AIMD）----
# 上游到底给多少 RPM/TPM 从来没写在我们能读到的地方（响应头不带限流字段），
# 硬编码一个猜测值注定要么浪费额度要么天天撞 429。
# 做法：撞限流就把节拍乘 1.5（慢下来），连续成功就乘 0.95 慢慢加回去（试探上限），
#       上下限 [1, 4] 倍。这样不同账号/不同套餐都能自己跑到「刚好不 429」的速度。
_PACE_ADJ = {}
_ADJ_LOCK = threading.Lock()


def _pace_adj(tag):
    return _PACE_ADJ.get(tag, 1.0)


def _pace_slow_down(tag):
    with _ADJ_LOCK:
        cur = _PACE_ADJ.get(tag, 1.0)
        _PACE_ADJ[tag] = min(4.0, cur * 1.5)
        return _PACE_ADJ[tag]


def _pace_speed_up(tag):
    with _ADJ_LOCK:
        cur = _PACE_ADJ.get(tag, 1.0)
        if cur > 1.0:
            _PACE_ADJ[tag] = max(1.0, cur * 0.95)


def _entry_timeout(tag):
    try:
        return float(_cfg(f"LLM_{tag.upper()}_TIMEOUT", default="130") or 130)
    except ValueError:
        return 130.0


# ---- 同档轮转（v3.3.0）----
# 目的：把并发分片均匀铺到"同一档"的多个通道上，而不是全挤在池头。
# 只轮转前缀里"同档"的那一段（tf 国内三通道 = 同一档，互相轮转；
# 火山不在这一档里，永远留在最后兜底），所以优先级语义不变。
_POOL_RR = {"n": 0}


def _tier_class(entry):
    tag = _provider_tag(entry)
    if tag == "tf":
        return "gpt"        # 真 API 的 gpt 系
    if tag == "pay":
        return "pay"        # DeepSeek 官方付费：单独一档，不参与 tf 通道的轮转
    if tag == "sn":
        return "sn"        # 商汤内部通道：单独一档，只在自己两条模型间轮转
    if tag:
        return "cn"         # tf 国内通道（免费额度档，互为等价，可互轮）
    return "main"           # 火山（免费额度主档）


def _rotate_within_tier(entries):
    if len(entries) < 2:
        return entries
    first_cls = _tier_class(entries[0])
    end = 1
    while end < len(entries) and _tier_class(entries[end]) == first_cls:
        end += 1
    head, tail = entries[:end], entries[end:]
    if len(head) < 2:
        return entries
    k = _POOL_RR["n"] % len(head)
    _POOL_RR["n"] = (_POOL_RR["n"] + 1) % 100000
    return head[k:] + head[:k] + tail


# ---- prompt 合并适配（v3.3.0）----
# 背景：TokenFuture 的 cn: 通道（glm / deepseek / kimi）是网页版账号池镜像，
#   **丢弃 system 消息、也不认 response_format**，但把同样的指令塞进 user 消息就完全正常
#   （实测：system=「只回 BANANA」→ 回"你好我是GLM…"；同指令塞 user → 精确回 BANANA；
#    真实判定任务四个通道都能返回合规 JSON 且判定正确）。
# 用法：.env 里给该 provider 加一行 LLM_<TAG>_PROMPT_STYLE=merged
#   → 发请求时把 system 内容拼到第一条 user 之前，其余不变（gpt 通道不配就是原样发 system）。
def _apply_prompt_style(payload, tag):
    if not tag:
        return payload
    style = _cfg(f"LLM_{tag.upper()}_PROMPT_STYLE", default="").strip().lower()
    if style != "merged":
        return payload
    msgs = payload.get("messages") or []
    sys_parts = [str(m.get("content") or "") for m in msgs if m.get("role") == "system"]
    if not sys_parts:
        return payload
    rest = [dict(m) for m in msgs if m.get("role") != "system"]
    prefix = "\n\n".join(p for p in sys_parts if p).strip()
    merged_idx = next((i for i, m in enumerate(rest) if m.get("role") == "user"), -1)
    if merged_idx >= 0:
        rest[merged_idx]["content"] = f"{prefix}\n\n----\n{rest[merged_idx].get('content') or ''}"
    else:
        rest.insert(0, {"role": "user", "content": prefix})
    payload["messages"] = rest
    return payload


# 本次请求内已被上游判定为限流的 provider：余下同 provider 的模型一律跳过，
# 避免"每个 tf 模型各白等 30s"这种最坏 90s 的叠加。
_SKIP_PROVIDERS = threading.local()


def _skip_provider_until(tag):
    st = getattr(_SKIP_PROVIDERS, "tags", None)
    if st is None:
        st = set()
        _SKIP_PROVIDERS.tags = st
    st.add(tag)


def _provider_skipped(tag):
    st = getattr(_SKIP_PROVIDERS, "tags", None)
    return bool(st and tag in st)


def _provider_skip_reset():
    _SKIP_PROVIDERS.tags = set()


# AI 核验专家用独立模型（异构盲核，避免同一个模型复核自己）。未配置则回退到初判模型。
VERIFY_MODEL = _cfg("LLM_VERIFY_MODEL", default="") or MODEL

PORT = int(_cfg("PORT", default="8765"))

# 可选访问口令：配置后，/api/grade 必须带正确 token 才放行（防公网白嫖 API Key）。
# /health 与静态页面不受保护，便于探测和访问。token 从 URL ?t= 或 X-Access-Token 头读取。
ACCESS_TOKEN = _cfg("ACCESS_TOKEN", default="")

# ---- 模型自动路由（免费额度场景）----
# LLM_MODEL_POOL / LLM_VERIFY_POOL 是按优先级排列的模型列表，逗号分隔。
# 某模型返回 429（额度耗尽 / 被暂停）即自动拉黑并切下一个，拉黑结果写入 model_deadlist.json，
# 服务重启后依然有效。全部拉黑时清空黑名单重试一轮（防止用户换了 key 后永久卡死）。
# 未配置 pool 时回退到单模型 LLM_MODEL / LLM_VERIFY_MODEL，行为与旧版一致。
# 火山默认池：当 .env 未显式配置 pool 且 base_url 指向火山时自动启用。
# 这样旧 .env 里已失效的 LLM_MODEL 也不会拖垮服务，客户更新只需换 server.py + index.html。
_VOLC_DEFAULT_POOL = "deepseek-v4-1-flash-economy-261017,deepseek-v4-flash-ga-260731,glm-5-3-flash-260828,deepseek-v4-pro-ga-260813,glm-5-2-260617,doubao-seed-evolving"
_VOLC_DEFAULT_VERIFY_POOL = "doubao-seed-evolving,deepseek-v4-pro-ga-260813,glm-5-3-flash-260828"


def _pool(key, fallback):
    raw = _cfg(key, default="")
    if raw:
        return [x.strip() for x in raw.split(",") if x.strip()]
    if "volces.com" in API_URL:
        if key == "LLM_MODEL_POOL":
            return [x.strip() for x in _VOLC_DEFAULT_POOL.split(",") if x.strip()]
        if key == "LLM_VERIFY_POOL":
            return [x.strip() for x in _VOLC_DEFAULT_VERIFY_POOL.split(",") if x.strip()]
    return [fallback] if fallback else []

MODEL_POOL = _pool("LLM_MODEL_POOL", MODEL)
VERIFY_POOL = _pool("LLM_VERIFY_POOL", VERIFY_MODEL) or MODEL_POOL


def _apply_pool_strategy(pool):
    """池策略（v3.3.0）：决定"火山"和"tf 免费通道"谁排前面。

    实测依据（2026-11-30，材料一 21 行 13 片）：
      · 火山（真 API）：13 片约 9s，6 并发单发 1.5-2s
      · tf 国内通道（网页镜像）：13 片约 41s；单发 4-8s，kimi 并发下可到 25s+
    两者质量一致（都是 14/7），但吞吐差 4-5 倍。

    fast（默认）：火山优先，tf 各通道排后面当"免费额度兜底"——
        平时快；火山额度用满（SetLimitExceeded）时自动降级到 tf，服务不中断。
    free：tf 优先，火山兜底——省火山额度，代价是整轮慢 3-5 倍。

    v3.3.5：sn（商汤内部通道）跟火山同属"主档"，按 .env 里写的相对顺序保序排前。
        理由：fast 会把所有带 tag 的条目重排到火山之后，若不做豁免，.env 里把
        sn 写在池首位会被静默挪到队尾，用户"放第一位"的要求直接失效。
    """
    strat = _cfg("LLM_POOL_STRATEGY", default="fast").strip().lower()
    if strat != "free":
        main, other = [], []
        for m in pool:
            t = _provider_tag(m)
            # sn 视为主档（真 API、额度大、单发 1.5-4s），与火山一起保序排前
            (other if (t and t != "sn") else main).append(m)
        if main and other:
            return main + other
    return pool


MODEL_POOL = _apply_pool_strategy(MODEL_POOL)
VERIFY_POOL = _apply_pool_strategy(VERIFY_POOL)
# 模型选择（前端「上传与配置」枚举，请求体带 poolMode）——只控制【判定】模型：
#   gpt（默认，慢但准）——判定走 MODEL_POOL（tf:gpt 优先）
#   cn（快，国内火山）——判定走 MODEL_POOL 剔除 tf: 后的国内池
# 【核验】恒定走国内(火山)池 _CN_VERIFY_POOL，与下拉选择无关，统一用火山。
_TF_SUBPOOL = [m for m in MODEL_POOL if str(m).startswith("tf:")]
_CN_SUBPOOL = [m for m in MODEL_POOL if not str(m).startswith("tf:")]
_CN_VERIFY_POOL = [m for m in VERIFY_POOL if not str(m).startswith("tf:")] or VERIFY_POOL
# v3.3.0：gpt 模式必须真的把 tf:gpt 提到最前——
#   否则池策略 fast 把火山排前面后，gpt 模式等于 cn 模式，下拉选项就失去意义了。
_GPT_SUBPOOL = ([m for m in MODEL_POOL if _provider_tag(m) == "tf"]
                + [m for m in MODEL_POOL if _provider_tag(m) != "tf"])


def _pick_pool(role, pool_mode):
    if role == "verify":
        return _CN_VERIFY_POOL                      # 核验：火山优先 + 付费兜底，不受下拉影响
    if pool_mode == "cn":
        return _CN_SUBPOOL if _CN_SUBPOOL else MODEL_POOL   # cn：火山 → 付费 → tf
    # gpt 模式：只有 tf:gpt 通道【当前真的可用】时才把它提到最前。
    # 否则（探活失败/冷却中）直接按 cn 池走 —— 否则一次请求要在 3 个 gpt 模型上
    # 各白等 15 秒超时（实测 ECS 到 gpt 通道 read timeout），用户体感就是"卡死"。
    tf_up = _PROVIDER_HEALTH.get("tf", {}).get("ok", True) and not _provider_cooldown("tf")
    if not tf_up:
        return _CN_SUBPOOL if _CN_SUBPOOL else MODEL_POOL
    return _GPT_SUBPOOL if _GPT_SUBPOOL else MODEL_POOL      # gpt：tf:gpt 优先 → 火山 → 付费 → 其余 tf

DEAD_FILE = BASE / "model_deadlist.json"
_dead_lock = threading.Lock()
# 黑名单自动复活：任何拉黑都有有效期，到点自动重试。
# 避免「一次瞬时并发 429」把高优先级模型永久钉死（第三方中转常见 RPM 限制，
# 与账户额度无关；旧版把 429 一律当额度耗尽且重启不清）。
DEAD_TTL_SEC = int(_cfg("LLM_DEAD_TTL_SEC", default="1800"))  # 默认 30 分钟


def _load_dead():
    """读取黑名单；已过期条目自动移除复活。旧格式（无 until）一律视为过期清除。"""
    try:
        with _dead_lock:
            if not DEAD_FILE.is_file():
                return {}
            d = json.loads(DEAD_FILE.read_text(encoding="utf-8"))
            now = time.time()
            alive = {m: v for m, v in d.items()
                     if isinstance(v, dict) and float(v.get("until", 0)) > now}
            if len(alive) != len(d):
                DEAD_FILE.write_text(json.dumps(alive, ensure_ascii=False, indent=2), encoding="utf-8")
            return alive
    except Exception:
        pass
    return {}


def _save_dead(d):
    try:
        with _dead_lock:
            DEAD_FILE.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        sys.stderr.write(f"[route] 无法保存模型黑名单: {e}\n")


def _mark_dead(model, reason, ttl=None):
    d = _load_dead()
    d[model] = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "until": time.time() + (DEAD_TTL_SEC if ttl is None else ttl),
        "reason": str(reason)[:160],
    }
    _save_dead(d)
    sys.stderr.write(f"[route] 模型 {model} 已拉黑 {DEAD_TTL_SEC if ttl is None else ttl}s（到期自动复活）：{str(reason)[:100]}\n")


def _active_model(pool):
    """返回本次请求应使用的模型；如全部拉黑则清空黑名单从头再来（带 TTL 自动复活）。"""
    dead = _load_dead()
    for m in pool:
        if m not in dead:
            return m
    _save_dead({})
    sys.stderr.write("[route] 池内模型全部拉黑，清空黑名单重试一轮\n")
    return pool[0] if pool else ""

CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, X-Access-Token",
}

class Handler(http.server.BaseHTTPRequestHandler):
    def _json(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        for k, v in CORS_HEADERS.items():
            self.send_header(k, v)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        for k, v in CORS_HEADERS.items():
            self.send_header(k, v)
        self.end_headers()

    def do_GET(self):
        if self.path.startswith("/health"):
            dead_now = _load_dead()
            self._json(200, {
                "ok": True,
                "key_configured": bool(API_KEY and not API_KEY.startswith("your_")),
                "model": _active_model(MODEL_POOL),
                "verify_model": _active_model(VERIFY_POOL),
                "provider": PROVIDER,
                "thinking": THINKING or None,
                "route": "auto" if len(MODEL_POOL) > 1 else "single",
                "model_pool": MODEL_POOL,
                "verify_pool": VERIFY_POOL,
                "providers": {"primary": PROVIDER, "extra": sorted(_EXTRA_PROVIDERS.keys())},
                "cn_grade_pool": _CN_SUBPOOL,
                # gpt 模式当前实际用的池（tf:gpt 通道不可用时会自动退化成 cn 池）
                "gpt_grade_pool_effective": (_GPT_SUBPOOL
                                             if _PROVIDER_HEALTH.get("tf", {}).get("ok", True) and not _provider_cooldown("tf")
                                             else _CN_SUBPOOL),
                "tf_gpt_channel_up": bool(_PROVIDER_HEALTH.get("tf", {}).get("ok", True)),
                "verify_pool_effective": _CN_VERIFY_POOL,   # 核验恒定火山（已剔除 tf:），与下拉无关
                "verify_fixed": True,
                "dead_models": list(dead_now.keys()),
                "dead_details": dead_now,
                "dead_ttl_sec": DEAD_TTL_SEC,
                # provider 并发闸状态：在途/上限/被跳过次数（诊断 tf 限流用）
                "provider_gates": {k or "main": dict(v) for k, v in _PROVIDER_STATS.items()},
                # 各 provider 的并发上限与排队等待（秒）—— 列出【所有已配置通道】，
                # 不只是用过的，这样能直接看出四条 tf 通道各自独立限流
                "provider_gate_config": {
                    (k or "main"): {"max_concurrency": _provider_limit(k)[0], "queue_wait_sec": _provider_wait(k)}
                    for k in ([""] + sorted(_EXTRA_PROVIDERS.keys()))
                },
                # 处于冷却中的 provider（上游刚回过并发限流，暂不尝试）
                "provider_cooldown": {k or "main": round(v - time.time(), 1)
                                      for k, v in _PROVIDER_COOL.items() if v > time.time()},
                # 连续失败次数（冷却指数退避的依据；成功即清零）
                "provider_fail_counts": {k or "main": v for k, v in _PROVIDER_FAILS.items()},
                # 最近 12 条路由失败（远程诊断用，不用连服务器看日志）
                "last_route_errors": list(_ROUTE_ERRORS),
                # 每个通道的主动探活结果（ok / 延迟 / 探测时间 / 失败原因）
                "provider_health": {k or "main": v for k, v in _PROVIDER_HEALTH.items()},
                "health_interval_sec": int(_cfg("LLM_HEALTH_INTERVAL", default="14400") or 14400),
            })
            return
        if self.path.startswith("/api/admin/clear-dead"):
            # 远程清空黑名单（无需连服务器重启）：口令与 /api/grade 一致
            supplied = self.headers.get("X-Access-Token", "")
            if not supplied and "?" in self.path:
                from urllib.parse import parse_qs, urlsplit
                supplied = parse_qs(urlsplit(self.path).query).get("t", [""])[0]
            if ACCESS_TOKEN and supplied != ACCESS_TOKEN:
                self._json(401, {"error": "UNAUTHORIZED", "message": "访问口令错误或缺失"})
                return
            cleared = list(_load_dead().keys())
            _save_dead({})
            self._json(200, {"ok": True, "cleared": cleared,
                             "message": "黑名单已清空，下轮请求重新按池优先级选择模型"})
            return
        # 托管静态文件（index.html / vendor 等）
        rel = self.path.split("?", 1)[0].lstrip("/") or "index.html"
        # 浏览器会自动请求 /favicon.ico。没有就返回 204，
        # 免得控制台常驻一条 404 干扰真正的问题排查。
        if rel == "favicon.ico" and not (BASE / rel).is_file():
            self.send_response(204)
            for k, v in CORS_HEADERS.items():
                self.send_header(k, v)
            self.end_headers()
            return
        target = (BASE / rel).resolve()
        if not str(target).startswith(str(BASE)) or not target.is_file():
            self._json(404, {"error": "not found"})
            return
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        body = target.read_bytes()
        self.send_response(200)
        for k, v in CORS_HEADERS.items():
            self.send_header(k, v)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") or ctype == "application/javascript" else ""))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if not self.path.startswith("/api/grade"):
            self._json(404, {"error": "not found"})
            return
        # 访问口令校验：仅保护花钱的 /api/grade，静态页面与 /health 公开。
        if ACCESS_TOKEN:
            supplied = self.headers.get("X-Access-Token", "")
            if not supplied and "?" in self.path:
                from urllib.parse import parse_qs, urlsplit
                supplied = parse_qs(urlsplit(self.path).query).get("t", [""])[0]
            if supplied != ACCESS_TOKEN:
                self._json(401, {"error": "UNAUTHORIZED", "message": "访问口令错误或缺失"})
                return
        if not MODEL_POOL:
            self._json(400, {"error": "NO_KEY", "message": "服务器未配置任何模型池，请在 .env 中填写 LLM_MODEL_POOL"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
            messages = data.get("messages")
            if not messages:
                self._json(400, {"error": "BAD_REQUEST", "message": "缺少 messages"})
                return
            role = data.get("role") or ""
            pool_mode = data.get("poolMode") or "gpt"
            # v3.4.2：前端分两轮打 —— 第一轮 repair=0 满速跑，补跑轮 repair=1 慢节拍保成功率
            _REQ.repair = bool(data.get("repair"))
            # v3.5.0：deep=1 表示这批要开思考（小批量重质量场景，如存疑条目复核）
            _REQ.deep = bool(data.get("deep"))
        except Exception as e:
            self._json(400, {"error": "BAD_REQUEST", "message": str(e)})
            return

        # 按池顺序调用；429 / 模型未开通即拉黑该模型并自动切下一个，直到成功或全部耗尽。
        pool = _pick_pool(role, pool_mode)
        candidates = [m for m in pool if m not in _load_dead()]
        if not candidates:
            _save_dead({})
            sys.stderr.write("[route] 池内模型全部拉黑，清空黑名单重试一轮\n")
            candidates = list(pool)
        # v3.3.0：同档内轮转起始点 —— 否则所有分片都从池头撞同一个通道，
        # 头部通道排满、尾部通道闲着（实测：13 片全挤 tfds 要 41s，分散到三通道快得多）。
        # 只在前缀"同档"内轮转（qpt 类：tf 国内三通道互轮；火山永远在最后兜底），不打乱优先级。
        candidates = _rotate_within_tier(candidates)
        last_error = None
        _provider_skip_reset()
        failed_tags = set()   # 本请求内已被闸门拒过的 provider，避免同一 tag 重复等
        for entry in candidates:
            real_model, use_key, use_url, use_thinking = _resolve(entry)
            # ---- provider 并发闸：抢不到槽位立刻换下一个模型，绝不在上游白等 30s ----
            ptag = _provider_tag(entry)
            if _provider_skipped(ptag):
                continue
            if ptag in failed_tags:
                continue
            if _provider_cooldown(ptag):
                continue
            if not _provider_try_acquire(ptag):
                sys.stderr.write(f"[route] {entry} provider[{ptag or 'main'}] 并发已满({_provider_limit(ptag)[0]}路)，跳过该 provider 其余条目\n")
                failed_tags.add(ptag)
                continue
            try:
                # v3.5.0：同一模型原地退避重试。限流（rps/rpm/tpm）都是「等一下就能过」，
                # 直接切下一个模型等于把这一片白丢，单通道场景下必然掉条。
                retries = _entry_retries(ptag)
                # 本请求的 token 估算（prompt + 预期输出），用于 TPM 预算窗
                # 预算按「prompt + max_tokens」记账：多数厂商按 max_tokens 预扣配额，
                # 只算 prompt 会严重低估 → 5 路并发各自预约 16384 直接把窗口吃穿，
                # 表现为偶发 tpm 429 + 花 25s 重试。宁可本地多排几秒，也不要撞墙。
                _mt = int(_cfg("LLM_MAX_TOKENS", default="8192"))
                _est = _est_tokens(json.dumps(messages, ensure_ascii=False)) + _mt
                for attempt in range(retries):
                    if attempt == 0:
                        _bw = _provider_wait_budget(ptag, _est)
                        if _bw > 0.2:
                            sys.stderr.write(f"[route] provider[{ptag}] TPM 预算等待 {_bw:.1f}s\n")
                    # v3.4.0：控速率（不只是并发）。RPM/TPM 紧的通道靠这个节拍，否则批量分片必被 429。
                    _w = _provider_wait_pace(ptag)
                    if _w > 0.05:
                        sys.stderr.write(f"[route] provider[{ptag}] 节拍等待 {_w:.1f}s\n")
                    payload = {
                        "model": real_model,
                        "messages": messages,
                        "temperature": 0.1,
                        "max_tokens": int(_cfg("LLM_MAX_TOKENS", default="8192")),
                        "response_format": {"type": "json_object"},
                    }
                    # 关思考：DeepSeek V4 / 百炼部分模型默认开思考会吃光 max_tokens 导致空返回。
                    # kimi 系列 temperature 必须是 0.6（见 _resolve 对应 provider 配置）。
                    th = use_thinking
                    if _req_deep():
                        # 深度模式：允许按 provider 单独指定「开思考」的模型（小批量重质量场景）
                        deep_th = _cfg(f"LLM_{ptag.upper()}_THINKING_DEEP", default="") if ptag else ""
                        if deep_th:
                            th = deep_th
                    if th in ("enabled", "disabled"):
                        payload["thinking"] = {"type": th}
                    elif th == "kimi":
                        payload["temperature"] = 0.6
                        payload["thinking"] = {"type": "disabled"}
                    elif th == "qwen-no-think":
                        payload["enable_thinking"] = False
                    # v3.3.0：prompt 合并适配（TokenFuture 的 cn: 通道必须用这个）
                    payload = _apply_prompt_style(payload, ptag)
                    req = urllib.request.Request(
                        use_url,
                        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                        headers={
                            "Authorization": f"Bearer {use_key}",
                            "Content-Type": "application/json",
                        },
                        method="POST",
                    )
                    try:
                        with urllib.request.urlopen(req, timeout=_entry_timeout(ptag), context=_SSL_CTX) as resp:
                            result = json.loads(resp.read().decode("utf-8"))
                            _provider_on_success(ptag)   # 成功后清零该 provider 的连续失败计数
                            _pace_speed_up(ptag)         # 连续成功 → 节拍慢慢加回全速
                            self._json(200, result)
                            return
                    except urllib.error.HTTPError as e:
                        detail = e.read().decode("utf-8", "ignore")[:500]
                        last_error = (e.code, detail)
                        _record_route_error(entry, e.code, detail)
                        low = detail.lower()
                        # ---- 先判「限流」，再判「额度」----
                        # 坑：商汤把速率限流的 type 写成 quota_exceeded_error（body 里含 "quota"），
                        # 按关键词一刀切会把 rps exhausted 误判成"额度耗尽"→ 把整条主通道拉黑 30 分钟。
                        # 所以先按明确信号识别桶，识别出限流就绝不再走额度分支。
                        rate_bucket = None
                        if e.code == 429:
                            if "concurrency_limit" in low or "concurrency limit" in low:
                                rate_bucket = "conn"        # 上游账号级并发（TokenFuture）
                            elif any(k in low for k in ("tpm", "429001", "tokens per minute")):
                                rate_bucket = "tpm"         # 每分钟 token 窗口
                            elif any(k in low for k in (
                                    "rps exhausted", "rpm exhausted", "rps", "rpm",
                                    "rate_limit", "rate limit", "too many requests", "限流")):
                                rate_bucket = "rate"        # 每秒/每分钟请求数
                            else:
                                rate_bucket = "rate"        # 429 但形状不明：当限流处理（等一等就过）
                        quota_gone = rate_bucket is None and any(k in low for k in (
                            "quota", "insufficient", "balance", "exhausted", "expired",
                            "out of credit", "no credit", "额度", "余额", "欠费", "用尽", "已用完",
                            # 火山 SetLimitExceeded：账号对该模型达到自设用量上限、模型被暂停。
                            # message 含 "has reached the set usage limit ... model service has been paused"，
                            # 不加这两个词会被误判成"瞬时限流"→ 每轮都白撞一次（表现为 AI 未返回）。
                            "setlimitexceeded", "set usage limit", "has been paused", "model service has been paused"))
                        never_on = any(k in low for k in (
                            "not activated", "not enabled", "model not found", "does not exist",
                            "未开通", "未启用", "模型不存在"))
                        # 上游账号级并发限流（TokenFuture 等）：本地等不来，直接跳过该 provider 余下模型
                        if rate_bucket == "conn":
                            cool = _provider_start_cooldown(ptag)
                            sys.stderr.write(f"[route] {entry} 上游并发限流({ptag or 'main'})，跳过该 provider 余下模型并冷却 {cool}s\n")
                            _skip_provider_until(ptag)
                            break
                        # ---- 限流（rps / tpm）→ 原地退避重试同一模型 ----
                        # 商汤两种形态：code 8 rps exhausted（毫秒级返回）、
                        # 429001 / insufficient_quota "inference exceeds tpm/rpm limit"（挂约 20s 才返回）。
                        # tpm 是「每分钟 token 窗口」，一次 429 前后已耗掉 20s+，只补一次就够；
                        # rps 桶是毫秒级恢复，可以多试几次。
                        max_try = 2 if rate_bucket == "tpm" else retries
                        if rate_bucket and attempt + 1 < max_try:
                            adj = _pace_slow_down(ptag)   # AIMD：撞过就调慢，避免下一片继续撞
                            slp = _retry_sleep(ptag, attempt, rate_bucket)
                            sys.stderr.write(
                                f"[route] {entry} {rate_bucket} 限流 第{attempt + 1}次，{slp:.1f}s 后重试同一模型（节拍×{adj:.2f}）\n")
                            time.sleep(slp)
                            continue
                        if rate_bucket:
                            # 重试次数用尽仍是限流：只在本轮跳过，绝不写持久黑名单。
                            # 冷却要短：sn 是唯一主力通道，长冷却只会把请求推给同样限流的备用模型，
                            # 换来的是"更慢 + 判定口径变了"。
                            sys.stderr.write(f"[route] {entry} {rate_bucket} 限流（重试{retries}次仍失败），本轮跳过\n")
                            if ptag:
                                _PROVIDER_COOL[ptag] = time.time() + 3
                            break
                        if e.code == 429 or (e.code in (401, 403) and (quota_gone or never_on)):
                            _mark_dead(entry, f"HTTP {e.code}: {detail}")
                            sys.stderr.write(f"[route] {entry} 额度/权限不可用，拉黑 {DEAD_TTL_SEC}s 后自动复活\n")
                            break
                        # 其它上游错误（5xx 等）：同样跳过该模型，不让单次故障拖垮整轮
                        sys.stderr.write(f"[route] {entry} 上游 HTTP {e.code}，切下一个模型\n")
                        if ptag:   # 非主 provider 的 5xx 计入冷却退避
                            _provider_start_cooldown(ptag)
                        break
                    except Exception as e:
                        # 连接级故障（Broken pipe / 连接重置 / 超时 / DNS）
                        # 实测商汤网关在限流前后会直接掐连接（[Errno 32] Broken pipe），
                        # 这不是链路坏了，重发一次就好；之前一撞到就把整条通道冷却 60 秒，
                        # 结果同一批后面的十几片全部跳过主通道 → 整批失败。
                        last_error = (502, str(e))
                        _record_route_error(entry, "CONN", str(e))
                        if attempt + 1 < retries:
                            slp = min(1.5, _retry_sleep(ptag, attempt))
                            sys.stderr.write(f"[route] {entry} 连接中断（{str(e)[:40]}），{slp:.1f}s 后重发\n")
                            time.sleep(slp)
                            continue
                        sys.stderr.write(f"[route] {entry} 连接失败，切下一个模型: {e}\n")
                        # 非主 provider 的链路故障 → 短固定冷却（不再指数退避到几十分钟）
                        if ptag:
                            cool = _provider_start_cooldown(ptag, "rpm", fixed=True)
                            sys.stderr.write(f"[route] provider[{ptag}] 冷却 {cool}s\n")
                        break
            finally:
                _provider_release(ptag)
        status = last_error[0] if last_error else 429
        self._json(status, {
            "error": "ALL_MODELS_EXHAUSTED",
            "message": "模型池内所有模型均不可用，请补充免费额度或换新 key",
            "detail": last_error[1] if last_error else "",
        })

    def log_message(self, fmt, *args):
        # 静默日志，避免刷屏；错误仍输出
        if args and len(args) > 1 and str(args[1]).startswith(("4", "5")):
            sys.stderr.write("[proxy] %s\n" % (fmt % args))


class ReusableTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    # v3.5.0：默认 backlog 只有 5。前端一次并发 5-8 个分片 + 浏览器本身的长连接，
    # 超过 5 个同时建连就会被内核拒掉（表现为随机几个分片直接网络错误）。
    request_queue_size = 128


if __name__ == "__main__":
    configured = bool(API_KEY and not API_KEY.startswith("your_"))
    print(f"[bid-checker proxy] provider={PROVIDER} model={_active_model(MODEL_POOL)} verify_model={_active_model(VERIFY_POOL)} thinking={THINKING or '-'} key_configured={configured} port={PORT}")
    print(f"[bid-checker proxy] 自动路由={'开' if len(MODEL_POOL) > 1 else '关'} 初判池={len(MODEL_POOL)}个 核验池={len(VERIFY_POOL)}个 已拉黑={len(_load_dead())}个")
    if not configured:
        print("[bid-checker proxy] WARNING: .env 未配置 LLM_API_KEY，真实核验不可用（HTML 会走演示模式）")
    print(f"[bid-checker proxy] 本机打开 http://localhost:{PORT}/index.html；外网访问请用 http://<服务器公网IP>:{PORT}/index.html")
    print("[bid-checker proxy] 注意：监听 0.0.0.0 后，任何能访问该端口的人都能调用你的 API Key，务必用安全组限制来源 IP")
    # v3.3.0：后台主动探活（通道会时不时断开/降级，不能等用户请求撞上才发现）
    threading.Thread(target=_health_probe_loop, daemon=True).start()
    print(f"[bid-checker proxy] 主动探活={_cfg('LLM_HEALTH_INTERVAL', default='14400')}s/轮 目标={len(_provider_probe_targets())}个provider")
    with ReusableTCPServer(("0.0.0.0", PORT), Handler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n[bid-checker proxy] 已停止")
