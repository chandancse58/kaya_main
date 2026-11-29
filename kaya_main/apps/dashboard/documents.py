"""
Helpers to generate printable barcodes, Tax Invoice PDFs, and 4x6 Shipping Label
PDFs for the Kaya Fashion Admin Panel.
"""

from __future__ import annotations

import io
import os
from pathlib import Path
from typing import Iterable

from django.conf import settings
from django.utils.html import escape
from PIL import Image, ImageDraw, ImageFont

# Standard Code 39 character encoding: 9 elements (bar, space, bar, space, bar, space, bar, space, bar)
# 'w' = wide (3 units), 'n' = narrow (1 unit). Inter-character gap = 1 narrow space.
_CODE39_TABLE = {
    "0": "nnnwwnwnn", "1": "wnnwnnnnw", "2": "nnwwnnnnw", "3": "wnwwnnnnn",
    "4": "nnnwwnnnw", "5": "wnnwwnnnn", "6": "nnwwwnnnn", "7": "nnnwnnwnw",
    "8": "wnnwnnwnn", "9": "nnwwnnwnn", "A": "wnnnnwnnw", "B": "nnwnnwnnw",
    "C": "wnwnnwnnn", "D": "nnnnwwnnw", "E": "wnnnwwnnn", "F": "nnwnwwnnn",
    "G": "nnnnnwwnw", "H": "wnnnnwwnn", "I": "nnwnnwwnn", "J": "nnnnwwwnn",
    "K": "wnnnnnnww", "L": "nnwnnnnww", "M": "wnwnnnnwn", "N": "nnnnwnnww",
    "O": "wnnnwnnwn", "P": "nnwnwnnwn", "Q": "nnnnnnwww", "R": "wnnnnnwwn",
    "S": "nnwnnnwwn", "T": "nnnnwnwwn", "U": "wwnnnnnnw", "V": "nwwnnnnnw",
    "W": "wwwnnnnnn", "X": "nwnnwnnnw", "Y": "wwnnwnnnn", "Z": "nwwnwnnnn",
    "-": "nwnnnnwnw", ".": "wwnnnnwnn", " ": "nwwnnnwnn", "$": "nwnwnwnnn",
    "/": "nwnwnnnwn", "+": "nwnnnwnwn", "%": "nnnwnwnwn", "*": "nwnnwnwnn",
}


def _sanitize_code39(value: str) -> str:
    cleaned = "".join(ch for ch in (value or "").upper() if ch in _CODE39_TABLE and ch != "*")
    return f"*{cleaned or 'ORDER'}*"


def _code39_modules(value: str) -> tuple[list[tuple[int, int]], int]:
    """Return list of (x_unit, width_units) black bars and total width in units."""
    encoded = _sanitize_code39(value)
    bars: list[tuple[int, int]] = []
    cursor = 0
    for idx, ch in enumerate(encoded):
        pattern = _CODE39_TABLE[ch]
        for elem_idx, sym in enumerate(pattern):
            w = 3 if sym == "w" else 1
            if elem_idx % 2 == 0:
                bars.append((cursor, w))
            cursor += w
        if idx < len(encoded) - 1:
            cursor += 1  # inter-character narrow space
    return bars, cursor


def render_code39_svg(value: str, height: int = 56, bar_unit: float = 2.0) -> str:
    """Return an inline SVG string for a scannable Code 39 barcode."""
    bars, total_units = _code39_modules(value)
    width = max(int(round(total_units * bar_unit)) + 16, 120)
    offset_x = 8.0
    rects = "".join(
        f'<rect x="{offset_x + x * bar_unit:.1f}" y="2" width="{w * bar_unit:.1f}" height="{height - 4}" fill="#111111"/>'
        for x, w in bars
    )
    safe_label = escape((value or "").upper())
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" height="{height}" role="img" aria-label="Barcode {safe_label}">'
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>{rects}</svg>'
    )


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    candidates = (
        [
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    max_width: int,
) -> list[str]:
    lines: list[str] = []
    for raw_line in (text or "").replace("\r", "").split("\n"):
        stripped = raw_line.strip()
        if not stripped:
            continue
        words = stripped.split()
        current = ""
        for word in words:
            trial = f"{current} {word}".strip()
            bbox = draw.textbbox((0, 0), trial, font=font)
            if bbox[2] - bbox[0] <= max_width or not current:
                current = trial
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)
    return lines


