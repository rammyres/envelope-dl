"""Envelope DL (220 x 110 mm) — remetente, destinatário e chancela dos Correios.

Servidor sem estado: configurações pessoais ficam no navegador (localStorage).
Execute:  python app.py   (ou docker compose up -d)
"""
import io
import json
import os
from pathlib import Path

from flask import Flask, render_template, request, send_file
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader

BASE = Path(__file__).resolve().parent
ASSETS = BASE / "assets"
# Fontes (BB Textos etc.) são montadas como volume; não são dados pessoais.
FONT_DIR = Path(os.environ.get("FONT_DIR", BASE / "fonts"))

PAGE_W, PAGE_H = 220 * mm, 110 * mm  # DL, paisagem

DEFAULTS = {
    # Remetente (impresso ao lado do logo pré-impresso)
    "sender_name": "",
    "sender_lines": "",
    "sender_x": 32.0,        # mm a partir da borda esquerda (logo pré-impresso termina ~38 mm)
    "sender_y": 11.0,        # mm a partir do topo
    "sender_size": 7.0,      # pt
    "sender_label": "Remetente",
    # Destinatário
    "rcpt_x": 10.0,          # mm da borda esquerda
    "rcpt_bottom": 10.0,     # mm da borda inferior (última linha)
    "rcpt_size": 10.0,       # pt
    "rcpt_max_width": 150.0, # mm — reduz a fonte se passar disso
    "rcpt_label": "Destinatário",
    # Chancela (dados pessoais ficam vazios: vêm do navegador do usuário)
    "chancela_on": True,
    "chancela_type": "carta",  # carta | sedex
    "contract": "",
    "dr": "",                # UF/DR, ex.: PI -> impresso como /DR-PI
    "contractor": "",
    "chancela_d": 35.0,      # Carta: diâmetro mm (modelo 3,5 x 3,5 cm)
    "chancela_right": 6.0,   # mm da borda direita
    "chancela_top": 7.0,     # mm do topo
    "sedex_w": 35.0,         # Sedex / Sedex 10 / PAC: largura mm (modelo 3,5 x 2,5 cm)
    "sedex_h": 25.0,         # altura mm
    "show_ar": True,
    # Saída
    "rotation": 0,           # 0 paisagem | 90 | 180 | 270
    "offset_x": 0.0,         # calibração da impressora (mm)
    "offset_y": 0.0,
    "show_guides": False,    # contorno do envelope p/ teste em papel comum
    # Verso do envelope (remetente)
    "verso_x": 10.0,         # mm da borda esquerda
    "verso_bottom": 12.0,    # mm da borda inferior (última linha)
    "verso_size": 10.0,      # pt
    "verso_rotation": 0,
    "verso_offset_x": 0.0,
    "verso_offset_y": 0.0,
    # AR (aviso de recebimento) — PDF separado
    "ar_w": 150.0,           # largura do formulário, mm (a página do PDF tem este tamanho)
    "ar_h": 100.0,           # altura, mm
    "ar_offset_x": 0.0,
    "ar_offset_y": 0.0,
}
ROT_KEYS = ("rotation", "verso_rotation")
SERVICES = {"carta": "Carta", "sedex": "SEDEX", "sedex10": "SEDEX 10", "pac": "PAC"}
FLOAT_KEYS = {k for k, v in DEFAULTS.items() if isinstance(v, float)}
BOOL_KEYS = {k for k, v in DEFAULTS.items() if isinstance(v, bool)}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 1 * 1024 * 1024


@app.after_request
def no_store(resp):
    # Nada de cache de PDFs/páginas com dados do usuário.
    resp.headers["Cache-Control"] = "no-store"
    return resp


# -------------------------------------------------------------------- fonts
FALLBACK_REGULAR = [
    "/usr/share/fonts/truetype/crosextra/Carlito-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
]
FALLBACK_BOLD = [
    "/usr/share/fonts/truetype/crosextra/Carlito-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]


def _register(path):
    path = Path(path)
    name = f"F_{path.stem}_{int(path.stat().st_mtime)}_{path.stat().st_size}"
    if name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(name, str(path)))
    return name


