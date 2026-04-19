# YouTube Video Summarizer

**EN:** Turn captioned YouTube videos into structured summaries with Google Gemini — key moments, quizzes, action items, and more.

**TR:** Altyazılı YouTube videolarını Google Gemini ile yapılandırılmış özetlere dönüştürür: önemli anlar, mini sınav, aksiyon maddeleri ve benzeri bölümler.

Repo: [github.com/yusuferoglu52/youtube_video_summarizer](https://github.com/yusuferoglu52/youtube_video_summarizer)

## Özellikler

- YouTube URL veya video ID ile çalışır; altyazı/transkript yoksa uyarı verir.
- **Gemini** ile özet; yan panelden **API anahtarı** (oturum süresince), **çıktı dili** (Türkçe / İngilizce), uzunluk, format ve model seçimi.
- Uzun transkriptlerde parçalayıp birleştirerek özet üretir.
- Özet geçmişi ve önbellek dosyaları yerelde tutulur (API anahtarı dosyaya yazılmaz).

## Gereksinimler

- Python **3.10+** (Docker imajı **3.12** kullanır)
- [Google AI Studio](https://aistudio.google.com/apikey) veya Google Cloud üzerinden **Gemini API** anahtarı
- Videoda **erişilebilir altyazı / transkript** olmalı (otomatik veya kullanıcı yüklemesi)

## Kurulum

```bash
git clone https://github.com/yusuferoglu52/youtube_video_summarizer.git
cd youtube_video_summarizer
python -m venv .venv
```

Windows (PowerShell):

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

macOS / Linux:

```bash
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Tarayıcıda varsayılan olarak `http://localhost:8501` açılır.

## API anahtarı

- **Yerel:** Uygulama açıldığında yan paneldeki alana Gemini API anahtarını girin (yalnızca oturum belleğinde tutulur, repoya eklenmez).
- **Streamlit Cloud:** Proje kökündeki `.streamlit/secrets.toml.example` dosyasına bakın; panelde `GOOGLE_API_KEY` tanımlayın. Gerçek `secrets.toml` dosyasını **asla** Git’e commit etmeyin.

## Docker

```bash
docker build -t youtube-summarizer .
docker run --rm -p 8501:8501 youtube-summarizer
```

Anahtarı konteyner içinde Streamlit arayüzünden girebilir veya ortam değişkeni / gizli yönetimi ile sağlayabilirsiniz (dağıtımınıza göre).

## Güvenlik

API anahtarları, `.env` ve `secrets.toml` için kontrol listesi: [SECURITY.md](SECURITY.md).

## Lisans

Bu proje [MIT License](LICENSE) ile lisanslanmıştır.