def _draw_barcode_pil(
    draw: ImageDraw.ImageDraw,
    value: str,
    x: int,
    y: int,
    target_width: int,
    height: int,
) -> None:
    bars, total_units = _code39_modules(value)
    scale = target_width / max(total_units, 1)
    for bx, bw in bars:
        x0 = int(round(x + bx * scale))
        x1 = max(x0 + 1, int(round(x + (bx + bw) * scale)))
        draw.rectangle([x0, y, x1, y + height], fill="#111111")


def _paste_brand_logo(canvas: Image.Image, x: int, y: int, max_height: int) -> int:
    """Paste logo-header.png onto canvas and return rendered width (0 if unavailable)."""
    logo_path = Path(settings.BASE_DIR) / "static" / "images" / "kaya" / "logo-header.png"
    if not logo_path.exists():
        return 0
    try:
        with Image.open(logo_path) as logo_raw:
            logo = logo_raw.convert("RGBA")
            ratio = max_height / max(logo.height, 1)
            new_w = max(1, int(round(logo.width * ratio)))
            resized = logo.resize((new_w, max_height), Image.Resampling.LANCZOS)
            canvas.paste(resized, (x, y), resized)
            return new_w
    except Exception:
        return 0


def _company_meta(site_setting) -> dict[str, str]:
    title = (getattr(site_setting, "site_title", None) or "Kaya Fashion").strip()
    addr = (getattr(site_setting, "address", None) or "").strip()
    city = (getattr(site_setting, "city", None) or "").strip()
    parts = [p for p in [addr, city if city.lower() not in addr.lower() else ""] if p]
    full_addr = ", ".join(parts) or "Badlapur (W), Thane, Maharashtra"
    email = (getattr(site_setting, "email", None) or "kayafashion_india@gmail.com").strip()
    phone = (getattr(site_setting, "contact_number", None) or "+91 8378936303").strip()
    return {"title": title, "address": full_addr, "email": email, "phone": phone}


def _money(val) -> str:
    return f"Rs. {float(val or 0):,.2f}"


def _text_right(
    draw: ImageDraw.ImageDraw,
    right_x: int,
    y: int,
    text: str,
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    fill: str = "#1f1a1c",
) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    draw.text((right_x - (bbox[2] - bbox[0]), y), text, font=font, fill=fill)


def _image_to_pdf_bytes(pages: Iterable[Image.Image], resolution: float) -> bytes:
    page_list = [p.convert("RGB") for p in pages]
    buf = io.BytesIO()
    page_list[0].save(
        buf,
        format="PDF",
        resolution=resolution,
        save_all=len(page_list) > 1,
        append_images=page_list[1:],
    )
    return buf.getvalue()


