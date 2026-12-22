import json
import pandas as pd
import matplotlib.pyplot as plt
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIR = ROOT / "data/pilot"

SLO = 0.995
RATE = 50
BUDGET = (1 - SLO) * RATE * 30 * 86400

# Chaos Mesh tarafından kaydedilen enjeksiyon anı
t0 = pd.Timestamp("2026-12-07T16:26:40Z")

rows = []

with open(DIR / "k6-c0.json") as f:
    for line in f:
        obj = json.loads(line)

        if obj.get("type") != "Point":
            continue

        if obj.get("metric") == "service_success":
            rows.append({
                "time": obj["data"]["time"],
                "ok": obj["data"]["value"]
            })

df = pd.DataFrame(rows)
df["time"] = pd.to_datetime(df["time"], utc=True)
df = df.sort_values("time")
df["rel"] = (df["time"] - t0).dt.total_seconds()

before = df[df.rel < 0]
after = df[df.rel >= 0]

total = len(df)
failed = int((df.ok == 0).sum())
post_failed = int((after.ok == 0).sum())

df["second"] = df.rel // 1

sli = df.groupby("second").ok.agg(["mean", "count"])
sli["sli"] = sli["mean"] * 100

# Tam saniyelik gozlem pencereleri
end = int(after.rel.max())
post = sli.reindex(range(end))
bad = post[post.sli < 99]

recovery = int(bad.index.max() + 1) if len(bad) else 0
tail = post.loc[recovery:]

confirmed = (
    not post.sli.isna().any()
    and len(tail) >= 10
    and tail.sli.ge(99).all()
)

print("\n--- PILOT DENEY SONUCLARI ---")
print(f"Toplam istek: {total}")
print(f"Basarili istek: {total - failed}")
print(f"Basarisiz istek: {failed}")
print(f"Genel SLI: %{100 * df.ok.mean():.4f}")
print(f"Ariza oncesi SLI: %{100 * before.ok.mean():.4f}")
print(f"Ariza sonrasi hata: {post_failed}")
print("Pod toparlanma suresi: 185 sn")

if confirmed:
    print(f"Kullanici toparlanma suresi: {recovery} sn")
else:
    print("Kullanici toparlanmasi dogrulanamadi")

print(f"Aylik hata butcesi: {BUDGET:.0f}")
print(f"Tuketilen tahmini butce: %{100 * post_failed / BUDGET:.4f}")

sli.to_csv(DIR / "sli_per_second.csv")

plt.figure(figsize=(12, 5))
plt.plot(sli.index, sli.sli, color="steelblue",
         label="SLI")
plt.axvline(0, color="red", linestyle="--",
            label="Pod kill")
plt.axvline(185, color="green", linestyle="--",
            label="Pod Ready")
plt.axhline(99, color="orange", linestyle=":",
            label="Recovery threshold")

plt.xlabel("Time relative to injection (s)")
plt.ylabel("Success rate (%)")
plt.title("C0 - Catalogue - Chaos Mesh")
plt.ylim(-5, 105)
plt.grid(alpha=0.25)
plt.legend()
plt.tight_layout()
plt.savefig(DIR / "sli_c0.png", dpi=300)
plt.close()

print("\nGrafik: data/pilot/sli_c0.png")
