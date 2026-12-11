# Vendor portali — loyiha (L3)

Sotuvchi (vendor) uchun markaziy boshqaruv tizimi: barcha mijoz tashkilotlari,
ularning litsenziyalari, telemetriyasi (heartbeat), versiyalari va masofadan
**revoke/uzaytirish**. Bu — mijoz adminkasidan **butunlay alohida** ilova.

> Mijoz adminkasi = bitta tashkilot o'z xodimlarini kuzatadi.
> Vendor portali = siz barcha tashkilotlarning **litsenziyasini** boshqarasiz.

---

## 1. Ikki tekislik (buni aralashtirmaslik shart)

```
┌─────────────────────────── VENDOR TEKISLIGI (sizники) ──────────────────────────┐
│                                                                                  │
│   Vendor paneli (React)  ──►  Vendor backend (FastAPI)  ──►  Litsenziya DB       │
│   - mijozlar ro'yxati          - litsenziya imzolash (maxfiy kalit)              │
│   - seat/versiya/muddat        - heartbeat qabul qilish                          │
│   - revoke / uzaytirish        - revoke/renew javobi                             │
│                                      ▲                                            │
│                                      │  HTTPS heartbeat (internet bo'lsa)         │
└──────────────────────────────────────┼───────────────────────────────────────────┘
                                        │
        ┌───────────────────────────────┼───────────────────────────────┐
        │                               │                               │
┌───────▼────────┐             ┌────────▼───────┐             ┌─────────▼──────────┐
│ Tashkilot A    │             │ Tashkilot B    │             │ Tashkilot C        │
│ (internetli)   │             │ (internetli)   │             │ (AIR-GAP, internetsiz)
│ DLP backend    │             │ DLP backend    │             │ DLP backend         │
│ + panel        │             │ + panel        │             │ + panel             │
│ + agentlar     │             │ + agentlar     │             │ + agentlar          │
│ heartbeat ✅   │             │ heartbeat ✅   │             │ heartbeat ❌ (fayl) │
└────────────────┘             └────────────────┘             └─────────────────────┘
      MIJOZ TEKISLIGI (har biri izolyatsiya, on-premise)
```

**Muhim chegarasi:** heartbeat faqat **litsenziya metama'lumotini** yuboradi
(seat soni, versiya, fingerprint). Xodimlarning kuzatuv ma'lumoti (hodisa,
skrinshot, fayl) **HECH QACHON** vendorga ketmaydi — u mijoz serverida qoladi.
Bu huquqiy va ishonch uchun hal qiluvchi.

---

## 2. Komponentlar

### 2.1 Vendor backend (FastAPI — mavjud stack qayta ishlatiladi)
- **Litsenziya boshqaruvi:** yaratish, imzolash (maxfiy kalit shu yerда/HSMда),
  uzaytirish, revoke/suspend.
