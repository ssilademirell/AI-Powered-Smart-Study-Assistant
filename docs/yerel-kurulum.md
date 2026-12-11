# Windows üzerinde yerel kurulum

Komutları `app.py` ve `requirements.txt` dosyalarının bulunduğu proje klasöründe PowerShell ile çalıştırın. Prototip Python 3.12 ile doğrulandı.

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Proje klasöründe bir `.env` dosyası oluşturun. Kendi Gemini anahtarınızı bu dosyaya kaydedin. `SECRET_KEY` tanımlarsanız oturum imzalaması için o değer kullanılır.

```dotenv
GEMINI_API_KEY=kendi_anahtariniz
```

Uygulamayı başlatın.

```powershell
.\.venv\Scripts\python.exe app.py
```

[Smart Study Assistant'ı tarayıcıda açın](http://127.0.0.1:5001/). SQLite veritabanı ilk açılışta proje klasöründe oluşur. Gemini anahtarını, veritabanını ve sanal ortamı yerel bilgisayarınızda tutun.

## İlk deneme

1. Bir test hesabıyla kayıt olun ve giriş yapın.
2. Bir ders oluşturun, metin içeren bir örnek PDF yükleyin ve dosyayı açın.
3. PDF'den Türkçe özet, bir soru-cevap ve beş soruluk quiz oluşturun.

Aktarımın kapsamı ve ekip iş bölümü [4 Aralık başlangıç notlarında](baslangic-notlari.md) yer alıyor.
