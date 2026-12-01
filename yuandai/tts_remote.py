"""朗读放在另一台服务器上（例如甲骨文的永久免费服务器）：本机不开 VoxCPM2，显存腾出来。

他说：本机朗读占着显存，按需开关又要冷启动；想放到云端一直待命，又不想花钱 → 试甲骨文永久免费的 ARM 服务器（4 核、24 GB 内存，只有 CPU）。

怎么做：
- 远黛生成一个安装脚本（`setup_script`），里面带着这台服务器专用的密码（API Key）和证书。他创建服务器时把脚本贴进
  “初始化脚本”（或者 SSH 登录后 sudo bash 运行），服务器自己下载 llama.cpp 引擎和 VoxCPM2，开机自动运行朗读服务。
- 他把服务器的公网 IP 填回远黛。远黛用 HTTPS 连它，只认这张证书（自签的，钉死在远黛这边，别人冒充不了），
  每次请求带着密码。她的声音（参考录音）每句话都跟着请求发过去，服务器上不用做声音。
- 只有 CPU，比本机显卡慢得多：连上后测一次速度（`speed`）。说 1 秒话要超过 1 秒才合成得出来，打电话会一顿一顿的，
  这时打电话自动用 Edge 的声音，语音条照样用服务器（语音条不着急，晚一点发）。
- 服务器连不上时，和本机朗读没开好一样：先用 Edge 顶着，设置里写明为什么。

记在 data/voice/tts/remote.json：密码、证书和私钥（重新显示脚本用）、服务器地址、测到的速度。
"""
from __future__ import annotations

import base64
import json
import re
import secrets
import ssl
import time
from pathlib import Path

import httpx

PORT = 8443
ENGINE_TAG = "b12894"          # 服务器上用的 llama.cpp（b12535 起能跑 VoxCPM2；这一版有 ubuntu-arm64 / x64 的现成程序）
REPO = "ggml-org/VoxCPM2-GGUF"
FILES = (("VoxCPM2-Q8_0.gguf", 1565764064), ("mmproj-VoxCPM2-BF16.gguf", 2007741504))   # 和本机朗读用的同一套
CALL_RTF_MAX = 0.9             # 合成 1 秒声音最多花这么多秒，打电话才不会一顿一顿（留一点余量）
CALL_STEPS = 10                # 服务器上打电话少走几步（local_tts.QUALITIES 的“快”）：CPU 慢，先保证说得出来
SPEED_LINE = "嗯，我在呢。你今天过得怎么样呀？"
CHECK_EVERY = 30               # 隔多少秒看一眼服务器还在不在


def state_path(root: Path) -> Path:
    return Path(root) / "remote.json"


def load(root: Path) -> dict:
    try:
        d = json.loads(state_path(root).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(root: Path, d: dict) -> None:
    p = state_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def new_secret() -> dict:
    """这台服务器专用的密码、自签证书和私钥（远黛这边只认这张证书）。"""
    import datetime

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "yuandai-tts")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("yuandai-tts")]), critical=False)
            .sign(key, hashes.SHA256()))
    return {
        "key": secrets.token_urlsafe(24),
        "cert": cert.public_bytes(serialization.Encoding.PEM).decode("ascii"),
        "privkey": key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()).decode("ascii"),
        "made_at": round(time.time()),
    }


def setup_script(secret: dict) -> str:
    """在服务器上运行的安装脚本（Ubuntu 24.04，ARM 或 x86）。带着密码和证书：只给他看，别发给别人。"""
    files = "\n".join(f"get {n} {s}" for n, s in FILES)
    return _SCRIPT.replace("@TAG@", ENGINE_TAG).replace("@PORT@", str(PORT)).replace("@REPO@", REPO) \
        .replace("@FILES@", files).replace("@KEY@", secret["key"]) \
        .replace("@CERT@", secret["cert"].strip()).replace("@PRIVKEY@", secret["privkey"].strip())


def clean_host(text: str) -> str:
    """他填的服务器地址（“1.2.3.4”“https://1.2.3.4:8443/”“ubuntu@1.2.3.4”）→ 主机名；不像地址返回空。"""
    t = (text or "").strip()
    t = re.sub(r"^[a-z]+://", "", t, flags=re.I).split("/")[0].split("@")[-1]
    t = re.sub(r":\d+$", "", t).strip("[] ")
    return t if re.fullmatch(r"[0-9A-Za-z.\-:]{3,253}", t) else ""


def url_of(host: str, port: int | None = None) -> str:
    """port：一般不填（脚本里固定是 PORT）；测试时换成别的端口。"""
    return f"https://{host}:{port or PORT}" if host else ""