def resolve_fonts():
    """Retorna (regular, bold, origem). Prioriza fontes BB enviadas pelo usuário."""
    reg = bold = None
    custom = False
    for key in ("regular", "bold"):
        p = FONT_DIR / f"{key}.ttf"
        if p.exists():
            try:
                n = _register(p)
                custom = True
                if key == "regular":
                    reg = n
                else:
                    bold = n
            except Exception:
                pass
    if reg is None:
        for p in FALLBACK_REGULAR:
            if Path(p).exists():
                reg = _register(p)
                break
    if bold is None:
        for p in FALLBACK_BOLD:
            if Path(p).exists():
                bold = _register(p)
                break
    reg = reg or "Helvetica"
    bold = bold or ("Helvetica-Bold" if reg == "Helvetica" else reg)
    return reg, bold, custom


def fit_size(text, font, size, max_w):
    w = pdfmetrics.stringWidth(text, font, size)
    if w > max_w:
        size = size * max_w / w
    return size


# ---------------------------------------------------------------------- PDF
def logo_path():
    return ASSETS / "correios.png"


def chancela_width(s):
    return (s["chancela_d"] if s["chancela_type"] == "carta" else s["sedex_w"]) * mm


def _draw_logo(c, bold, cx, cy, w, fallback_size):
    lp = logo_path()
    if lp.exists():
        img = ImageReader(str(lp))
        iw, ih = img.getSize()
        h = w * ih / iw
        c.drawImage(img, cx - w / 2, cy - h / 2, w, h, mask="auto")
    else:
        c.setFont(bold, fallback_size)
        c.drawCentredString(cx, cy - fallback_size * 0.3, "Correios")


def draw_chancela(c, s, reg, bold):
    c.setLineWidth(0.9)
    c.setStrokeColorRGB(0, 0, 0)
    c.setFillColorRGB(0, 0, 0)
    contract = s["contract"].strip()
    dr = s["dr"].strip().upper()
    if contract and dr:
        contract += "/DR-" + dr
    contractor = s["contractor"].strip()
    kind = s["chancela_type"]

    if kind != "carta":
        # SEDEX / SEDEX 10: elipse; PAC: retângulo de cantos arredondados (3,5 x 2,5 cm)
        w, h = s["sedex_w"] * mm, s["sedex_h"] * mm
        x = PAGE_W - s["chancela_right"] * mm - w
        y = PAGE_H - s["chancela_top"] * mm - h
        cx, cy = x + w / 2, y + h / 2
        if kind == "pac":
            c.roundRect(x, y, w, h, min(w, h) * 0.22, stroke=1, fill=0)
        else:
            c.ellipse(x, y, x + w, y + h, stroke=1, fill=0)
        avail = w * 0.82
        title = SERVICES[kind]
        c.setFont(bold, fit_size(title, bold, h * 0.30, avail))
        c.drawCentredString(cx, cy + h * 0.10, title)
        if contract:
            c.setFont(reg, fit_size(contract, reg, h * 0.105, avail))
            c.drawCentredString(cx, cy - h * 0.06, contract)
        if contractor:
            c.setFont(bold, fit_size(contractor, bold, h * 0.105, avail))
            c.drawCentredString(cx, cy - h * 0.18, contractor)
        _draw_logo(c, bold, cx, cy - h * 0.34, w * 0.42, h * 0.1)
        return

    d = s["chancela_d"] * mm
    r = d / 2
    cx = PAGE_W - s["chancela_right"] * mm - r
    cy = PAGE_H - s["chancela_top"] * mm - r
    c.circle(cx, cy, r, stroke=1, fill=0)
    title = SERVICES["carta"].capitalize()
    c.setFont(bold, fit_size(title, bold, d * 0.21, d * 0.8))
    c.drawCentredString(cx, cy + r * 0.30, title)
    if contract:
        c.setFont(reg, fit_size(contract, reg, d * 0.075, d * 0.82))
        c.drawCentredString(cx, cy - r * 0.02, contract)
    if contractor:
        c.setFont(bold, fit_size(contractor, bold, d * 0.065, d * 0.82))
        c.drawCentredString(cx, cy - r * 0.22, contractor)
    _draw_logo(c, bold, cx, cy - r * 0.60, d * 0.5, d * 0.08)


