# Merkezi Lisans ve Bayi Yönetim Sistemi (PCPOS Web)

## 1) Mimari Özeti

- Backend: FastAPI (REST API, JWT, request signing, webhook)
- Database: PostgreSQL
- Frontend: Next.js/React dashboard (bu repoda başlangıç tasarım notu)
- Client (PCPOS masaüstü): `/api/v1/license/verify-license` endpointine bağlanır

## 2) Veri Modeli (İlişkisel)

Temel ilişki:

- `users (admin/reseller)` -> `reseller_profiles`
- `reseller_profiles` -> `customers`
- `customers` -> `licenses`
- `products` -> `licenses`
- `licenses` -> `license_activations`
- `reseller_profiles` -> `payments`

Ana tablolar:

1. `users`
2. `reseller_profiles`
3. `products`
4. `customers`
5. `licenses`
6. `license_activations`
7. `payments`

Lisans durumları:

- `active`
- `expired`
- `suspended`
- `pending`

## 3) API Endpoint Planı

Auth:

- `POST /api/v1/auth/login`

Admin:

- `GET /api/v1/admin/dashboard`
- `POST /api/v1/admin/jobs/expire-licenses`

Bayi:

- `POST /api/v1/reseller/customers`
- `POST /api/v1/reseller/licenses`

Lisans:

- `POST /api/v1/license/verify-license`
- `POST /api/v1/license/activate/{license_key}`

Ödeme:

- `POST /api/v1/payments/webhook/stripe`
- `POST /api/v1/payments/webhook/iyzico`

Sistem:

- `GET /health`

## 4) Lisans Doğrulama Akışı (PCPOS Client)

1. PCPOS client, lisans anahtarı + HWID + app_version ile doğrulama isteği yollar.
2. API, rate limit + request signature doğrular.
3. Lisans bulunur, süre kontrolü yapılır.
4. Lisans ilk kez kullanılıyorsa HWID bağlanır.
5. Farklı HWID ise lisans reddedilir (veya reset hakkı varsa reset akışına alınır).
6. Sonuç: `valid`, `status`, `expires_at`, `customer_name`, `product_name`.

## 5) Bayi -> Müşteri -> Lisans Akışı

1. Admin bayi kullanıcısını açar.
2. Bayi panelde müşteri kaydı oluşturur.
3. Bayi ürünü ve periyodu seçerek lisans üretir.
4. Lisans müşteriye atanır.
5. Müşteri PCPOS’a lisans girer, doğrulama API’den geçer.

## 6) Güvenlik Prensipleri

- JWT ile kimlik doğrulama
- `/verify-license` için HMAC request signing
- API key/IP tabanlı rate limit
- Webhook imza doğrulaması
- Hassas alanlar için log masking ve audit log (sonraki adım)

## 7) Ödeme + Webhook Otomasyon

1. Bayi ödeme sayfasında ödeme yapar.
2. Sağlayıcı webhook çağırır.
3. Webhook doğrulanır.
4. `payments` tablosuna kayıt atılır.
5. Başarılı ödemede lisans/abonelik otomatik aktif edilir.
6. Fatura servisine event yayınlanır (event bus önerilir).

## 8) HWID Reset Politikası (Öneri)

- Her lisans için `reset_rights` alanı tutulur.
- Bayi/Admin panelinden manuel reset yapılır.
- Reset sonrası eski HWID silinir, ilk yeni doğrulamada tekrar bağlanır.

## 9) PCPOS Entegrasyon Notu

Masaüstü `pcpos` yazılımı:

- `license_key` ve `hwid` üretir.
- API’ye imzalı istek atar.
- `valid=false` ve `expired` ise login/satış ekranına geçişi engeller.