def generate_invoice_pdf(order, site_setting=None) -> bytes:
    """Render an A4 (150 DPI) Tax Invoice PDF for the given Order."""
    W, H = 1240, 1754
    MARGIN = 76
    BRAND = "#9e2343"
    INK = "#1f1a1c"
    MUTED = "#6c6367"
    BORDER = "#e2d9dc"
    SOFT = "#faf5f3"

    f_h1 = _load_font(34, bold=True)
    f_h2 = _load_font(26, bold=True)
    f_bold = _load_font(20, bold=True)
    f_reg = _load_font(19, bold=False)
    f_sm = _load_font(17, bold=False)
    f_sm_b = _load_font(17, bold=True)

    meta = _company_meta(site_setting)
    img = Image.new("RGB", (W, H), "#ffffff")
    draw = ImageDraw.Draw(img)

    # Top brand accent strip
    draw.rectangle([0, 0, W, 14], fill=BRAND)

    # Header: Company details left, Invoice metadata right
    y = 54
    logo_w = _paste_brand_logo(img, MARGIN, y, max_height=72)
    text_x = MARGIN + (logo_w + 22 if logo_w else 0)
    draw.text((text_x, y), meta["title"], font=f_h1, fill=BRAND)
    draw.text((text_x, y + 42), meta["address"], font=f_sm, fill=MUTED)
    draw.text((text_x, y + 66), f"{meta['email']}  |  {meta['phone']}", font=f_sm, fill=MUTED)

    _text_right(draw, W - MARGIN, y, "TAX INVOICE", font=f_h1, fill=INK)
    _text_right(draw, W - MARGIN, y + 42, f"Invoice #: INV-{order.order_number}", font=f_sm_b, fill=INK)
    _text_right(draw, W - MARGIN, y + 66, f"Order #: {order.order_number}", font=f_sm, fill=MUTED)
    _text_right(draw, W - MARGIN, y + 90, f"Date: {order.created_at.strftime('%d %b %Y, %I:%M %p')}", font=f_sm, fill=MUTED)

    y = 186
    draw.line([MARGIN, y, W - MARGIN, y], fill=BORDER, width=2)

    # Status strip
    y += 18
    draw.rounded_rectangle([MARGIN, y, W - MARGIN, y + 58], radius=8, fill=SOFT, outline=BORDER, width=1)
    pay_line = f"Payment: {order.payment_method_label} ({order.get_payment_status_display()})"
    status_line = f"Order Status: {order.get_order_status_display()}"
    courier_parts = [p for p in [order.courier_name, order.tracking_number] if p]
    ship_line = f"Courier / AWB: {' - '.join(courier_parts) if courier_parts else 'Pending Dispatch'}"
    draw.text((MARGIN + 18, y + 17), pay_line, font=f_sm_b, fill=INK)
    draw.text((MARGIN + 430, y + 17), status_line, font=f_sm_b, fill=INK)
    _text_right(draw, W - MARGIN - 18, y + 17, ship_line, font=f_sm, fill=MUTED)

    # Billing & Shipping Boxes
    y += 80
    col_w = (W - 2 * MARGIN - 28) // 2
    bill_lines = _wrap_text(draw, order.billing_address or "Not provided", f_sm, col_w - 32)[:7]
    ship_lines = _wrap_text(draw, order.shipping_address or "Not provided", f_sm, col_w - 32)[:7]
    box_h = max(len(bill_lines), len(ship_lines), 3) * 24 + 54

    for idx, (heading, lines) in enumerate([("BILLED TO", bill_lines), ("SHIPPED TO", ship_lines)]):
        bx = MARGIN + idx * (col_w + 28)
        draw.rounded_rectangle([bx, y, bx + col_w, y + box_h], radius=8, fill="#ffffff", outline=BORDER, width=1)
        draw.text((bx + 16, y + 14), heading, font=f_sm_b, fill=BRAND)
        draw.line([bx + 16, y + 40, bx + col_w - 16, y + 40], fill=BORDER, width=1)
        ly = y + 48
        for line in lines:
            draw.text((bx + 16, ly), line, font=f_sm, fill=INK)
            ly += 24

    # Items Table
    y += box_h + 30
    cols = [
        (MARGIN, 56, "#", "left"),
        (MARGIN + 56, 470, "Product Description", "left"),
        (MARGIN + 526, 175, "SKU", "left"),
        (MARGIN + 701, 130, "Rate", "right"),
        (MARGIN + 831, 90, "Qty", "center"),
        (MARGIN + 921, W - MARGIN - (MARGIN + 921), "Amount", "right"),
    ]
    draw.rectangle([MARGIN, y, W - MARGIN, y + 44], fill=INK)
    for cx, cw, title, align in cols:
        if align == "right":
            _text_right(draw, cx + cw - 12, y + 12, title, font=f_sm_b, fill="#ffffff")
        elif align == "center":
            bbox = draw.textbbox((0, 0), title, font=f_sm_b)
            draw.text((cx + (cw - (bbox[2] - bbox[0])) // 2, y + 12), title, font=f_sm_b, fill="#ffffff")
        else:
            draw.text((cx + 12, y + 12), title, font=f_sm_b, fill="#ffffff")
    y += 44

    items = list(order.items.all())
    for idx, item in enumerate(items, start=1):
        name_lines = _wrap_text(draw, item.product_name, f_sm, 446)[:2] or ["-"]
        row_h = max(46, len(name_lines) * 23 + 20)
        row_bg = "#ffffff" if idx % 2 else "#fcf9f8"
        draw.rectangle([MARGIN, y, W - MARGIN, y + row_h], fill=row_bg, outline=BORDER, width=1)
        draw.text((cols[0][0] + 12, y + 13), str(idx), font=f_sm, fill=MUTED)
        ny = y + 12
        for nl in name_lines:
            draw.text((cols[1][0] + 12, ny), nl, font=f_sm_b, fill=INK)
            ny += 23
        draw.text((cols[2][0] + 12, y + 13), (item.product_sku or "-")[:18], font=f_sm, fill=MUTED)
        _text_right(draw, cols[3][0] + cols[3][1] - 12, y + 13, _money(item.unit_price), font=f_sm, fill=INK)
        qty_s = str(item.quantity)
        qbox = draw.textbbox((0, 0), qty_s, font=f_sm)
        draw.text((cols[4][0] + (cols[4][1] - (qbox[2] - qbox[0])) // 2, y + 13), qty_s, font=f_sm, fill=INK)
        _text_right(draw, cols[5][0] + cols[5][1] - 12, y + 13, _money(item.total_price), font=f_sm_b, fill=INK)
        y += row_h

    # Totals Summary Box
    y += 26
    sum_x = W - MARGIN - 420
    summary_rows = [("Subtotal", _money(order.subtotal), INK)]
    if (order.discount_amount or 0) > 0:
        coupon_tag = f" ({order.coupon.code})" if getattr(order, "coupon", None) else ""
        summary_rows.append((f"Discount{coupon_tag}", f"-{_money(order.discount_amount)}", "#198754"))
    summary_rows.append(("Shipping Fee", _money(order.shipping_fee), INK))
    if (order.tax_amount or 0) > 0:
        summary_rows.append(("Tax (GST)", _money(order.tax_amount), INK))

    for label, val, color in summary_rows:
        draw.text((sum_x + 12, y), label, font=f_reg, fill=MUTED)
        _text_right(draw, W - MARGIN - 12, y, val, font=f_reg, fill=color)
        y += 32

    y += 6
    draw.rounded_rectangle([sum_x, y, W - MARGIN, y + 52], radius=8, fill=SOFT, outline=BRAND, width=2)
    draw.text((sum_x + 16, y + 12), "GRAND TOTAL", font=f_h2, fill=BRAND)
    _text_right(draw, W - MARGIN - 16, y + 12, _money(order.total_amount), font=f_h2, fill=BRAND)

    # Footer Signature & Thank You
    fy = H - 150
    draw.line([MARGIN, fy, W - MARGIN, fy], fill=BORDER, width=2)
    draw.text((MARGIN, fy + 24), "Thank you for shopping with Kaya Fashion!", font=f_bold, fill=INK)
    draw.text((MARGIN, fy + 54), "This is a computer-generated invoice and does not require a physical signature.", font=f_sm, fill=MUTED)
    _text_right(draw, W - MARGIN, fy + 24, f"For {meta['title']}", font=f_bold, fill=INK)
    _text_right(draw, W - MARGIN, fy + 54, "Authorised Signatory", font=f_sm, fill=MUTED)

    return _image_to_pdf_bytes([img], resolution=150.0)


def generate_label_pdf(order, site_setting=None) -> bytes:
    """Render a 4x6 inch (200 DPI -> 800x1200 px) Courier Shipping Label PDF."""
    W, H = 800, 1200
    M = 34
    INK = "#111111"
    MUTED = "#4b4b4b"
    BRAND = "#9e2343"

    f_title = _load_font(28, bold=True)
    f_big = _load_font(26, bold=True)
    f_bold = _load_font(20, bold=True)
    f_reg = _load_font(19, bold=False)
    f_sm = _load_font(16, bold=False)
    f_sm_b = _load_font(16, bold=True)

    meta = _company_meta(site_setting)
    img = Image.new("RGB", (W, H), "#ffffff")
    draw = ImageDraw.Draw(img)

    # Outer shipping label border
    draw.rectangle([16, 16, W - 16, H - 16], outline=INK, width=3)

    # Top Header Band
    y = 32
    logo_w = _paste_brand_logo(img, M, y, max_height=56)
    brand_x = M + (logo_w + 14 if logo_w else 0)
    draw.text((brand_x, y + 2), meta["title"].upper(), font=f_title, fill=BRAND)
    draw.text((brand_x, y + 34), f"Order #{order.order_number}", font=f_sm_b, fill=INK)

    # Payment Mode Box (PREPAID vs COD)
    is_cod = (order.payment_method_label or "").lower().startswith("cash") and order.payment_status != "PAID"
    badge_text = f"COD: {_money(order.total_amount)}" if is_cod else "PREPAID"
    badge_bg = INK if is_cod else "#ffffff"
    badge_fg = "#ffffff" if is_cod else INK
    bx0, by0, bx1, by1 = W - M - 235, y, W - M, y + 58
    draw.rectangle([bx0, by0, bx1, by1], fill=badge_bg, outline=INK, width=3)
    tbox = draw.textbbox((0, 0), badge_text, font=f_bold)
    draw.text(
        (bx0 + (235 - (tbox[2] - tbox[0])) // 2, by0 + (58 - (tbox[3] - tbox[1])) // 2 - 2),
        badge_text,
        font=f_bold,
        fill=badge_fg,
    )

    y = 108
    draw.line([16, y, W - 16, y], fill=INK, width=2)

    # Courier & Metadata Row
    y += 14
    courier_name = (order.courier_name or "STANDARD EXPRESS").upper()
    awb = (order.tracking_number or order.order_number).upper()
    total_qty = sum((it.quantity or 0) for it in order.items.all())
    draw.text((M, y), f"COURIER: {courier_name}", font=f_sm_b, fill=INK)
    _text_right(draw, W - M, y, f"DATE: {order.created_at.strftime('%d-%b-%Y')}", font=f_sm_b, fill=INK)
    y += 28
    draw.text((M, y), f"AWB / REF: {awb}", font=f_sm_b, fill=INK)
    _text_right(draw, W - M, y, f"PKGS: 1  |  QTY: {total_qty}", font=f_sm_b, fill=INK)

    # Barcode Section
    y += 38
    draw.line([16, y, W - 16, y], fill=INK, width=2)
    y += 16
    _draw_barcode_pil(draw, awb, M + 20, y, W - 2 * M - 40, 86)
    y += 94
    code_box = draw.textbbox((0, 0), awb, font=f_bold)
    draw.text(((W - (code_box[2] - code_box[0])) // 2, y), awb, font=f_bold, fill=INK)

    # DELIVER TO (Prominent Shipping Address)
    y += 34
    draw.line([16, y, W - 16, y], fill=INK, width=3)
    y += 16
    draw.rectangle([M, y, M + 150, y + 30], fill=INK)
    draw.text((M + 10, y + 4), "DELIVER TO:", font=f_sm_b, fill="#ffffff")
    y += 40
    ship_lines = _wrap_text(draw, order.shipping_address or "Customer Address Not Provided", f_big, W - 2 * M)[:6]
    for idx, line in enumerate(ship_lines):
        font_use = f_big if idx == 0 else f_reg
        draw.text((M, y), line, font=font_use, fill=INK)
        y += 34 if idx == 0 else 28

    # SHIP FROM (Return Address)
    y = max(y + 18, 635)
    draw.line([16, y, W - 16, y], fill=INK, width=2)
    y += 14
    draw.text((M, y), "SHIP FROM / RETURN TO:", font=f_sm_b, fill=MUTED)
    y += 24
    from_lines = _wrap_text(draw, f"{meta['title']}\n{meta['address']}\nPh: {meta['phone']}", f_sm, W - 2 * M)[:4]
    for line in from_lines:
        draw.text((M, y), line, font=f_sm, fill=INK)
        y += 22

    # PACKING SLIP TABLE
    y += 14
    draw.line([16, y, W - 16, y], fill=INK, width=2)
    y += 12
    draw.text((M, y), "ORDER CONTENTS", font=f_sm_b, fill=INK)
    _text_right(draw, W - M, y, "QTY", font=f_sm_b, fill=INK)
    y += 26
    draw.line([M, y, W - M, y], fill="#cccccc", width=1)
    y += 8

    for item in list(order.items.all())[:6]:
        if y > H - 110:
            break
        label_str = f"{item.product_sku} - {item.product_name}"
        if len(label_str) > 48:
            label_str = label_str[:45] + "..."
        draw.text((M, y), label_str, font=f_sm, fill=INK)
        _text_right(draw, W - M, y, str(item.quantity), font=f_sm_b, fill=INK)
        y += 25

    # Bottom Handling Banner
    draw.rectangle([16, H - 64, W - 16, H - 16], fill=INK)
    note = "HANDLE WITH CARE  •  DO NOT BEND  •  KAYA FASHION"
    nbox = draw.textbbox((0, 0), note, font=f_sm_b)
    draw.text(((W - (nbox[2] - nbox[0])) // 2, H - 50), note, font=f_sm_b, fill="#ffffff")

    return _image_to_pdf_bytes([img], resolution=200.0)