def ssl_context(cert: str) -> ssl.SSLContext:
    """只认这张自签证书（不看域名：证书本身就是钉死的那一张）。"""
    ctx = ssl.create_default_context(cadata=cert)
    ctx.check_hostname = False
    return ctx


def headers(key: str) -> dict:
    return {"Authorization": f"Bearer {key}"} if key else {}


def client(d: dict, timeout: float = 10, transport: httpx.BaseTransport | None = None) -> httpx.Client:
    if transport is not None:
        return httpx.Client(transport=transport, timeout=timeout, headers=headers(d.get("key", "")), trust_env=False)
    return httpx.Client(verify=ssl_context(d["cert"]), timeout=timeout, headers=headers(d.get("key", "")), trust_env=False)


def probe(d: dict, transport: httpx.BaseTransport | None = None) -> tuple[bool, str]:
    """服务器现在能不能朗读：(能不能, 不能的话为什么——给他看的话)。"""
    host = d.get("host", "")
    if not host:
        return False, "还没填朗读服务器的地址"
    try:
        with client(d, 8, transport) as http:
            r = http.get(url_of(host, d.get("port")) + "/health")
    except httpx.ConnectTimeout:
        return False, (f"连不上朗读服务器 {host}（等了 8 秒没回应）：多半是甲骨文控制台里还没放行 {PORT} 端口"
                       "（看设置里第 4 步），或者服务器关机了")
    except httpx.ConnectError as e:
        if "CERTIFICATE" in str(e).upper() or "SSL" in str(e).upper():
            return False, "朗读服务器的证书对不上：服务器上装的不是这次生成的脚本。重新生成脚本、在服务器上再运行一次"
        return False, (f"连不上朗读服务器 {host}：服务器可能还在安装（要下载约 3.6 GB，一般 10～20 分钟），"
                       "或者朗读服务没开起来")
    except httpx.HTTPError as e:
        return False, f"朗读服务器出错了（{type(e).__name__}）"
    if r.status_code == 503:
        return False, "朗读服务器正在加载模型（开机后要一两分钟）"
    if r.status_code != 200:
        return False, f"朗读服务器回了 {r.status_code}"
    return True, ""


def speed(d: dict, ref: Path | None = None, extra: dict | None = None,
          transport: httpx.BaseTransport | None = None) -> dict:
    """合成一句话测速度：{"rtf": 合成 1 秒声音花几秒, "secs": 一共花了几秒, "audio": 声音几秒}。出错时 {"error"}。"""
    from . import local_tts as lt
    body = {"input": SPEED_LINE, "response_format": "pcm16", "seed": 42, "flow_steps": CALL_STEPS,
            "n_predict": lt.max_frames("voxcpm2", SPEED_LINE), **(extra or {})}
    if ref is not None and Path(ref).is_file():
        body["speaker_ref_b64"] = base64.b64encode(Path(ref).read_bytes()).decode("ascii")
    t0 = time.monotonic()
    try:
        with client(d, 600, transport) as http:
            r = http.post(url_of(d.get("host", ""), d.get("port")) + "/tts", json=body)
            r.raise_for_status()
    except httpx.HTTPStatusError as e:
        code = e.response.status_code
        return {"error": "朗读服务器的密码不对（401）：重新生成脚本、在服务器上再运行一次" if code == 401
                else f"朗读服务器出错了（{code}）：{e.response.text[:160]}"}
    except httpx.HTTPError as e:
        return {"error": f"测速度时连不上朗读服务器（{type(e).__name__}）"}
    secs = time.monotonic() - t0
    rate = lt.rate_of(r.headers.get("content-type", ""))
    audio = len(r.content) / 2 / max(1, lt.channels_of(r.headers.get("content-type", ""))) / rate
    if audio < 0.5:
        return {"error": "朗读服务器没合成出声音"}
    return {"rtf": round(secs / audio, 2), "secs": round(secs, 1), "audio": round(audio, 1), "at": round(time.time())}


def call_ok(d: dict) -> tuple[bool, str]:
    """打电话能不能用服务器的声音（测过速度、够快）。"""
    rtf = d.get("rtf")
    if not isinstance(rtf, (int, float)):
        return False, "朗读服务器还没测过速度，打电话先用 Edge 的声音"
    if rtf > CALL_RTF_MAX:
        return False, (f"朗读服务器太慢（说 1 秒话要合成 {rtf:g} 秒），打电话会一顿一顿的，"
                       "所以打电话用 Edge 的声音；语音条照样用服务器")
    return True, ""


