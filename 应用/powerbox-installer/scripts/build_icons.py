#!/usr/bin/env python3
"""Generate macOS (.icns), Windows (.ico + .syso), and web/favicon PNG icons for PowerBox 助手.

Renders the approved 4D design (Light Anodized Silver-Aluminum squircle + Factory.ai wireframe-pixel
Sony-Orange [PB] block + Charcoal wireframe [A] module) directly via macOS CoreGraphics vector geometry
at each native target resolution, then packages .icns (iconutil), .ico, and Win32 .syso (llvm-rc/cvtres).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[3]
INSTALLER = ROOT / 'release/powerbox-installer'
ASSETS_DIR = INSTALLER / 'assets'
WEB_DIR = INSTALLER / 'internal/web'
CMD_DIR = INSTALLER / 'cmd/powerbox-installer'
OUT_DIR = ROOT / 'output/运行/PowerBox/轻量迁移器'

ICNS_PATH = ASSETS_DIR / 'AppIcon.icns'
ICO_PATH = ASSETS_DIR / 'PowerBoxInstaller.ico'
SYSO_PATH = CMD_DIR / 'rsrc_windows_amd64.syso'
WEB_ICON_PATH = WEB_DIR / 'app_icon_128.png'
PREVIEW_PATH = OUT_DIR / 'icon-preview.png'

SWIFT_RENDERER = r'''
import Foundation
import AppKit
import CoreGraphics

let args = CommandLine.arguments
guard args.count == 4 else {
    fputs("usage: render <macIconsetDir> <winDir> <extraDir>\n", stderr)
    exit(2)
}

let macIconsetDir = args[1]
let winDir = args[2]
let extraDir = args[3]
let cs = CGColorSpace(name: CGColorSpace.sRGB)!

func color(_ hex: UInt32, alpha: CGFloat = 1.0) -> CGColor {
    let r = CGFloat((hex >> 16) & 0xFF) / 255.0
    let g = CGFloat((hex >> 8) & 0xFF) / 255.0
    let b = CGFloat(hex & 0xFF) / 255.0
    return CGColor(colorSpace: cs, components: [r, g, b, alpha])!
}

/// Superellipse (|x|^n + |y|^n = 1, n=4.75) matching Apple's continuous macOS icon squircle silhouette.
func squirclePath(in rect: CGRect, power n: Double = 4.75) -> CGPath {
    let path = CGMutablePath()
    let rx = Double(rect.width) / 2.0
    let ry = Double(rect.height) / 2.0
    let ox = Double(rect.midX)
    let oy = Double(rect.midY)
    let steps = 512
    for i in 0...steps {
        let t = (Double(i) / Double(steps)) * 2.0 * Double.pi
        let ct = cos(t), st = sin(t)
        let x = ox + rx * (ct >= 0 ? 1.0 : -1.0) * pow(abs(ct), 2.0 / n)
        let y = oy + ry * (st >= 0 ? 1.0 : -1.0) * pow(abs(st), 2.0 / n)
        if i == 0 { path.move(to: CGPoint(x: x, y: y)) }
        else { path.addLine(to: CGPoint(x: x, y: y)) }
    }
    path.closeSubpath()
    return path
}

let glyphP = ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."]
let glyphB = ["####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."]
let glyphA = [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"]

func drawPixelGlyph(
    _ cg: CGContext,
    rows: [String],
    originX: CGFloat,
    topY: CGFloat,
    ux: CGFloat,
    uy: CGFloat,
    hex: UInt32
) {
    cg.setFillColor(color(hex))
    for (rIdx, row) in rows.enumerated() {
        for (cIdx, ch) in row.enumerated() {
            if ch == "#" {
                cg.fill(CGRect(x: originX + CGFloat(cIdx) * ux, y: topY - CGFloat(rIdx + 1) * uy, width: ux, height: uy))
            }
        }
    }
}

func drawDotGrid(_ cg: CGContext, in rect: CGRect, step: CGFloat, dotSize: CGFloat, hex: UInt32, alpha: CGFloat) {
    cg.setFillColor(color(hex, alpha: alpha))
    var y = rect.minY + step * 0.5
    while y < rect.maxY {
        var x = rect.minX + step * 0.5
        while x < rect.maxX {
            cg.fill(CGRect(x: x - dotSize / 2, y: y - dotSize / 2, width: dotSize, height: dotSize))
            x += step
        }
        y += step
    }
}

func drawGrad(_ cg: CGContext, rect: CGRect, topHex: UInt32, bottomHex: UInt32) {
    let g = CGGradient(colorsSpace: cs, colors: [color(topHex), color(bottomHex)] as CFArray, locations: [0, 1])!
    cg.drawLinearGradient(g, start: CGPoint(x: rect.midX, y: rect.maxY), end: CGPoint(x: rect.midX, y: rect.minY), options: [])
}

/// Renders approved 4D icon natively at the requested pixel resolution.
func renderIcon4D(canvasSize: Int, bodyRatio: CGFloat, withShadow: Bool) -> CGImage {
    let rep = NSBitmapImageRep(
        bitmapDataPlanes: nil, pixelsWide: canvasSize, pixelsHigh: canvasSize,
        bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
        colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0
    )!
    NSGraphicsContext.saveGraphicsState()
    let gctx = NSGraphicsContext(bitmapImageRep: rep)!
    NSGraphicsContext.current = gctx
    let cg = gctx.cgContext
    cg.interpolationQuality = .high
    cg.setAllowsAntialiasing(true)
    cg.setShouldAntialias(true)

    let S = CGFloat(canvasSize)
    let body = S * bodyRatio
    let m = (S - body) / 2.0
    let yShift = withShadow ? S * 0.010 : 0.0
    let bodyRect = CGRect(x: m, y: m + yShift, width: body, height: body)
    let clip = squirclePath(in: bodyRect)

    if withShadow {
        cg.saveGState()
        cg.setShadow(offset: CGSize(width: 0, height: -S * 0.016), blur: S * 0.028, color: color(0x000000, alpha: 0.28))
        cg.addPath(clip)
        cg.setFillColor(color(0xEFEFE9))
        cg.fillPath()
        cg.restoreGState()
    }

    cg.saveGState()
    cg.addPath(clip)
    cg.clip()

    // Anodized silver-off-white aluminum body
    drawGrad(cg, rect: bodyRect, topHex: 0xF7F7F5, bottomHex: 0xE6E7E3)

    // Subtle engineering dot-grid (only at sizes >= 48px so 16/32px taskbar icons stay razor clean)
    if canvasSize >= 48 {
        drawDotGrid(cg, in: bodyRect, step: body / 16.0, dotSize: max(1.0, body * 0.0055), hex: 0x000000, alpha: 0.07)
    }

    // Center Factory.ai wireframe-pixel modules: solid Sony-orange [PB] + charcoal wireframe [A]
    let totalUnits: CGFloat = 21.8
    let ux = (body * 0.82) / totalUnits
    let uy = ux * 1.18
    let startX = bodyRect.midX - (totalUnits * ux) / 2.0
    let modH = 11.4 * uy
    let pbRect = CGRect(x: startX, y: bodyRect.midY - modH / 2.0, width: 14.2 * ux, height: modH)

    if canvasSize >= 64 {
        cg.saveGState()
        cg.setShadow(offset: CGSize(width: 0, height: -S * 0.007), blur: S * 0.014, color: color(0xD94506, alpha: 0.25))
        cg.setFillColor(color(0xED560B))
        cg.fill(pbRect)
        cg.restoreGState()
    }

    cg.saveGState()
    cg.clip(to: pbRect)
    drawGrad(cg, rect: pbRect, topHex: 0xF55E12, bottomHex: 0xDC4604)
    cg.restoreGState()

    let gTopY = bodyRect.midY + (7.0 * uy) / 2.0
    let pX = pbRect.midX - (11.2 * ux) / 2.0
    drawPixelGlyph(cg, rows: glyphP, originX: pX, topY: gTopY, ux: ux, uy: uy, hex: 0xFFFFFF)
    drawPixelGlyph(cg, rows: glyphB, originX: pX + 6.2 * ux, topY: gTopY, ux: ux, uy: uy, hex: 0xFFFFFF)

    let aBoxRect = CGRect(x: pbRect.maxX + 0.8 * ux, y: pbRect.minY, width: 6.8 * ux, height: modH)
    let lw = max(canvasSize <= 32 ? 1.0 : 1.5, ux * 0.65)
    cg.setFillColor(color(0x16181D, alpha: 0.04))
    cg.fill(aBoxRect)
    cg.setStrokeColor(color(0x181A1F, alpha: 0.74))
    cg.setLineWidth(lw)
    cg.stroke(aBoxRect.insetBy(dx: lw / 2, dy: lw / 2))
    drawPixelGlyph(cg, rows: glyphA, originX: aBoxRect.midX - 2.5 * ux, topY: gTopY, ux: ux, uy: uy, hex: 0x16181D)

    cg.restoreGState()

    // Crisp dark rim stroke so silver icon remains distinct on pure white surfaces
    cg.saveGState()
    cg.addPath(clip)
    cg.setStrokeColor(color(0x000000, alpha: 0.13))
    cg.setLineWidth(max(1.0, S * 0.004))
    cg.strokePath()
    cg.restoreGState()

    NSGraphicsContext.restoreGraphicsState()
    return rep.cgImage!
}

func savePNG(_ img: CGImage, to path: String) {
    let rep = NSBitmapImageRep(cgImage: img)
    guard let data = rep.representation(using: .png, properties: [:]) else {
        fputs("failed to encode png: \(path)\n", stderr)
        exit(1)
    }
    try! data.write(to: URL(fileURLWithPath: path))
}

// 1. macOS .iconset (render every size natively for maximum pixel sharpness)
let macSpecs: [(String, Int)] = [
    ("icon_16x16.png", 16),
    ("icon_16x16@2x.png", 32),
    ("icon_32x32.png", 32),
    ("icon_32x32@2x.png", 64),
    ("icon_128x128.png", 128),
    ("icon_128x128@2x.png", 256),
    ("icon_256x256.png", 256),
    ("icon_256x256@2x.png", 512),
    ("icon_512x512.png", 512),
    ("icon_512x512@2x.png", 1024),
]
var mac1024: CGImage?
for (name, sz) in macSpecs {
    let img = renderIcon4D(canvasSize: sz, bodyRatio: 824.0 / 1024.0, withShadow: sz >= 32)
    if sz == 1024 { mac1024 = img }
    savePNG(img, to: "\(macIconsetDir)/\(name)")
}

// 2. Windows multi-size PNGs (90% fill for crisp taskbar/Explorer presence)
for sz in [16, 32, 48, 64, 128, 256] {
    let img = renderIcon4D(canvasSize: sz, bodyRatio: 0.90, withShadow: sz >= 48)
    savePNG(img, to: "\(winDir)/win_\(sz).png")
}

// 3. In-app & Edge favicon (128x128 clean full-bleed squircle)
let web128 = renderIcon4D(canvasSize: 128, bodyRatio: 0.96, withShadow: false)
savePNG(web128, to: "\(extraDir)/app_icon_128.png")

// 4. Visual verification sheet on Light & Dark macOS backgrounds
let pw = 960, ph = 560
let pctx = CGContext(
    data: nil, width: pw, height: ph,
    bitsPerComponent: 8, bytesPerRow: 0, space: cs,
    bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
)!
pctx.interpolationQuality = .high
pctx.setFillColor(color(0xF4F5F7))
pctx.fill(CGRect(x: 0, y: ph / 2, width: pw, height: ph / 2))
pctx.setFillColor(color(0x181A1F))
pctx.fill(CGRect(x: 0, y: 0, width: pw, height: ph / 2))

let previewSizes = [220, 128, 64, 40, 24]
for baseY in [ph / 2, 0] {
    var curX = 64.0
    for sz in previewSizes {
        let d = Double(sz)
        let y = Double(baseY) + (Double(ph / 2) - d) / 2.0
        pctx.draw(mac1024!, in: CGRect(x: curX, y: y, width: d, height: d))
        curX += d + 56.0
    }
}
savePNG(pctx.makeImage()!, to: "\(extraDir)/icon-preview.png")
print("rendered 4D vector icons OK")
'''


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def build_ico(win_dir: Path, out_ico: Path) -> None:
    sizes = [16, 32, 48, 64, 128, 256]
    images = [(sz, (win_dir / f'win_{sz}.png').read_bytes()) for sz in sizes]

    header = struct.pack('<HHH', 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = bytearray()
    payload = bytearray()
    for sz, data in images:
        dim = 0 if sz >= 256 else sz
        entries += struct.pack('<BBBBHHII', dim, dim, 0, 0, 1, 32, len(data), offset)
        payload += data
        offset += len(data)
    out_ico.write_bytes(header + bytes(entries) + bytes(payload))


def build_windows_syso(ico_path: Path, out_syso: Path) -> None:
    llvm_bin = Path('/opt/homebrew/opt/llvm/bin')
    llvm_rc = llvm_bin / 'llvm-rc'
    llvm_cvtres = llvm_bin / 'llvm-cvtres'
    if not llvm_rc.is_file() or not llvm_cvtres.is_file():
        raise RuntimeError(f'Missing llvm-rc / llvm-cvtres under {llvm_bin}')

    with tempfile.TemporaryDirectory(prefix='pb-winres-') as tmp:
        tmp_dir = Path(tmp)
        shutil.copyfile(ico_path, tmp_dir / 'app.ico')
        rc_file = tmp_dir / 'rsrc.rc'
        res_file = tmp_dir / 'rsrc.res'
        rc_file.write_text('1 ICON "app.ico"\n', encoding='ascii')
        subprocess.run([str(llvm_rc), '/fo', str(res_file), str(rc_file)], cwd=tmp_dir, check=True)
        subprocess.run(
            [str(llvm_cvtres), '-machine:x64', f'-out:{out_syso}', str(res_file)],
            cwd=tmp_dir,
            check=True,
        )


def main() -> int:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # Remove obsolete raster source if left over from earlier icon draft
    old_source = ASSETS_DIR / 'PowerBoxInstaller-source.png'
    if old_source.exists():
        old_source.unlink()

    with tempfile.TemporaryDirectory(prefix='pb-icon-work-') as tmp:
        tmp_dir = Path(tmp)
        swift_file = tmp_dir / 'render.swift'
        swift_file.write_text(SWIFT_RENDERER, encoding='utf-8')
        iconset_dir = tmp_dir / 'AppIcon.iconset'
        win_dir = tmp_dir / 'win'
        extra_dir = tmp_dir / 'extra'
        for d in (iconset_dir, win_dir, extra_dir):
            d.mkdir()

        subprocess.run(
            ['swift', str(swift_file), str(iconset_dir), str(win_dir), str(extra_dir)],
            check=True,
        )

        subprocess.run(['iconutil', '-c', 'icns', str(iconset_dir), '-o', str(ICNS_PATH)], check=True)
        build_ico(win_dir, ICO_PATH)
        build_windows_syso(ICO_PATH, SYSO_PATH)
        shutil.copyfile(extra_dir / 'app_icon_128.png', WEB_ICON_PATH)
        shutil.copyfile(extra_dir / 'icon-preview.png', PREVIEW_PATH)

    summary = {
        'design': '4D-silver-aluminum-wireframe-pixel-PB-A',
        'macos_icns': {'path': str(ICNS_PATH.relative_to(ROOT)), 'bytes': ICNS_PATH.stat().st_size, 'sha256': sha256_file(ICNS_PATH)},
        'windows_ico': {'path': str(ICO_PATH.relative_to(ROOT)), 'bytes': ICO_PATH.stat().st_size, 'sha256': sha256_file(ICO_PATH)},
        'windows_syso': {'path': str(SYSO_PATH.relative_to(ROOT)), 'bytes': SYSO_PATH.stat().st_size, 'sha256': sha256_file(SYSO_PATH)},
        'web_icon_128': {'path': str(WEB_ICON_PATH.relative_to(ROOT)), 'bytes': WEB_ICON_PATH.stat().st_size, 'sha256': sha256_file(WEB_ICON_PATH)},
        'preview_sheet': str(PREVIEW_PATH.relative_to(ROOT)),
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
