"""
Lector de Facturas - PDF e Imágenes
Extrae: nombre del archivo, empresa emisora, fecha y monto
Herramientas: pdfplumber (PDF con texto), pytesseract OCR (PDF escaneado / imágenes)
Sin APIs de pago.

Instalación previa:
    pip install pdfplumber pytesseract pillow pdf2image
    sudo apt install tesseract-ocr tesseract-ocr-spa   # Linux
    # Windows: instalar Tesseract desde https://github.com/UB-Mannheim/tesseract/wiki
"""

import os
import re
import sys
from pathlib import Path

import pdfplumber
import pytesseract
from PIL import Image, ImageFilter, ImageEnhance

# Para convertir páginas de PDF a imagen (PDF escaneados)
from pdf2image import convert_from_path

# ──────────────────────────────────────────────
# CONFIGURACIÓN
# ──────────────────────────────────────────────

# Si Tesseract no está en el PATH (común en Windows), descomenta y ajusta:
# pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

IDIOMA_OCR = "spa+eng"   # español + inglés (más robusto para facturas peruanas)
EXTENSIONES_IMAGEN = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp"}
EXTENSIONES_PDF   = {".pdf"}


# ──────────────────────────────────────────────
# EXTRACCIÓN DE TEXTO
# ──────────────────────────────────────────────

def preprocesar_imagen(img: Image.Image) -> Image.Image:
    """Mejora la imagen para que el OCR sea más preciso."""
    img = img.convert("L")                              # escala de grises
    img = ImageEnhance.Contrast(img).enhance(2.0)       # más contraste
    img = img.filter(ImageFilter.SHARPEN)               # nitidez
    return img


def texto_de_imagen(ruta: str) -> str:
    """Extrae texto de una imagen usando OCR."""
    img = Image.open(ruta)
    img = preprocesar_imagen(img)
    config = "--oem 3 --psm 6"   # PSM 6 = bloque de texto uniforme (bueno para facturas)
    return pytesseract.image_to_string(img, lang=IDIOMA_OCR, config=config)


def texto_de_pdf(ruta: str) -> str:
    """
    Intenta extraer texto digital del PDF con pdfplumber.
    Si el PDF está escaneado (sin texto), recurre a OCR página por página.
    """
    texto_total = ""

    with pdfplumber.open(ruta) as pdf:
        for pagina in pdf.pages:
            t = pagina.extract_text()
            if t:
                texto_total += t + "\n"

    # Si pdfplumber no encontró texto → PDF escaneado → OCR
    if len(texto_total.strip()) < 30:
        print("  ⚠  PDF sin texto digital detectado → aplicando OCR...")
        imagenes = convert_from_path(ruta, dpi=250)
        for img in imagenes:
            img = preprocesar_imagen(img)
            config = "--oem 3 --psm 6"
            texto_total += pytesseract.image_to_string(img, lang=IDIOMA_OCR, config=config) + "\n"

    return texto_total


def obtener_texto(ruta: str) -> str:
    """Enruta la extracción según el tipo de archivo."""
    ext = Path(ruta).suffix.lower()
    if ext in EXTENSIONES_PDF:
        return texto_de_pdf(ruta)
    elif ext in EXTENSIONES_IMAGEN:
        return texto_de_imagen(ruta)
    else:
        raise ValueError(f"Formato no soportado: {ext}")


# ──────────────────────────────────────────────
# PATRONES DE EXTRACCIÓN
# ──────────────────────────────────────────────

# ── Empresa emisora ──
PATRONES_EMPRESA = [
    # Línea después de "Señor(es):" o "Cliente:"  → empresa receptora, NO emisora;
    # La emisora suele estar al inicio del documento o encima del RUC.
    r"(?:Razón\s+Social|Empresa|Emisor|Proveedor)[:\s]+([A-ZÁÉÍÓÚÑ][^\n]{3,60})",
    r"^([A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑA-Za-z\s\.,&]{5,50}(?:S\.A\.C\.?|S\.R\.L\.?|E\.I\.R\.L\.?|SAC|SRL|EIRL|S\.A\b))",
    # Nombre en mayúsculas antes del RUC
    r"([A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑ\s]{5,50})\s*\n.*?RUC",
]

# ── Número/nombre de la factura ──
PATRONES_NUMERO = [
    r"(?:Factura|Boleta|Nota de Venta|Recibo)\s+(?:N[°º\.:]?\s*)?([A-Z0-9]{1,4}[-–]\s*\d{4,8})",
    r"(?:FACTURA|BOLETA|COMPROBANTE)\s+(?:ELECTR[ÓO]NICA\s+)?(?:N[°º\.:]?\s*)?([A-Z0-9]{1,4}[-–]\s*\d{4,8})",
    r"\b([BF]\d{3}[-–]\d{4,8})\b",          # formato peruano: F001-000123
    r"(?:N[°º]\s*|N[úu]mero\s*:?\s*)([A-Z0-9]{2,6}[-–]\d{4,8})",
]