def draw_ar(c, s, reg, bold):
    side = 5 * mm
    x = PAGE_W - s["chancela_right"] * mm - chancela_width(s) - 3 * mm - side
    y = PAGE_H - s["chancela_top"] * mm - side - 1 * mm
    c.setLineWidth(0.6)
    c.setStrokeColorRGB(0, 0, 0)
    c.setFillColorRGB(0, 0, 0)
    c.rect(x, y, side, side, stroke=1, fill=0)
    c.setFont(bold, 6.5)
    c.drawCentredString(x + side / 2, y + side / 2 - 2.2, "AR")


def draw_sender(c, s, reg, bold):
    size = s["sender_size"]
    leading = size * 1.28
    x = s["sender_x"] * mm
    y = PAGE_H - s["sender_y"] * mm
    c.setFillColorRGB(0, 0, 0)
    label = s["sender_label"].strip()
    if label:
        c.setFont(reg, size * 0.62)
        c.drawString(x, y, label)
        y -= leading
    if s["sender_name"].strip():
        c.setFont(bold, size)
        c.drawString(x, y, s["sender_name"].strip())
        y -= leading
    c.setFont(reg, size)
    for line in s["sender_lines"].splitlines():
        if line.strip():
            c.drawString(x, y, line.strip())
            y -= leading


def draw_recipient(c, s, block, reg, bold):
    lines = [l.strip() for l in block.splitlines() if l.strip()]
    if not lines:
        return
    size = s["rcpt_size"]
    max_w = s["rcpt_max_width"] * mm
    leading = size * 1.35
    x = s["rcpt_x"] * mm
    y = s["rcpt_bottom"] * mm + leading * (len(lines) - 1)
    c.setFillColorRGB(0, 0, 0)
    top_y = y
    for i, line in enumerate(lines):
        font = bold if i == 0 else reg
        fs = fit_size(line, font, size, max_w)
        c.setFont(font, fs)
        c.drawString(x, y, line)
        y -= leading
    label = s["rcpt_label"].strip()
    if label:
        c.setFont(reg, size * 0.62)
        c.drawString(x, top_y + leading * 0.95, label)


def draw_back(c, s, reg, bold):
    """Verso: bloco do remetente, ancorado no canto inferior esquerdo."""
    size = s["verso_size"]
    leading = size * 1.3
    lines = []
    if s["sender_name"].strip():
        lines.append((bold, s["sender_name"].strip()))
    lines += [(reg, l.strip()) for l in s["sender_lines"].splitlines() if l.strip()]
    if not lines:
        return
    x = s["verso_x"] * mm
    y = s["verso_bottom"] * mm + leading * (len(lines) - 1)
    top_y = y
    c.setFillColorRGB(0, 0, 0)
    for font, line in lines:
        c.setFont(font, size)
        c.drawString(x, y, line)
        y -= leading
    label = s["sender_label"].strip()
    if label:
        c.setFont(reg, size * 0.62)
        c.drawString(x, top_y + leading * 0.95, label)


def _orient(c, rot):
    if rot == 90:
        c.translate(PAGE_H, 0)
        c.rotate(90)
    elif rot == 270:
        c.translate(0, PAGE_W)
        c.rotate(-90)
    elif rot == 180:
        c.translate(PAGE_W, PAGE_H)
        c.rotate(180)


def _page(rot):
    return (PAGE_H, PAGE_W) if rot in (90, 270) else (PAGE_W, PAGE_H)


