# Sabangdor AI Service

Layanan AI untuk aplikasi pencatatan dan pemantauan stok **Dimsum Mentai Sabangdor** (capstone Asah 2026, tim A26-CS282, jalur Gen AI).
Layanan ini memprediksi pemakaian stok tiap item, menghitung perkiraan sisa hari, lalu menyusun saran belanja untuk owner. Aplikasi web (full-stack) memanggilnya lewat satu endpoint REST.

URL layanan: `https://sabangdor-ai-service.onrender.com` (dokumentasi interaktif di `/docs`)

---

## 1. Masalah yang diselesaikan

Owner baru tahu stok menipis dari laporan manual di grup WhatsApp, sehingga barang bisa habis tanpa disadari. Model ini menjawab satu pertanyaan: **berapa hari lagi tiap item habis, dan mana yang harus dibeli lebih dulu?**

Cara kerjanya:

1. Model memprediksi **pemakaian besok** untuk tiap item.
2. `sisa hari = stok akhir ÷ prediksi pemakaian`.
3. Item yang stoknya di bawah batas minimum, atau diperkirakan habis kurang dari 3 hari, ditandai "perlu perhatian".
4. Angka tersebut dirangkai menjadi kalimat saran untuk owner oleh model generatif (Gemini). Jika layanan generatif gagal, dipakai kalimat template dari angka yang sama.

## 2. Sumber data

| Item | Keterangan |
|---|---|
| Dataset | `dataset_sintetis_sabangdor.csv`, dibuat tim Data Science (folder `DS output` di repo aplikasi) |
| Jenis data | **Sintetis** (kolom `jenisData` = `SINTETIS`), bukan data asli UMKM |
| Ukuran | 1.020 baris, 16 kolom, 17 item × 60 hari (1 Jan – 1 Mar 2026), tanpa data kosong |
| Alasan sintetis | Izin penggunaan data stok asli dari UMKM belum final saat pengerjaan |

Kolom yang dipakai: `tanggal`, `itemId`, `stokAkhir`, `minStock`, `pemakaian`. Data asli hanya akan dipakai jika izin dari UMKM sudah ada.

## 3. Pra-pemrosesan dan fitur

- Data diurutkan per item dan tanggal.
- **Target** = pemakaian hari berikutnya (`pemakaian` digeser satu hari ke depan). Baris terakhir tiap item dibuang karena tidak punya target, sehingga tersisa 1.003 baris.
- **Pembagian data berdasarkan waktu**: 14 hari terakhir sebagai data uji (238 baris), sisanya data latih (765 baris). Pembagian acak tidak dipakai agar model diuji seperti keadaan nyata, belajar dari masa lalu dan menebak ke depan.
- **Fitur** (semuanya tersedia saat API dipanggil oleh back-end):

| Fitur | Arti |
|---|---|
| `pakai_hari_ini` | pemakaian hari ini (`keluar` dari back-end) |
| `stokAkhir` | stok akhir hari ini |
| `minStock` | batas minimum item |
| `hari_besok` | hari dalam seminggu untuk besok (0 = Senin) |
| `rata_item` | rata-rata pemakaian item, dihitung **hanya dari data latih** |

## 4. Perbandingan model

Semua model dievaluasi pada data uji yang sama (238 baris, 14 hari terakhir).

- **MAE**: rata-rata selisih tebakan dengan kenyataan (makin kecil makin baik).
- **Kesalahan relatif**: selisih rata-rata tiap item dibagi pemakaian normal item itu, lalu dirata-ratakan. Dipakai karena item punya satuan dan skala berbeda (kg, pcs, pack), sehingga MAE mentah didominasi item bervolume besar.

| Model | MAE | Kesalahan relatif (%) |
|---|---|---|
| Pembanding 1: pemakaian hari ini | 13,433 | 46,8 |
| Pembanding 2: rata-rata item | 8,304 | 36,1 |
| **Linear Regression** | **8,211** | **35,9** |
| Random Forest (200 pohon) | 8,356 | 38,0 |

### Alasan pemilihan model

Aturan pemilihan ditetapkan sebelum melihat hasil: dari dua model pembelajaran mesin, dipilih yang **kesalahan relatifnya paling rendah**. Linear Regression terpilih (35,9% dibanding 38,0%) dan juga memiliki MAE terendah. Model ini juga ringan dan cepat disajikan lewat API.

