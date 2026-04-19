# Güvenlik özeti ve kontrol listesi

Bu proje YouTube transkripti ve Google Gemini API kullanır. Aşağıdaki maddeler repoyu ve anahtarlarınızı korumaya yardımcı olur.

## API anahtarı

- [ ] **Asla** Gemini / Google API anahtarını `app.py` veya başka kaynak dosyaya yapıştırma; Git geçmişinde kalır.
- [ ] Gerçek anahtarları yalnızca ortam değişkeni veya Streamlit **Secrets** ile ver (`.streamlit/secrets.toml` yerel; repoda sadece `secrets.toml.example` tutulur).
- [ ] `git push` öncesi `git diff` ve `git status` ile yanlışlıkla eklenen `.env` / `secrets.toml` olmadığını doğrula.
- [ ] Anahtar sızdıysa [Google AI Studio](https://aistudio.google.com/apikey) üzerinden **iptal edip yenisini** oluştur.

## Bu repodaki `.gitignore`

Şunlar commit edilmez (örnek):

- Yerel özet önbelleği: `summary_cache.json`, `history.json`, kullanım logu `usage.log.jsonl`
- Gizli dosyalar: `.env`, `.streamlit/secrets.toml`
- Python önbelleği, sanal ortam, IDE/OS gürültüsü

`!.streamlit/secrets.toml.example` — örnek şablon repoda kalabilir (içinde gerçek anahtar yok).

## Dağıtım (Streamlit Cloud vb.)

- [ ] Üretimde uygulamayı **kimlik doğrulama** ile kısıtlamayı düşün (herkes kendi anahtarını girse bile kötüye kullanım riski azalır).
- [ ] HTTPS kullanan bir barındırıcı tercih et.
- [ ] Paylaşımlı bilgisayarda oturumu kapat; tarayıcıda anahtar **şifre alanında** görünse bile ekran paylaşımında sızabilir.

## Veri gizliliği

- [ ] Özet ve transkript Google sunucularına gider; kurum içi içerik için kurum politikasına uy.
- [ ] `history.json` / `summary_cache.json` hassas video başlıkları veya özet metni içerebilir; repoya **push etme** (`.gitignore` ile engellenir).

## Bağımlılıklar

- [ ] Düzenli `pip list` / güvenlik taraması (ör. `pip audit` varsa) ile bilinen zafiyetleri takip et.

---

Sorular için: proje sahibi veya güvenlik ekibi ile hizalanmış politika belgesine bakın.