- **Heartbeat endpoint:** mijoz serverlaridan telemetriya qabul qiladi.
- **Mijozlar reyestri:** tashkilotlar, aloqa, STIR, holat.
- **Markaziy release:** agent exe ni bir marta yuklaysiz — mijozlar undan oladi.
- **Vendor auth:** vendor xodimlari (egasi/sotuv/texnik qo'llab-quvvatlash) + 2FA.

### 2.2 Vendor paneli (React — mijoz paneli uslubida)
- **Dashboard:** jami mijozlar, faol/nofaol, **sotilgan vs ishlatilgan seat**,
  muddati tugayotganlar, **over-deployment** ogohlantirishlar.
- **Mijozlar:** ro'yxat + tafsilot (litsenziya, seat, versiya, oxirgi heartbeat, tarix).
- **Litsenziya chiqarish/uzaytirish:** UI forma → imzolaydi → fayl beradi yoki
  online mijozga heartbeat orqali yetkazadi.
- **Revoke/suspend:** bir tugma.
- **Release:** yangi agent versiyasini yuklash, tarqalishni ko'rish.

### 2.3 Litsenziya DB (PostgreSQL — vendorда)
Faqat litsenziya/telemetriya; mijoz kuzatuv ma'lumoti YO'Q.

---

## 3. Ma'lumotlar modeli (vendor DB)

```
Organization   id, name, contact, stir, status(active/trial/suspended), created_at
License        id, org_id, license_id(uniq), max_agents, features[],
               issued_at, expires_at, grace_days, hw_fingerprint?,
               status(active/suspended/revoked), heartbeat_secret, signed_blob,
               channel(online/airgap)
Heartbeat      id, license_id, hw_fp, seats_used, agent_version, server_version,
               ip, received_at
Release        version, filename, sha256, notes, channel(stable/beta), created_at
VendorUser     username, password_hash, role(owner/sales/support), twofa_secret
VendorAudit    actor, action(issue/renew/revoke/release...), target, created_at
```

---

## 4. Heartbeat protokoli (onlayn nazoratning yuragi)

**Mijoz DLP serveri → vendor** (masalan har 6–24 soatda):
```jsonc
POST https://lic.kompaniya.uz/api/v1/heartbeat
{
  "license_id": "ACH-2026-0007",
  "hw_fingerprint": "sha256:ab12…",
  "seats_used": 151,            // faol agentlar
  "agent_version": "0.6.3",
  "server_version": "1.0.0",
  "ts": "2026-11-28T10:00:00Z"
}
// Autentifikatsiya: shu litsenziyaning heartbeat_secret'i (yoki mTLS)
```

**Vendor → mijoz (javob):**
```jsonc
{
  "status": "active",           // active | suspended | revoked
  "message": "",
  "latest_agent_version": "0.6.4",
  "renewed_license": null       // uzaytirilgan bo'lsa — yangi imzolangan license shu yerда
}
```

**Mijoz serveri javobni QO'LLAYDI:**
- `revoked`/`suspended` → **faqat o'qish** rejimiga o'tadi, yangi agent qabul qilmaydi.
- `renewed_license` kelса → avtomatik saqlaydi (muddat uzayadi, mijoz hech nima qilmaydi).
- `latest_agent_version` → agentlarni yangilash signali.

Vendor tomon heartbeat'да hisoblaydi:
- `seats_used > max_agents` → **over-deployment** flag (to'lamay ko'p o'rnatgan!).
- `received_at` eskirsa → "offline" / aloqa yo'q.

---

## 5. Online vs Air-gap (siz aytgan ikkala holat)

| Imkoniyat | Online mijoz | Air-gap mijoz |
|---|---|---|
| Litsenziya yetkazish | heartbeat orqali avtomatik | **fayl** (USB/email) |
| Seat telemetriyasi (jonli) | ✅ ko'rasiz | ❌ (faqat shartnoma/audit) |
| Over-deployment aniqlash | ✅ avtomatik | ❌ joyida audit |
| Masofadan **revoke** | ✅ | ❌ (faqat muddat tugashi) |
| Uzaytirish | ✅ avtomatik | yangi fayl yuborasiz |

**Air-gap uchun qoida:** masofadan bloklay olmaysiz → **qisqa muddatli** litsenziya
bering (6–12 oy). To'lamasa — muddati o'zi tugaydi. Vendor portalида ular "qo'lda"
belgisi bilan turadi + muddat eslatmasi chiqadi.

---

## 6. Xavfsizlik (eng muhim nuqtalar)

1. **Maxfiy imzolash kaliti** — portalні buzsalar, soxta litsenziya yasash mumkin.
   Mitigatsiya (yaxshidan tartibda):
   - Imzolashни **alohida minimal servis**да (yoki air-gapped mint stansiya) bajarish;
     portal faqat "imzola" so'rovini yuboradi.
   - Yoki kalitни KMS/HSMда saqlash.
   - Qisqa muddatli litsenziya + heartbeat → kalit sizса ham zarar cheklangan
     (embed qilingan ochiq kalitни agent yangilanishi bilan almashtirasiz — rotatsiya).
2. **Heartbeat autentifikatsiyasi** — har litsenziyaга alohida `heartbeat_secret`
   yoki mTLS. Boshqa birov soxta heartbeat yubora olmasin.
3. **Vendor panel kuchli himoya** — u mijozlarni revoke qila oladi! → **2FA** majburiy,
   TLS, IP cheklov, VendorAudit (kim nimani revoke/issue qilgani).
4. **Maxfiylik chegarasi** — heartbeat'да HECH QACHON xodim ma'lumoti bo'lmasin,
   faqat sonlar/versiya.

---

## 7. Asosiy workflow'lar

**Yangi mijoz:** Organization yaratish → License chiqarish (seat, muddat, features,
ixtiyoriy hw-bog'lash) → yetkazish (online: birinchi heartbeat'да; air-gap: fayl).

**Uzaytirish:** muddatni o'zgartirasiz → online mijoz heartbeat'да avtomatik oladi;
air-gap → yangi fayl yuborasiz.

**To'lamagan mijoz:** revoke/suspend → online keyingi heartbeat'да bloklanadi;
air-gap → muddat tugashini kutasiz (shuning uchun qisqa muddat).

**Yangilanish:** yangi agent release yuklaysiz → mijoz serverlari oladi → agentlar
avtomatik yangilanadi.

**Over-deployment:** ogohlantirish → sotuv bo'limi mijoz bilan bog'lanib qo'shimcha
seat sotadi yoki cheklaydi.

---

## 8. Mavjud kodga o'zgarishlar (mijoz tomoni)

Kichik qo'shimcha — `backend/app/`да:
- `heartbeat.py` — davriy vazifa (async loop/APScheduler): vendorga POST qiladi,
  javobni qo'llaydi (revoke→bloklash, renewed_license→saqlash).
- `config`: `VENDOR_URL`, `HEARTBEAT_SECRET`, `HEARTBEAT_ENABLED` (air-gap uchun `false`).
- `licensing`: revoke/suspend holatини litsenziya holatiga ulash.
- Release: `/version` ni vendor release'iga ulash (yoki vendordan keshlab olish).

> Litsenziya kalit jufti **o'sha**: mijoz backendida ochiq kalit (L1'да qilingan),
> vendor portalида maxfiy kalit. Shuning uchun mijoz serverlari allaqachon vendor
> imzolagan litsenziyaга ishonadi — uzviy davom.

---

## 9. Bosqichlar (L3.1 → L3.4)

### L3.1 — Vendor DB + panel (qo'lda boshqaruv)  · ~1.5-2 hafta
CLI + Excel o'rniga to'liq vendor paneli: mijozlar reyestri, litsenziya
chiqarish/uzaytirish/revoke (imzolash UI), muddat dashboard'i.
**Hamma uchun ishlaydi (air-gap ham)** — bu vendorning o'z yozuvlari + imzolash UI.

### L3.2 — Heartbeat telemetriya  · ~1 hafta  (internet mijozlar)
Mijoz serveri heartbeat yuboradi; vendor seat/versiya/last_seen ko'radi,
over-deployment ogohlantirishi.

### L3.3 — Masofadan boshqaruv  · ~1 hafta
Revoke/suspend + avtomatik litsenziya uzaytirish (heartbeat javobida).

### L3.4 — Markaziy yangilanish tarqatish  · ~1 hafta
Vendor agent release'ларни markazdan push qiladi.

---

## 10. Texnologiya + deploy

- **Stack:** FastAPI + SQLModel + PostgreSQL + React (HP DLP bilan bir xil — kod/tajriba qayta ishlatiladi).
- **Deploy:** vendor VPS'ида, domen `lic.kompaniya.uz`, TLS (Caddy/nginx), 2FA.
- **Imzolash servisi:** alohida, internetga ochilmagan (yoki KMS/HSM).

---

## 11. Tavsiya / keyingi qadam

**L3.1 dan boshlash** — u air-gap mijozlar uchun ham darhol foyda beradi (CLI+Excel
o'rniga tartibli vendor paneli), va heartbeat (L3.2/3.3) ustiga keyin qo'shiladi.

> Eslatma: Vendor portali — **alohida repo/ilova** bo'lgani ma'qul (mijoz DLP kodidan
> ajratilgan), chunki u vendor infratuzilmasида turadi va maxfiy kalitни ushlaydi.
