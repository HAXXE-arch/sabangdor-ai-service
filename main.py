from datetime import datetime, timedelta, timezone
from typing import List, Optional

import os
import time

import joblib
import pandas as pd
from dotenv import load_dotenv
from fastapi import FastAPI
from pydantic import BaseModel

load_dotenv()  # baca file .env (kunci API) kalau ada

try:
    from google import genai
    from google.genai import types
except ImportError:  # library belum terpasang -> fitur generatif otomatis mati
    genai = None

app = FastAPI(title="Layanan AI Sabangdor")

# --- muat model yang disimpan dari Colab ---
paket = joblib.load("model_prediksi_stok.pkl")
model = paket["model"]
FITUR = paket["fitur"]
RATA_ITEM = paket["rata_item"]
WIB = timezone(timedelta(hours=7))

# --- pengaturan fitur generatif (dibaca dari file .env) ---
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
LLM_TIMEOUT_DETIK = float(os.getenv("LLM_TIMEOUT_DETIK", "3"))

client = None
if genai is not None and GEMINI_API_KEY:
    client = genai.Client(
        api_key=GEMINI_API_KEY,
        http_options=types.HttpOptions(timeout=int(LLM_TIMEOUT_DETIK * 1000)),  # milidetik
    )


# --- bentuk data yang dikirim back-end (lihat docs/API_CONTRACT.md) ---
class Item(BaseModel):
    id: str
    name: str
    unit: str
    minStock: float
    stokAkhir: float
    keluar: float = 0
    category: Optional[str] = None


class Permintaan(BaseModel):
    items: List[Item]
    transactions: List[dict] = []


def prediksi_pemakaian(item: Item, hari_besok: int) -> float:
    # item baru yang belum ada di data latih: pakai pemakaian hari ini sebagai cadangan
    rata = RATA_ITEM.get(item.id, max(item.keluar, 0.01))
    x = pd.DataFrame([{
        "pakai_hari_ini": item.keluar,
        "stokAkhir": item.stokAkhir,
        "minStock": item.minStock,
        "hari_besok": hari_besok,
        "rata_item": rata,
    }])[FITUR]
    return max(float(model.predict(x)[0]), 0.0)


def kalimat_saran(item: Item, pakai: float, sisa_hari: float) -> str:
    if item.stokAkhir < item.minStock:
        return (f"Stok di bawah batas minimum, perkiraan habis sekitar {sisa_hari:.1f} hari "
                f"(pemakaian ±{pakai:.2f} {item.unit}/hari). Sebaiknya segera belanja.")
    return (f"Perkiraan habis sekitar {sisa_hari:.1f} hari "
            f"(pemakaian ±{pakai:.2f} {item.unit}/hari). Siapkan belanja dalam waktu dekat.")


def rangkai_dengan_llm(perlu):
    """Minta LLM merangkai kalimat saran dari angka hasil model.
    Mengembalikan (teks, status). teks = None kalau gagal, supaya pakai kalimat template."""
    if client is None or not perlu:
        status = "dilewati: client belum aktif atau tidak ada item yang perlu perhatian"
        print("LLM", status)
        return None, status
    baris = "\n".join(
        f"- {it.name}: stok {it.stokAkhir:g} {it.unit}, batas minimum {it.minStock:g}, "
        f"pemakaian ±{pakai:.2f} {it.unit}/hari, perkiraan habis {sisa:.1f} hari"
        for it, pakai, sisa in perlu[:6]
    )
    prompt = (
        "Data berikut dihitung oleh model prediksi stok. Tulis 2-3 kalimat saran belanja "
        "dalam bahasa Indonesia untuk owner bernama Michelle. Pakai angka persis seperti data, "
        "jangan menambah angka lain, dan urutkan dari yang paling mendesak.\n" + baris
    )
    mulai = time.time()
    try:
        r = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction="Anda asisten stok UMKM dimsum. Jawab singkat, praktis, tanpa format markdown."
            ),
        )
        durasi = time.time() - mulai
        teks = (r.text or "").strip()
        if not teks:
            status = f"membalas kosong setelah {durasi:.1f} detik, pakai template"
            print("LLM", status)
            return None, status
        status = f"berhasil dalam {durasi:.1f} detik"
        print("LLM", status)
        return teks, status
    except Exception as e:  # kuota habis, lambat, kunci salah, dll.
        status = f"gagal setelah {time.time() - mulai:.1f} detik, pakai template: {str(e)[:300]}"
        print("LLM", status)
        return None, status

@app.get("/")
def cek():
    return {"status": "ok", "model": paket["nama_model"], "generatif": client is not None}


@app.post("/recommendations")
def rekomendasi(req: Permintaan):
    besok = (datetime.now(WIB) + timedelta(days=1)).weekday()
    hasil = []
    for it in req.items:
        pakai = prediksi_pemakaian(it, besok)
        sisa = it.stokAkhir / max(pakai, 0.01)
        hasil.append((it, pakai, sisa))

    # perlu perhatian: di bawah batas minimum ATAU diperkirakan habis < 3 hari
    perlu = [h for h in hasil if h[0].stokAkhir < h[0].minStock or h[2] < 3]
    perlu.sort(key=lambda h: h[2])

    highlights = [{
        "id": it.id,
        "name": it.name,
        "currentStock": it.stokAkhir,
        "minStock": it.minStock,
        "unit": it.unit,
        "suggestion": kalimat_saran(it, pakai, sisa),
    } for it, pakai, sisa in perlu[:6]]

    if perlu:
        teratas = ", ".join(f"{it.name} (±{sisa:.1f} hari)" for it, _, sisa in perlu[:3])
        summary = (f"{len(perlu)} item perlu perhatian. Paling mendesak: {teratas}. "
                   f"Sebaiknya belanja item tersebut lebih dulu.")
    else:
        summary = "Semua item masih aman untuk beberapa hari ke depan."

    kalimat_llm, status_llm = rangkai_dengan_llm(perlu)
    if kalimat_llm:
        summary = kalimat_llm

    return {
        "source": "ai-gemini" if kalimat_llm else "ai-demo",
        "isDemoData": True,
        "generatedAt": datetime.now(WIB).isoformat(),
        "summary": summary,
        "highlights": highlights,
    }