**Catatan jujur:** Linear Regression hanya unggul tipis dari pembanding sederhana "rata-rata item" (35,9% vs 36,1%). Datanya sintetis dan pola pemakaiannya lemah, jadi sebagian besar kemampuan menebak berasal dari rata-rata per item. Hasil ini membuktikan alur (data, model, API, aplikasi) berjalan, **bukan** bahwa model akurat untuk kondisi nyata Sabangdor.

## 5. Percobaan awal yang tidak dipakai

Percobaan pertama memakai fitur riwayat: pemakaian 1–3 hari sebelumnya dan rata-rata 7 hari terakhir. Hasilnya pada data uji yang sama:

| Model | MAE | Kesalahan relatif (%) |
|---|---|---|
| Pembanding: rata-rata 7 hari | 8,580 | 37,7 |
| Linear Regression | 8,343 | 39,3 |
| Random Forest | 8,807 | 37,9 |

Fitur ini **tidak dipakai** karena saat integrasi diketahui back-end hanya mengirim kondisi hari ini (stok awal, masuk, keluar, stok akhir, batas minimum), tanpa riwayat pemakaian. Model yang tidak bisa menerima masukan dari aplikasi tidak berguna, sehingga model dilatih ulang dengan fitur pada bagian 3.

## 6. Hubungan dengan model tim Data Science

Tim DS menyediakan model klasifikasi risiko (Random Forest, kelas RENDAH/SEDANG/TINGGI; akurasi 91,67% menurut dokumentasi mereka). Label itu diturunkan dari aturan estimasi hari habis (di bawah 3 hari = TINGGI, 3–7 = SEDANG, 7 ke atas = RENDAH), sehingga model tersebut pada dasarnya mempelajari ulang rumus. Karena itu model DS tidak dibandingkan langsung dengan model regresi pemakaian di atas (jenis tugas dan metriknya berbeda). Dataset dan dokumentasi dari tim DS dipakai sebagai sumber data.

## 7. API

Base URL: `https://sabangdor-ai-service.onrender.com`

| Method | Path | Fungsi |
|---|---|---|
| GET | `/` | cek status layanan, nama model, dan apakah fitur generatif aktif |
| POST | `/recommendations` | menghasilkan rekomendasi belanja |

**Permintaan** (`POST /recommendations`):

```json
{
  "items": [
    {
      "id": "bb-7",
      "name": "Keju Topping",
      "unit": "pack",
      "minStock": 4,
      "stokAkhir": 3,
      "keluar": 1
    }
  ],
  "transactions": []
}
```

Field lain yang dikirim back-end (`category`, `stokAwal`, `masuk`, `tanggal`, `updatedAt`) diterima dan diabaikan. Payload yang bentuknya salah ditolak FastAPI dengan kode `422`.

**Respons** (`200`):

```json
{
  "source": "ai-gemini",
  "isDemoData": true,
  "generatedAt": "2026-12-17T19:03:23+07:00",
  "summary": "Halo Michelle, stok Keju Topping sudah di bawah batas minimum ...",
  "highlights": [
    {
      "id": "bb-7",
      "name": "Keju Topping",
      "currentStock": 3,
      "minStock": 4,
      "unit": "pack",
      "suggestion": "Stok di bawah batas minimum, perkiraan habis sekitar 3.0 hari (pemakaian ±1.00 pack/hari). Sebaiknya segera belanja."
    }
  ]
}
```

- `source`: `ai-gemini` jika kalimat `summary` dirangkai Gemini, `ai-demo` jika memakai kalimat template.
- `isDemoData`: selalu `true` selama model dilatih dari data sintetis.
- `highlights`: maksimal 6 item, diurutkan dari yang paling cepat habis. `suggestion` selalu berasal dari angka model, bukan dari LLM, sehingga angkanya konsisten.

Format ini mengikuti kontrak di `docs/API_CONTRACT.md` pada repo aplikasi.

## 8. Fitur generatif

- Library: `google-genai` (Gemini API).
- Peran LLM: **hanya merangkai kalimat** `summary` dari angka hasil model (stok, batas minimum, pemakaian, perkiraan hari habis). Prompt meminta angka dipakai persis seperti data.
- Cadangan: jika kunci tidak ada, kuota habis, atau panggilan gagal atau lambat, layanan memakai kalimat template dan tetap membalas `200`. Fitur pencatatan stok tidak pernah bergantung pada LLM.
- Batas waktu panggilan: 10 detik. Google menolak batas di bawah 10 detik (`400 INVALID_ARGUMENT: Minimum allowed deadline is 10s`). Back-end aplikasi menunggu paling lama 15 detik.

