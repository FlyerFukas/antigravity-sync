# Antigravity Sync

<p align="center">
  <img src=".github/kapak.gif" alt="Dosyalar ortak bir klasör üzerinden bir bilgisayardan ötekine geçiyor" width="100%">
</p>

[English](README.md)

**İki Google Antigravity hesabını ya da bilgisayarını çift yönlü eşler: konuşmalar, projeler, skill'ler ve ayarlar.**

Antigravity'yi iki hesapla ya da iki bilgisayarda kullanıyorsan konuşmaların ve ayarların ikiye bölünür. Bu betik onları ikisinin de ulaşabildiği bir klasörde (OneDrive, Google Drive, Dropbox ya da USB bellek) birleştirir.

## Kullanım

```bash
git clone https://github.com/FlyerFukas/antigravity-sync.git
cd antigravity-sync
python agsync.py --deneme      # önizleme, hiçbir şeyi değiştirmez
python agsync.py               # ortak klasörü seç ve eşle
```

Windows'ta `Esle.bat` dosyasına çift tıklaman da yeter. İkinci bilgisayarda ortak klasördeki `AntigravitySync` klasörünü açıp aynı betiği çalıştır. Python 3.9 ya da üstü gerekir, ek paket gerekmez.

## Eşlemeden önce

- `.env` ve `.git` dosyaları da kopyalanır. Ortak klasörü yalnız sen açabiliyor olmalısın.
- Google giriş dosyaları yalnız onay verirsen kopyalanır. İki girişi ayrı tutmak için `--kimlik-yok` kullan.
- Üzerine yazılan ya da silinen dosyalar 30 gün çöp klasöründe durur. Yine de ilk çalıştırmadan önce yedek al.

Bütün seçenekler: `python agsync.py -h`. Bağımsız bir araçtır, Google ile bağlantısı yoktur.

## Lisans

[MIT](LICENSE)