# ── Fecha ──
PATRONES_FECHA = [
    r"(?:Fecha\s+(?:de\s+)?(?:Emisi[oó]n|Factura|Boleta|Documento)?[:\s]+)"
    r"(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})",
    r"(\d{1,2}\s+de\s+(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|"
    r"septiembre|octubre|noviembre|diciembre)\s+(?:de\s+)?\d{4})",
    r"\b(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\b",
    r"\b(\d{4}[-/]\d{2}[-/]\d{2})\b",
]

# ── Monto total ──
PATRONES_MONTO = [
    r"(?:IMPORTE\s+TOTAL|TOTAL\s+A\s+PAGAR|TOTAL\s+FACTURA|PRECIO\s+TOTAL|"
    r"Importe\s+Total|Total\s+a\s+Pagar|TOTAL)[:\s]+S/\.?\s*([\d,\. ]+)",
    r"(?:TOTAL|Total)[:\s]+\$?\s*S?/?\s*([\d]{1,3}(?:[.,]\d{3})*(?:[.,]\d{2}))",
    r"S/\.?\s*([\d]{1,3}(?:[,\.]\d{3})*[,\.]\d{2})\s*$",
    r"\$\s*([\d]{1,3}(?:[,\.]\d{3})*[,\.]\d{2})",
]


def buscar_patron(texto: str, patrones: list, flags=re.IGNORECASE | re.MULTILINE) -> str:
    """Prueba cada patrón en orden y devuelve la primera coincidencia."""
    for patron in patrones:
        match = re.search(patron, texto, flags)
        if match:
            return match.group(1).strip()
    return "No encontrado"


# ──────────────────────────────────────────────
# EXTRACCIÓN PRINCIPAL
# ──────────────────────────────────────────────

def extraer_datos_factura(ruta: str) -> dict:
    """Procesa un archivo y devuelve los datos extraídos."""
    nombre_archivo = Path(ruta).name
    print(f"\n📄 Procesando: {nombre_archivo}")

    try:
        texto = obtener_texto(ruta)
    except Exception as e:
        return {
            "archivo": nombre_archivo,
            "empresa_emisora": f"ERROR: {e}",
            "numero_factura": "—",
            "fecha": "—",
            "monto_total": "—",
        }

    # Descomentar para depurar el texto extraído:
    # print("── TEXTO CRUDO ──\n", texto[:800])

    empresa  = buscar_patron(texto, PATRONES_EMPRESA)
    numero   = buscar_patron(texto, PATRONES_NUMERO)
    fecha    = buscar_patron(texto, PATRONES_FECHA)
    monto    = buscar_patron(texto, PATRONES_MONTO)

    return {
        "archivo":         nombre_archivo,
        "empresa_emisora": empresa,
        "numero_factura":  numero,
        "fecha":           fecha,
        "monto_total":     monto,
    }


def imprimir_resultado(datos: dict):
    ancho = 55
    print("─" * ancho)
    print(f"  📁 Archivo       : {datos['archivo']}")
    print(f"  🏢 Empresa       : {datos['empresa_emisora']}")
    print(f"  🔢 N° Factura    : {datos['numero_factura']}")
    print(f"  📅 Fecha         : {datos['fecha']}")
    print(f"  💰 Monto Total   : {datos['monto_total']}")
    print("─" * ancho)


def guardar_csv(resultados: list, salida: str = "facturas_extraidas.csv"):
    """Guarda todos los resultados en un CSV."""
    import csv
    campos = ["archivo", "empresa_emisora", "numero_factura", "fecha", "monto_total"]
    with open(salida, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=campos)
        writer.writeheader()
        writer.writerows(resultados)
    print(f"\n✅ Resultados guardados en: {salida}")


# ──────────────────────────────────────────────
# PUNTO DE ENTRADA
# ──────────────────────────────────────────────

def procesar(rutas: list) -> list:
    """Recibe una lista de rutas (archivos o carpetas) y procesa todo."""
    archivos = []
    for ruta in rutas:
        p = Path(ruta)
        if p.is_dir():
            # Procesar toda la carpeta
            for ext in EXTENSIONES_PDF | EXTENSIONES_IMAGEN:
                archivos.extend(p.glob(f"*{ext}"))
                archivos.extend(p.glob(f"*{ext.upper()}"))
        elif p.is_file():
            archivos.append(p)
        else:
            print(f"⚠ No encontrado: {ruta}")

    if not archivos:
        print("❌ No se encontraron archivos para procesar.")
        return []

    resultados = []
    for archivo in archivos:
        datos = extraer_datos_factura(str(archivo))
        imprimir_resultado(datos)
        resultados.append(datos)

    return resultados


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        print("\nUso:")
        print("  python lector_facturas.py factura.pdf")
        print("  python lector_facturas.py foto_factura.jpg")
        print("  python lector_facturas.py ./carpeta_facturas/")
        print("  python lector_facturas.py f1.pdf f2.jpg f3.png")
        sys.exit(0)

    rutas = sys.argv[1:]
    resultados = procesar(rutas)

    if len(resultados) > 1:
        guardar_csv(resultados)