def _guides(c, s):
    if s["show_guides"]:
        c.setStrokeColorRGB(0.6, 0.6, 0.6)
        c.setLineWidth(0.3)
        c.setDash(2, 2)
        c.rect(0, 0, PAGE_W, PAGE_H)
        c.setDash()


def build_pdf(s, recipients, sides="front"):
    """sides: 'front' | 'back' | 'both' (frente e verso alternados, uma página por lado)."""
    reg, bold, _ = resolve_fonts()
    rot = int(s["rotation"]) % 360
    vrot = int(s["verso_rotation"]) % 360
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=_page(rot))
    c.setTitle("Envelope DL")
    c.setAuthor("Envelope DL")
    blocks = recipients or [""]
    for block in blocks:
        if sides in ("front", "both"):
            c.setPageSize(_page(rot))
            c.saveState()
            _orient(c, rot)
            c.translate(s["offset_x"] * mm, s["offset_y"] * mm)
            _guides(c, s)
            draw_sender(c, s, reg, bold)
            if s["chancela_on"]:
                draw_chancela(c, s, reg, bold)
                if s["show_ar"]:
                    draw_ar(c, s, reg, bold)
            draw_recipient(c, s, block, reg, bold)
            c.restoreState()
            c.showPage()
        if sides in ("back", "both"):
            c.setPageSize(_page(vrot))
            c.saveState()
            _orient(c, vrot)
            c.translate(s["verso_offset_x"] * mm, s["verso_offset_y"] * mm)
            _guides(c, s)
            draw_back(c, s, reg, bold)
            c.restoreState()
            c.showPage()
        if sides == "back":
            break  # verso é igual para todos: uma página basta, o usuário escolhe quantas cópias imprimir
    c.save()
    buf.seek(0)
    return buf


