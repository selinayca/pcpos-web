# PCPOS Web Lisans ve Bayi Yönetim Sistemi

Bu proje, mevcut `pcpos` masaüstü ürününe bağlı çalışan merkezi bir SaaS lisans altyapısıdır.

## Hedef

- Lisans üretimi, aktivasyon, doğrulama
- Bayi -> Müşteri -> Lisans hiyerarşisi
- Aylık/yıllık abonelik yönetimi
- Ödeme webhook ile otomatik lisans aktifleştirme
- PCPOS istemcisi için güvenli `/verify-license` API

## Klasör Yapısı

- `backend`: FastAPI + PostgreSQL tabanlı servis
- `docs`: teknik mimari ve akış şemaları
- `frontend`: dashboard başlangıç iskeleti notları

## Hızlı Başlangıç

1. `backend/.env.example` dosyasını `.env` olarak kopyalayın.
2. PostgreSQL başlatın (`docker-compose.yml`).
3. `backend/sql/init.sql` çalıştırın.
4. `backend` içinde FastAPI servisini başlatın.

