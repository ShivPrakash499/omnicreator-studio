#!/usr/bin/env bash
# Builds and installs /Applications/OmniCreator Studio.app for one-click launch from macOS Applications & Spotlight.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
APP_NAME="OmniCreator Studio"
APP_BUNDLE="${1:-/Applications/${APP_NAME}.app}"
CONTENTS_DIR="${APP_BUNDLE}/Contents"
MACOS_DIR="${CONTENTS_DIR}/MacOS"
RESOURCES_DIR="${CONTENTS_DIR}/Resources"
PYTHON_BIN="${REPO_DIR}/.venv/bin/python"
if [[ ! -x "${PYTHON_BIN}" ]]; then
  PYTHON_BIN="$(command -v python3)"
fi

chmod +x "${REPO_DIR}/launch_studio_mac.sh"

mkdir -p "${MACOS_DIR}" "${RESOURCES_DIR}"

# 1. Generate high-DPI macOS AppIcon.icns using PIL + iconutil
TMP_ICON_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_ICON_DIR}"' EXIT
ICONSET_DIR="${TMP_ICON_DIR}/AppIcon.iconset"
mkdir -p "${ICONSET_DIR}"

"${PYTHON_BIN}" - "${ICONSET_DIR}" <<'PY'
import math
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

iconset = Path(sys.argv[1])
S = 1024
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

# Rich deep obsidian-indigo rounded squircle background
pad = 72
box = (pad, pad, S - pad, S - pad)
radius = 216

bg = Image.new("RGBA", (S, S), (0, 0, 0, 0))
px = bg.load()
for y in range(S):
    t = y / (S - 1)
    r = int(12 + 18 * t)
    g = int(20 + 28 * (1 - abs(t - 0.35)))
    b = int(42 + 46 * t)
    for x in range(S):
        tx = x / (S - 1)
        px[x, y] = (
            min(255, int(r + 16 * (1 - tx))),
            min(255, int(g + 12 * tx)),
            min(255, int(b + 24 * tx)),
            255,
        )

mask = Image.new("L", (S, S), 0)
md = ImageDraw.Draw(mask)
md.rounded_rectangle(box, radius=radius, fill=255)
img.paste(bg, (0, 0), mask)

# Subtle glowing ambient aura behind the central play-prism emblem
glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
gd = ImageDraw.Draw(glow)
gd.ellipse((200, 170, 740, 710), fill=(37, 99, 235, 115))
gd.ellipse((350, 340, 840, 830), fill=(245, 158, 11, 95))
glow = glow.filter(ImageFilter.GaussianBlur(radius=90))
img = Image.alpha_composite(img, Image.composite(glow, Image.new("RGBA", (S, S), (0, 0, 0, 0)), mask))

draw = ImageDraw.Draw(img)
# Outer hairline metallic border
draw.rounded_rectangle(box, radius=radius, outline=(96, 165, 250, 130), width=10)

# Concentric studio orbit rings
cx, cy = S // 2, S // 2
draw.ellipse((cx - 295, cy - 295, cx + 295, cy + 295), outline=(56, 189, 248, 160), width=14)
draw.ellipse((cx - 235, cy - 235, cx + 235, cy + 235), outline=(251, 191, 36, 130), width=8)

# Orbital spark nodes
for deg, col, rad in [(-38, (56, 189, 248, 255), 22), (142, (251, 191, 36, 255), 20), (52, (168, 85, 247, 240), 14)]:
    ang = math.radians(deg)
    ox = cx + int(295 * math.cos(ang))
    oy = cy + int(295 * math.sin(ang))
    draw.ellipse((ox - rad, oy - rad, ox + rad, oy + rad), fill=col)

# Golden-white cinematic play triangle with cyan rim
tri_outer = [(cx - 110, cy - 155), (cx - 110, cy + 155), (cx + 175, cy)]
draw.polygon(tri_outer, fill=(248, 250, 252, 255))
tri_accent = [(cx - 110, cy - 155), (cx + 38, cy - 72), (cx - 110, cy + 15)]
draw.polygon(tri_accent, fill=(56, 189, 248, 220))
tri_gold = [(cx - 110, cy + 15), (cx + 175, cy), (cx - 110, cy + 155)]
draw.polygon(tri_gold, fill=(251, 191, 36, 235))

sizes = [16, 32, 128, 256, 512]
for sz in sizes:
    img.resize((sz, sz), Image.Resampling.LANCZOS).save(iconset / f"icon_{sz}x{sz}.png")
    sz2 = sz * 2
    img.resize((sz2, sz2), Image.Resampling.LANCZOS).save(iconset / f"icon_{sz}x{sz}@2x.png")
PY

/usr/bin/iconutil -c icns "${ICONSET_DIR}" -o "${RESOURCES_DIR}/AppIcon.icns"

# 2. Write Info.plist
cat > "${CONTENTS_DIR}/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDevelopmentRegion</key>
    <string>en</string>
    <key>CFBundleDisplayName</key>
    <string>${APP_NAME}</string>
    <key>CFBundleExecutable</key>
    <string>OmniCreatorStudio</string>
    <key>CFBundleIconFile</key>
    <string>AppIcon</string>
    <key>CFBundleIdentifier</key>
    <string>com.omnicreator.studio</string>
    <key>CFBundleInfoDictionaryVersion</key>
    <string>6.0</string>
    <key>CFBundleName</key>
    <string>${APP_NAME}</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>2.0.0</string>
    <key>CFBundleVersion</key>
    <string>20261229</string>
    <key>LSMinimumSystemVersion</key>
    <string>12.0</string>
    <key>LSUIElement</key>
    <true/>
    <key>NSHighResolutionCapable</key>
    <true/>
</dict>
</plist>
EOF

# 3. Write executable stub pointing to the repo launcher (remove any legacy stub)
rm -f "${MACOS_DIR}/launch"
cat > "${MACOS_DIR}/OmniCreatorStudio" <<EOF
#!/usr/bin/env bash
export OMNICREATOR_REPO_DIR="${REPO_DIR}"
exec "${REPO_DIR}/launch_studio_mac.sh" "\$@"
EOF
chmod +x "${MACOS_DIR}/OmniCreatorStudio"

/usr/bin/plutil -lint "${CONTENTS_DIR}/Info.plist"
touch "${APP_BUNDLE}"

# Register bundle with macOS LaunchServices so Spotlight & Applications refresh icon immediately
LSREGISTER="/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
if [[ -x "${LSREGISTER}" ]]; then
  "${LSREGISTER}" -f "${APP_BUNDLE}" >/dev/null 2>&1 || true
fi

echo "✅ Installed ${APP_BUNDLE} -> ${REPO_DIR}/launch_studio_mac.sh"