# ----------------------------------------------------------------------- AR
def draw_ar_form(c, s, block, reg, bold):
    """Aviso de Recebimento (AR) — layout em coordenadas da imagem de referência (650 x 435)."""
    W, H = s["ar_w"] * mm, s["ar_h"] * mm
    sx, sy = W / 650, H / 435
    k = s["ar_w"] / 150.0  # escala das fontes

    def X(px):
        return (px - 10) * sx

    def Y(py):
        return H - (py - 8) * sy

    def line(x1, y1, x2, y2, w=0.7, dash=None):
        c.setLineWidth(w)
        if dash:
            c.setDash(*dash)
        c.line(X(x1), Y(y1), X(x2), Y(y2))
        if dash:
            c.setDash()

    def text(x, y, txt, font=None, size=5.4, center=False, maxw=None):
        font = font or reg
        size *= k
        if maxw:
            size = fit_size(txt, font, size, maxw * sx)
        c.setFont(font, size)
        (c.drawCentredString if center else c.drawString)(X(x), Y(y), txt)

    c.setFillColorRGB(0, 0, 0)
    c.setStrokeColorRGB(0, 0, 0)

    # moldura e divisórias
    c.setLineWidth(1.3)
    c.rect(X(10), Y(443), 650 * sx, 435 * sy)
    line(50, 8, 50, 443, 0.8, (1.2, 1.2))          # linha pontilhada da área de cola
    line(50, 45, 660, 45)
    line(505, 82, 660, 82)
    line(50, 258, 660, 258)
    line(313, 296, 660, 296)
    line(50, 383, 660, 383)
    line(50, 411, 660, 411)
    line(505, 8, 505, 258)
    line(505, 296, 505, 443)
    line(313, 258, 313, 383)

    # área de cola
    c.saveState()
    c.translate(X(31), Y(226))
    c.rotate(90)
    c.setFont(bold, 5.6 * k)
    c.drawCentredString(0, -2, "(ÁREA DE COLA NO VERSO)")
    c.restoreState()

    # cabeçalho
    lp = logo_path()
    if lp.exists():
        img = ImageReader(str(lp))
        iw, ih = img.getSize()
        lw = 112 * sx
        c.drawImage(img, X(78), Y(27) - lw * ih / iw / 2, lw, lw * ih / iw, mask="auto")
    c.setFont("Helvetica-BoldOblique", 7.4 * k)
    c.drawString(X(210), Y(21), "AVISO DE")
    c.drawString(X(210), Y(33), "RECEBIMENTO")
    c.setFont(bold, 17 * k)
    c.drawString(X(360), Y(38), "AR")
    text(511, 20, "DATA DE POSTAGEM")
    text(511, 57, "UNIDADE DE POSTAGEM")
    text(582, 96, "CARIMBO", center=True)
    text(582, 105, "UNIDADE DE ENTREGA", center=True)

    # destinatário do objeto
    text(66, 58, "DESTINATÁRIO")
    y = 68
    for i, ln in enumerate([l.strip() for l in block.splitlines() if l.strip()][:5]):
        text(66, y, ln, font=bold if i == 0 else reg, size=6.2, maxw=425)
        y += 10.5

    # código de barras / nº de registro
    c.setLineWidth(0.6)
    c.setDash(1.5, 1.5)
    c.roundRect(X(148), Y(150), 270 * sx, 15 * sy, 2, stroke=1, fill=0)
    c.setDash()
    text(283, 145, "(CÓDIGO DE BARRAS OU Nº DE REGISTRO DO OBJETO)", size=5.2, center=True, maxw=262)

    # endereço de devolução do AR (remetente)
    text(66, 176, "ENDEREÇO PARA DEVOLUÇÃO DO AR")
    y = 187
    if s["sender_name"].strip():
        text(66, y, s["sender_name"].strip(), font=bold, size=6.2, maxw=425)
        y += 10.5
    for ln in s["sender_lines"].splitlines():
        if ln.strip():
            text(66, y, ln.strip(), size=6.2, maxw=425)
            y += 10.5

    # tentativas de entrega
    text(181, 270, "TENTATIVAS DE ENTREGA", font=bold, size=5.6, center=True)
    for n, yy in enumerate((304, 325, 346), start=1):
        text(66, yy, f"{n}ª", size=5.6)
        line(78, yy, 118, yy, 0.5)
        text(120, yy - 1, "/", size=5.6)
        line(126, yy, 164, yy, 0.5)
        text(166, yy - 1, "/", size=5.6)
        line(172, yy, 208, yy, 0.5)
        line(222, yy, 256, yy, 0.5)
        text(258, yy - 1, ":", size=5.6)
        line(264, yy, 292, yy, 0.5)
        text(294, yy, "h", size=5.6)

    text(316, 268, "OBSERVAÇÃO")

    # motivo de devolução
    text(409, 303, "MOTIVO DE DEVOLUÇÃO", font=bold, size=5.2, center=True)
    left = [("1", "Mudou-se"), ("2", "Endereço insuficiente"), ("3", "Não existe o número"),
            ("4", "Desconhecido"), ("9", "Outros")]
    right = [("5", "Recusado"), ("6", "Não procurado"), ("7", "Ausente"), ("8", "Falecido")]
    for col, items, x0 in ((0, left, 318), (1, right, 431)):
        for i, (num, label) in enumerate(items):
            yy = 316 + i * 15
            c.setLineWidth(0.5)
            c.rect(X(x0), Y(yy + 4), 9 * sx, 9 * sy)
            text(x0 + 4.5, yy + 1.2, num, font=bold, size=4.6, center=True)
            text(x0 + 14, yy + 1.5, label, size=5.0)

    text(511, 304, "RUBRICA E MATRÍCULA DO")
    text(511, 313, "CARTEIRO")

    # assinatura / entrega
    text(66, 393, "ASSINATURA DO RECEBEDOR")
    text(511, 393, "DATA DE ENTREGA")
    text(66, 421, "NOME LEGÍVEL DO RECEBEDOR")
    text(511, 421, "Nº DOC. DE IDENTIDADE")