### Pemilihan model Gemini

| Model | Lingkungan | Hasil |
|---|---|---|
| `gemini-3.5-flash` | laptop | berhasil, ±5,7 detik |
| `gemini-3.5-flash` | Render (instance gratis) | gagal 4 kali, 9,2–9,9 detik, `504 DEADLINE_EXCEEDED` |
| `gemini-3.1-flash-lite` | laptop | ±1,4 detik (satu kali ukur) |
| `gemini-3.1-flash-lite` | Render (instance gratis) | berhasil, `source: ai-gemini` |

Model yang dipakai di produksi: `gemini-3.1-flash-lite`, dipilih karena jauh lebih cepat di server gratis. Nama model diatur lewat variabel lingkungan `GEMINI_MODEL`.

## 9. Konfigurasi dan menjalankan lokal

Variabel lingkungan (file `.env` secara lokal, **tidak** disimpan di repo):

| Variabel | Isi |
|---|---|
| `GEMINI_API_KEY` | kunci API Gemini (rahasia) |
| `GEMINI_MODEL` | nama model, contoh `gemini-3.1-flash-lite` |
| `LLM_TIMEOUT_DETIK` | batas waktu panggilan LLM, minimal `10` |

Menjalankan lokal (Python 3.11):

```bash
pip install -r requirements.txt
uvicorn main:app --reload
```

Buka `http://127.0.0.1:8000/docs` untuk mencoba endpoint. File model `model_prediksi_stok.pkl` memuat model, daftar fitur, rata-rata per item, dan versi scikit-learn. **Wajib `scikit-learn==1.6.1`** (versi yang sama dengan saat pelatihan); versi lain bisa gagal memuat model.

## 10. Deploy

Layanan berjalan di Render (instance gratis, Python 3):

- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
- Variabel: `GEMINI_API_KEY`, `GEMINI_MODEL`, `LLM_TIMEOUT_DETIK=10`, `PYTHON_VERSION=3.11.9`, `PYTHONUNBUFFERED=1`

Instance gratis "tidur" setelah 15 menit tanpa permintaan dan butuh sekitar 1 menit untuk bangun. **Sebelum demo atau tes dari website, buka URL layanan di browser dulu** sampai merespons.

URL lengkap yang dipasang di `AI_SERVICE_URL` pada back-end aplikasi: `https://sabangdor-ai-service.onrender.com/recommendations`

## 11. Keterbatasan

- Model dilatih dari **data sintetis**, belum divalidasi pada data nyata Sabangdor. Hasilnya hanya sedikit lebih baik dari pembanding sederhana (bagian 4).
- Nilai `keluar` dari aplikasi adalah pemakaian **sejauh hari berjalan** dan direset tiap hari baru (WIB). Jika rekomendasi dibuka pagi hari sebelum kru melapor sisa stok, `keluar` masih kecil dan prediksi lebih bergantung pada `rata_item`.
- Item baru yang belum ada di data latih memakai pemakaian hari ini sebagai pengganti `rata_item`.
- LLM bisa keliru menulis angka. Karena itu angka di `highlights` selalu dibuat dari template, bukan dari LLM, dan isi `summary` perlu dibandingkan dengan `highlights`.
- Instance gratis memiliki jeda bangun sekitar 1 menit, sehingga permintaan pertama setelah sepi bisa melewati batas waktu back-end dan aplikasi menampilkan saran template.

## 12. Struktur repo

```
main.py                   layanan FastAPI
model_prediksi_stok.pkl   model terlatih + metadata
requirements.txt          dependensi
README.md                 dokumen ini
```

## 13. Kredit

- Dataset sintetis dan dokumentasi model risiko: tim Data Science (Nabilla Rana Dafiah Fatin, Naufal Fadhilah).
- Aplikasi web dan back-end: tim Full-Stack (Qanitah Khaula Artyana, Aurellia Inez Naidabilah, Cantika Vioren Mahendra).
- Model prediksi pemakaian, API, dan fitur generatif: Teuku Zulfahri (AI Engineer).
