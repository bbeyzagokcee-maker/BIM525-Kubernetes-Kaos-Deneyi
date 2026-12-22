# Kaos mühendisliği deney deposu

Sock Shop `catalogue` servisi üzerinde C0/C1/C2 yapılandırmalarını Chaos Mesh ve Litmus pod silme deneyleriyle karşılaştırır. Bu klasörün içindeki düzen:

- `scripts/deney/`: deney, yapılandırma uygulama, pilot ve kaldığı yerden sürdürme betikleri.
- `scripts/analiz/`: ana seri denetimi, analiz, Excel üretimi ve karşılaştırma araçları.
- `scripts/disari_aktarim/`: Prometheus veri dışa aktarma aracı.
- `k8s/`: Kubernetes manifestleri, `chaos/` kaos tanımları ve `monitoring/` izleme ayarları. `load/`: k6 yük profili.
- `data/ham/series/`: ana deney serisi, doğrulama koşuları ve geçmiş seriler.
- `data/pilot/`, `data/ortam/`, `data/kontrol/`, `data/disari_aktarim/`: pilot, ortam, kontrol ve dışa aktarma verileri.
- `outputs/orijinal_teslimler/`: daha önce hazırlanmış PDF, Excel, Prometheus dosyaları ve grafikler.
- `outputs/denetim_ve_yeni_analiz/`: denetim kayıtları, karşılaştırmalar ve yeni analiz çıktıları.
- `raporlar_ve_belgeler/`: bildiri/rapor, analiz şablonu ve Prometheus kılavuzu.
- `docs/`: envanter, yöntem ve denetim açıklamaları.

## Denetimi ve çıktıları yeniden üretme

Komutlar bu klasörden çalıştırılır. Mevcut sonuç klasörlerinin üzerine yazmamak için her çalıştırmada yeni ad kullanın.

```bash
mkdir -p .analysis-cache
TMPDIR="$PWD/.analysis-cache" PYTHONDONTWRITEBYTECODE=1 python scripts/analiz/audit_series.py --output outputs/denetim_ve_yeni_analiz/yeni-denetim
TMPDIR="$PWD/.analysis-cache" MPLCONFIGDIR="$PWD/.analysis-cache" PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/analiz/analyze_series.py --audit outputs/denetim_ve_yeni_analiz/yeni-denetim --output outputs/denetim_ve_yeni_analiz/yeni-analiz --excel
```

Analizden CSV özeti, grafikler, PDF ve `--excel` ile Excel çıkar. Gerekli Python paketleri `requirements.txt` dosyasında. Excel için Codex çalışma zamanı Node ve artifact-tool bağımlılığı gerekir; özel Node yolu `CODEX_NODE` ile verilebilir. Ana seri ve hesapların kapsamı `docs/METODOLOJI.md` ile `docs/DENETIM-SONUCU.md` içinde.

## Deney çalıştırma

Geçmiş deney kind üzerinde bir control-plane, üç worker, Sock Shop, k6, Chaos Mesh, Litmus ve Prometheus kullanmıştır. `scripts/deney/run_experiment.py` ve `scripts/deney/apply_config.sh` canlı Kubernetes kaynaklarını değiştirir. Canlı deneme öncesinde kube context, küme, hedef adresler ve kaynak ayarları ayrıca kontrol edilmelidir. Bu depo düzeni canlı kümenin hazır olduğunu göstermez.