def build_ar_pdf(s, recipients):
    reg, bold, _ = resolve_fonts()
    page = (s["ar_w"] * mm, s["ar_h"] * mm)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=page)
    c.setTitle("Aviso de Recebimento (AR)")
    for block in recipients or [""]:
        c.saveState()
        c.translate(s["ar_offset_x"] * mm, s["ar_offset_y"] * mm)
        draw_ar_form(c, s, block, reg, bold)
        c.restoreState()
        c.showPage()
    c.save()
    buf.seek(0)
    return buf


def split_blocks(text):
    text = (text or "").replace("\r\n", "\n").strip()
    if not text:
        return []
    return [b.strip() for b in text.split("\n\n") if b.strip()][:300]


# ---------------------------------------------------- configurações (cliente)
# O servidor NÃO guarda configurações: o navegador as mantém em localStorage e
# as envia junto com cada pedido de PDF. Aqui só validamos e aplicamos.
POSITIVE = {"sender_size", "rcpt_size", "verso_size", "rcpt_max_width", "chancela_d",
            "sedex_w", "sedex_h", "ar_w", "ar_h"}


def parse_settings(raw):
    s = dict(DEFAULTS)
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    for k, default in DEFAULTS.items():
        if k not in data:
            continue
        v = data[k]
        if isinstance(default, bool):
            s[k] = v is True or v == "true"
        elif isinstance(default, float):
            try:
                f = float(str(v).replace(",", "."))
            except ValueError:
                continue
            if f != f or abs(f) > 1000:
                continue
            s[k] = max(f, 1.0) if k in POSITIVE else f
        elif k in ROT_KEYS:
            s[k] = int(v) if str(v) in ("0", "90", "180", "270") else 0
        else:
            s[k] = str(v)[:600]
    if s["chancela_type"] not in SERVICES:
        s["chancela_type"] = "carta"
    return s


def _form_settings():
    s = parse_settings(request.form.get("settings", ""))
    if request.form.get("chancela_type") in SERVICES:
        s["chancela_type"] = request.form["chancela_type"]
    if "show_ar" in request.form or request.form.get("settings"):
        s["show_ar"] = "show_ar" in request.form
    return s


# ------------------------------------------------------------------- routes
@app.get("/")
def index():
    return render_template("index.html", page="index", defaults=DEFAULTS, services=SERVICES)


@app.get("/config")
def config():
    return render_template("config.html", page="config", defaults=DEFAULTS,
                           services=SERVICES, custom_fonts=resolve_fonts()[2])


@app.get("/healthz")
def healthz():
    return {"ok": True}


def _send(buf, name):
    return send_file(buf, mimetype="application/pdf",
                     as_attachment=request.args.get("download") == "1", download_name=name)


@app.post("/pdf")
def pdf():
    s = _form_settings()
    blocks = split_blocks(request.form.get("recipients", ""))
    if request.form.get("only_sender"):
        blocks = []
    sides = request.form.get("sides", "front")
    if sides not in ("front", "back", "both"):
        sides = "front"
    return _send(build_pdf(s, blocks, sides), "envelope-dl.pdf")


@app.post("/ar")
def ar_pdf():
    """AR gerado em separado do envelope: uma página por destinatário."""
    s = _form_settings()
    return _send(build_ar_pdf(s, split_blocks(request.form.get("recipients", ""))), "ar.pdf")


SAMPLE = ("ANTONIA APARECIDA DE LIMA RIBEIRO\n"
          "RUA EXPEDICIONARIOS BRASILEIROS, 1084 – BAIXA GRANDE\n57.307-295 ARAPIRACA – AL")


@app.post("/config/preview")
def config_preview():
    """Pré-visualiza com os valores ainda não salvos do formulário (enviados pelo navegador)."""
    s = parse_settings(request.form.get("settings", ""))
    if request.args.get("ar"):
        return send_file(build_ar_pdf(s, [SAMPLE]), mimetype="application/pdf")
    sides = request.args.get("sides", "front")
    if sides not in ("front", "back", "both"):
        sides = "front"
    return send_file(build_pdf(s, [SAMPLE], sides), mimetype="application/pdf")


if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 5888)))