_SCRIPT = r"""#!/bin/bash
# 远黛的朗读服务器（VoxCPM2，只用 CPU）。远黛生成的，里面带着这台服务器专用的密码和证书：别发给别人。
# 两种用法：
#   1. 甲骨文创建服务器时，贴进“显示高级选项 → 管理 → 初始化脚本 → 粘贴 cloud-init 脚本”（开机自动装）；
#   2. 或者 SSH 登录服务器后：sudo bash yuandai-tts.sh
# 系统用 Ubuntu 24.04。装的过程记在 /var/log/yuandai-tts-setup.log；装好后朗读服务开机自动运行（yuandai-tts）。
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "请用 sudo 运行：sudo bash $0"; exit 1; }
exec > >(tee -a /var/log/yuandai-tts-setup.log) 2>&1
echo "== $(date) 开始安装远黛的朗读服务器"

TAG=@TAG@
PORT=@PORT@
DIR=/opt/yuandai-tts
case "$(uname -m)" in
  aarch64|arm64) ARCH=arm64 ;;
  x86_64|amd64) ARCH=x64 ;;
  *) echo "不支持这种处理器：$(uname -m)"; exit 1 ;;
esac
mkdir -p "$DIR/models"
cd "$DIR"

cat > key.txt <<'YUANDAI_EOF'
@KEY@
YUANDAI_EOF
cat > cert.pem <<'YUANDAI_EOF'
@CERT@
YUANDAI_EOF
cat > privkey.pem <<'YUANDAI_EOF'
@PRIVKEY@
YUANDAI_EOF
chmod 600 key.txt privkey.pem

export DEBIAN_FRONTEND=noninteractive
apt-get update -y || true
apt-get install -y curl ca-certificates tar libgomp1 || true

if [ ! -x "$DIR/llama/llama-server" ] || [ "$(cat "$DIR/llama/TAG" 2>/dev/null)" != "$TAG" ]; then
  echo "== 下载 llama.cpp $TAG（$ARCH）"
  curl -fL --retry 5 -o llama.tgz "https://github.com/ggml-org/llama.cpp/releases/download/$TAG/llama-$TAG-bin-ubuntu-$ARCH.tar.gz"
  rm -rf llama && mkdir llama && tar xzf llama.tgz -C llama --strip-components=1 && rm -f llama.tgz
  echo "$TAG" > llama/TAG
fi

get() {   # 文件名 字节数：下过、大小对就不再下
  local f="models/$1"
  if [ -f "$f" ] && [ "$(stat -c %s "$f")" = "$2" ]; then echo "== 已有 $1"; return 0; fi
  for h in https://huggingface.co https://hf-mirror.com; do
    echo "== 下载 $1（$h）"
    if curl -fL --retry 5 -C - -o "$f" "$h/@REPO@/resolve/main/$1" && [ "$(stat -c %s "$f")" = "$2" ]; then return 0; fi
    rm -f "$f"
  done
  echo "下载 $1 失败"; exit 1
}
@FILES@

id -u yuandai >/dev/null 2>&1 || useradd -r -s /usr/sbin/nologin yuandai
chown -R yuandai:yuandai "$DIR"

cat > /etc/systemd/system/yuandai-tts.service <<YUANDAI_EOF
[Unit]
Description=YuanDai TTS (VoxCPM2 on llama.cpp)
After=network-online.target
Wants=network-online.target

[Service]
User=yuandai
WorkingDirectory=$DIR/llama
ExecStart=$DIR/llama/llama-server -m $DIR/models/VoxCPM2-Q8_0.gguf --mmproj $DIR/models/mmproj-VoxCPM2-BF16.gguf --host 0.0.0.0 --port $PORT --api-key-file $DIR/key.txt --ssl-key-file $DIR/privkey.pem --ssl-cert-file $DIR/cert.pem -c 4096 -np 1 -t $(nproc) --alias yuandai-tts
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
YUANDAI_EOF
systemctl daemon-reload
systemctl enable yuandai-tts
systemctl restart yuandai-tts

# 甲骨文的 Ubuntu 自带的防火墙只放行 22 端口：放行朗读用的端口（控制台的“安全列表”也要放行，见远黛设置里的说明）
if command -v iptables >/dev/null 2>&1; then
  iptables -C INPUT -p tcp --dport "$PORT" -j ACCEPT 2>/dev/null || iptables -I INPUT 1 -p tcp --dport "$PORT" -j ACCEPT
  if command -v netfilter-persistent >/dev/null 2>&1; then netfilter-persistent save || true; fi
fi
if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then ufw allow "$PORT"/tcp || true; fi

echo "== $(date) 装好了：朗读服务在 $PORT 端口（HTTPS），开机自动运行。回到远黛的设置里填这台服务器的公网 IP。"
"""
