# Depo envanteri ve koruma

Envanter `outputs/denetim_ve_yeni_analiz/file-inventory-20261211.csv`: 3.553 dosya, boyut ve SHA-256. Bu envanter çalışma sırasında okunabilen proje dosyalarını kapsar; `.venv`, `.git`, `.agents`, `.aws`, `.codex`, `__pycache__`, denetim çıktıları ve analiz önbelleği hariçtir. Kategoriler yolu temel alan ilk sınıflandırmadır; geçmiş kanıtların tümü silinmez saklanmalıdır.

| Sınıf | Konum | Açıklama |
|---|---|---|
| Deney kaynağı | `scripts/deney/`, `scripts/analiz/`, `scripts/disari_aktarim/`, `k8s/`, `load/` | Otomasyon, manifestler, yük ve izleme ayarları. Eski betik ve `.bak` dosyaları da korunur. |
| Ana ham kanıt | `data/ham/series/series-180-v2/` | Plan, kaynak hashleri, 180 geçerli kayıt ve bir başarısız deneme dahil koşu klasörleri. |
| Diğer ham kanıt | `data/ham/series/series-180/`, `data/ham/series/validation-*`, `data/pilot/`, `data/kontrol/`, `data/ortam/`, `data/backup/` | Eski seri, doğrulama, pilot, kontrol, ortam ve yedek kayıtları; ana seriyle birleştirilmez. |
| Orijinal bildiri | `BIM525_DönemBildirisi_265013002_NuranBeyzaGokce.docx` | Var olan taslak, değiştirilmedi. Pilot raporu ayrı DOCX dosyasıdır. |
| Üretilmiş çıktılar | `outputs/orijinal_teslimler/`, kökteki Excel ve Prometheus kılavuzu | Mevcut PDF, tablolar, grafikler ve dışa aktarımlar korunur. |
| Geçmiş / kopya | `chaos_test/`, `chaos_test.zip`, `.bak`, `scripts/backup/`, `terminal*.html`, konuşma dışa aktarımı | İncelenecek ve korunacak geçmiş. `chaos_test/` ile kökte karşılığı olan 125 dosyanın 114'ü aynı, 11'i farklıdır; ayrıntı SHA-256 envanterinden karşılaştırılabilir. |
| Yeni kontrol ve belgeler | `outputs/denetim_ve_yeni_analiz/`, `docs/`, `scripts/analiz/audit_series.py`, `scripts/analiz/analyze_series.py` | Bu çalışma sırasında eklenen denetim, yöntem ve analiz. |

Hiçbir eski dosya silinmedi veya taşınmadı. Mevcut yerleşim güvenli bir arşiv kararı verilene kadar korunur. Bu envanter harici veya bağımsız bir yedek değildir; fiziksel yedekleme ayrıca yapılmalıdır. `.venv` ve önbellekler envanter dışı olmalarına rağmen silinmemiştir.
