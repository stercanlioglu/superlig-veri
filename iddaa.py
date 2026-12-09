# iddaa.com bülteninden Süper Lig maç oranları -> data/iddaa/<SEZON>/{guncel,gecmis}.csv + bilgi.json
# Kaynak: www.iddaa.com/program/futbol sayfasının kullandığı açık veri (sportsbookv2.iddaa.com). robots.txt: izinli.
# Bir bülten isteği + bir lig listesi isteği + Süper Lig maçı başına bir ayrıntı isteği (haftada en çok 9-10); anahtar ya da oturum gerekmez.
#
# iddaa.com ile Nesine aynı resmî İddaa bültenini yayınlar. Her seçenekte iki oran vardır:
#   wodd = standart oran (Nesine'deki oranla birebir aynı)
#   odd  = "Kral Oran": iddaa.com'a ve iddaa bayilerine özel, standart oranın yaklaşık 1,026 katı
# Sayfa iddaa.com'daki oranı gösterdiği için sütunlara "odd" yazılır; maç sonucu ve
# Alt/Üst 2,5'un standart oranları ayrıca "std" sütununda saklanır (motor bunları Nesine ile karşılaştırıp eşlemeyi denetler).
# Sütun adları ve kuralları nesine.py ile aynıdır (motor ikisini aynı kodla okur).
#
# Pazar kodları (t, st, çizgi sov). Nesine kodlarıyla oran eşitliğinden çıkarıldı, 9 Aralık 2026 bülteninde doğrulandı:
#   (1,1) Maç Sonucu: 1 / 0 / 2                      (2,92) Çifte Şans: "1 ve 0" / "1 ve 2" / "0 ve 2"
#   (2,101) Alt/Üst, sov 1.5 / 2.5 / 3.5 / 4.5        (2,88) 1. Yarı Sonucu       (2,60) 1. Yarı Alt/Üst, sov 1.5
#   (2,89) Karşılıklı Gol: Var / Yok                 (2,100) Handikaplı Maç Sonucu (sov ev sahibinin golüne eklenir)
#   (2,86) Maç Skoru: 29 seçenek, adlar "1:0" biçiminde; 6:0, 0:6 ve "diğer" alınmaz (nesine.py ile aynı kural),
#          skorpay = pazarın 29 seçeneğinin toplam 1/oran'ı
# mbc = MBS: kupondaki en az maç sayısı (kullanılan pazarların en büyüğü). Maç saati (d) unix saniyesidir; Türkiye saatine (UTC+3) çevrilir.
#
# Sınama: IDDAA_DENEME="Fenerbah|Trabzon" gibi bir desen verilirse lig süzgeci kapanır, adı desene uyan en çok 30 maç ham
# adlarıyla IDDAA_CIKTI klasörüne yazılır (depodaki veriye dokunulmaz). Lig maçı yokken çekiciyi başka maçlarla denemek için.
# Sınamada IDDAA_STANDART=1 verilirse sütunlara standart oran (wodd) yazılır; böylece çıktı Nesine ile birebir karşılaştırılabilir.
import requests, pandas as pd, json, os, re, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "motor"))
import eslestir
DENEME = os.environ.get("IDDAA_DENEME") or ""
if DENEME and not os.environ.get("IDDAA_CIKTI"): sys.exit("IDDAA_DENEME ile birlikte IDDAA_CIKTI (çıktı klasörü) verilmeli")
ALAN = "wodd" if DENEME and os.environ.get("IDDAA_STANDART") == "1" else "odd"      # standart oran yalnız sınamada; depoya hep Kral Oran yazılır
SEZON = "2026-27"; OUT = os.environ["IDDAA_CIKTI"] if DENEME else f"data/iddaa/{SEZON}"; os.makedirs(OUT, exist_ok=True)
API = "https://sportsbookv2.iddaa.com/sportsbook"
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) superlig-veri (kisisel analiz)", "Referer": "https://www.iddaa.com/"}
TAKIMLAR = ["Alanyaspor", "Amedspor", "Besiktas", "Buyuksehyr", "Corum", "Erzurum BB", "Eyupspor", "Fenerbahce", "Galatasaray", "Gaziantep",
            "Genclerbirligi", "Goztep", "Kasimpasa", "Kocaelispor", "Konyaspor", "Rizespor", "Samsunspor", "Trabzonspor"]
# Ligi kodundan Süper Lig olduğu bilinen bir maçta takım adı tam tutmazsa (kısaltma, sponsor adı) adın ayırt edici köküne bakılır
KOK = {"alanya": "Alanyaspor", "amed": "Amedspor", "besiktas": "Besiktas", "basaksehir": "Buyuksehyr", "corum": "Corum", "erzurum": "Erzurum BB",
       "eyup": "Eyupspor", "fenerbahce": "Fenerbahce", "galatasaray": "Galatasaray", "gaziantep": "Gaziantep", "genclerbirligi": "Genclerbirligi",
       "goztepe": "Goztep", "kasimpasa": "Kasimpasa", "kocaeli": "Kocaelispor", "konya": "Konyaspor", "rize": "Rizespor", "samsun": "Samsunspor",
       "trabzon": "Trabzonspor"}
SKORLAR = ["1-0", "2-0", "2-1", "3-0", "3-1", "3-2", "4-0", "4-1", "4-2", "5-0", "5-1", "0-0", "1-1", "2-2", "3-3",
           "0-1", "0-2", "1-2", "0-3", "1-3", "2-3", "0-4", "1-4", "2-4", "0-5", "1-5"]
LIG_ADI, LIG_KODU = ["turkiye", "super", "lig"], 584      # lig listesindeki ad (sadeleştirilmiş) ve 9 Aralık 2026'daki kodu


def al(yol):
    r = requests.get(f"{API}/{yol}", headers=H, timeout=60)
    if r.status_code != 200: raise RuntimeError(f"HTTP {r.status_code}")
    j = r.json()
    if not j.get("isSuccess"): raise RuntimeError(str(j.get("message"))[:120])
    return j["data"]


def takim(ad, ligde):
    t = eslestir.takim(ad, TAKIMLAR)
    if t or not ligde: return t
    bulunan = {v for k, v in KOK.items() if any(p.startswith(k) for p in eslestir.sade(ad))}
    return bulunan.pop() if len(bulunan) == 1 else None


try:
    olaylar = al("events?st=1&type=0&version=0")["events"]
except Exception as e:                                # ulaşılamazsa eski dosyalara dokunma: motor tarihe bakıp Nesine'ye döner
    sys.exit(f"iddaa.com bülteni alınamadı: {e}")
try:
    tr = [c for c in al("competitions") if str(c.get("si")) == "1" and c.get("cid") == "TR"]
    lig_id = {c["i"] for c in tr if eslestir.sade(c.get("n")) == LIG_ADI} or {c["i"] for c in tr if c["i"] == LIG_KODU}
except Exception as e:
    lig_id = set(); print("lig listesi alınamadı:", e)
if not lig_id: print("UYARI: Süper Lig'in lig kodu bulunamadı; yalnız takım adlarına bakılacak (kupa maçları karışabilir)")
simdi = time.strftime("%Y-%m-%d %H:%M", time.gmtime())

sayi = lambda v: float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 1.0 else None      # kapalı seçenek 1,00 gelir -> boş
rows, katlar, eslesmeyen, sirayla = [], [], [], 0
for e in olaylar:
    if e.get("sid") != 1 or not e.get("hn") or not e.get("an"): continue
    for m in e.get("m", []):                          # Kral Oran katsayısı: bültendeki bütün maç sonucu oranlarından
        if m.get("t") == 1 and m.get("st") == 1:
            katlar += [o["odd"] / o["wodd"] for o in m.get("o", []) if sayi(o.get("odd")) and sayi(o.get("wodd"))]
    if DENEME:
        if len(rows) >= 30 or not re.search(DENEME, e["hn"] + " " + e["an"]): continue
        ev, dep = e["hn"], e["an"]
    else:
        ligde = e.get("ci") in lig_id
        if lig_id and not ligde: continue             # Süper Lig dışındaki maçlar (kupa, Avrupa vb.)
        ev, dep = takim(e["hn"], ligde), takim(e["an"], ligde)
        if not ev or not dep:
            if ligde: eslesmeyen.append(f"{e['hn']} - {e['an']}"); print("UYARI: takım adı eşleşmedi:", e["hn"], "-", e["an"])
            continue
    pazar = e.get("m", [])
    try: pazar = al(f"event/{e['i']}")["m"]; time.sleep(0.4)              # bütün pazarlar (skor, 4,5 gol) yalnız maç ayrıntısında
    except Exception as x: print("ayrıntı alınamadı, bültendeki pazarlarla devam:", e["hn"], "-", e["an"], x)
    mk, mbc = {}, {}
    for m in pazar:
        if m.get("s") not in (None, 1): continue        # yalnız açık pazarlar (9 Aralık 2026'da listelenen bütün pazarlarda s = 1)
        k = (m.get("t"), m.get("st"), None if m.get("sov") in (None, "") else float(m["sov"]))
        mk.setdefault(k, m.get("o") or []); mbc[k] = max(mbc.get(k, 1), int(m.get("mbc") or 1))

    def g(k, adlar, alan=ALAN):                       # seçenekler adlarıyla aranır; ad beklenenden farklıysa bültendeki sıra kullanılır
        global sirayla
        o = mk.get(k) or []; ad = {str(x.get("n")): x for x in o}
        if not all(a in ad for a in adlar):
            if len(o) != len(adlar): return [None] * len(adlar)
            sirayla += 1; return [sayi(x.get(alan)) for x in o]
        return [sayi(ad[a].get(alan)) for a in adlar]
    ms, cs = g((1, 1, None), ("1", "0", "2")), g((2, 92, None), ("1 ve 0", "1 ve 2", "0 ve 2"))
    au = {c: g((2, 101, c), ("Alt", "Üst")) for c in (1.5, 2.5, 3.5, 4.5)}
    iy, iyau, kg = g((2, 88, None), ("1", "0", "2")), g((2, 60, 1.5), ("Alt", "Üst")), g((2, 89, None), ("Var", "Yok"))
    hck = sorted((k for k in mk if k[:2] == (2, 100) and k[2] is not None), key=lambda k: k[2])
    sk = {str(x.get("n")): sayi(x.get(ALAN)) for x in mk.get((2, 86, None)) or []}; tam = len(sk) == 29
    z = time.gmtime(int(e["d"]) + 3 * 3600)           # Türkiye saati
    rows.append({"tarih": time.strftime("%Y-%m-%d", z), "saat": time.strftime("%H:%M", z), "ev": ev, "dep": dep, "iddaa_ev": e["hn"], "iddaa_dep": e["an"],
                 "lig_kodu": e.get("ci"), "mac_id": e.get("i"),
                 "ms1": ms[0], "msx": ms[1], "ms2": ms[2], "cs1x": cs[0], "cs12": cs[1], "csx2": cs[2],
                 "alt15": au[1.5][0], "ust15": au[1.5][1], "alt25": au[2.5][0], "ust25": au[2.5][1], "alt35": au[3.5][0], "ust35": au[3.5][1],
                 "iy1": iy[0], "iyx": iy[1], "iy2": iy[2], "iyalt15": iyau[0], "iyust15": iyau[1],
                 "kgvar": kg[0], "kgyok": kg[1], "alt45": au[4.5][0], "ust45": au[4.5][1],
                 "hc": json.dumps({str(k[2]): g(k, ("1", "0", "2")) for k in hck}, separators=(",", ":")),
                 "mbs": max([mbc.get(k, 1) for k in [(1, 1, None), (2, 92, None), (2, 89, None)] + [(2, 101, c) for c in au] + hck]),
                 "skor": json.dumps({s: sk.get(s.replace("-", ":")) for s in SKORLAR} if tam else {}, separators=(",", ":")),
                 "skormbs": mbc.get((2, 86, None), 1),
                 "skorpay": round(sum(1 / v for v in sk.values() if v), 4) if tam else None,
                 "std": json.dumps({"ms": g((1, 1, None), ("1", "0", "2"), "wodd"), "au25": g((2, 101, 2.5), ("Alt", "Üst"), "wodd")}, separators=(",", ":")),
                 "kral": bool(e.get("kOdd")), "cekildi": simdi})
if sirayla: print("UYARI: seçenek adı beklenenden farklı, bültendeki sıra kullanıldı (pazar sayısı):", sirayla)
G = pd.DataFrame(rows).sort_values(["tarih", "saat", "ev"]) if rows else pd.DataFrame()
G.to_csv(f"{OUT}/guncel.csv", index=False)
futbol = sum(1 for e in olaylar if e.get("sid") == 1); kat = round(sum(katlar) / len(katlar), 4) if katlar else None
json.dump({"cekildi": simdi, "mac": len(G), "bulten_mac": futbol, "kral_kat": kat, "oran": ALAN, "lig_kodu": sorted(lig_id), "eslesmeyen": eslesmeyen},
          open(f"{OUT}/bilgi.json", "w", encoding="utf-8"), ensure_ascii=False)
print("iddaa.com Süper Lig maçı:", len(G), "| bültendeki futbol maçı:", futbol, "| Kral Oran / standart oran:", kat)
if len(G): print(G[["tarih", "saat", "ev", "dep", "ms1", "msx", "ms2", "alt25", "ust25"]].to_string(index=False))

# geçmiş: ana oranlar değiştiyse yeni satır (açılıştan kapanışa oran hareketi)
ANA = ["ms1", "msx", "ms2", "alt25", "ust25"]; GP = f"{OUT}/gecmis.csv"
if len(G) and not DENEME:
    yeni = G[["tarih", "saat", "ev", "dep"] + ANA + ["cekildi"]]
    if os.path.exists(GP):
        eski = pd.read_csv(GP); son = eski.sort_values("cekildi").groupby(["tarih", "ev", "dep"]).tail(1)
        m = yeni.merge(son[["tarih", "ev", "dep"] + ANA], on=["tarih", "ev", "dep"], how="left", suffixes=("", "_e"))
        def degisti(r):
            for c in ANA:
                a, b = r[c], r[c + "_e"]
                if pd.isna(a) != pd.isna(b) or (pd.notna(a) and abs(a - b) > 1e-9): return True
            return False
        yeni = m[m.apply(degisti, axis=1)][yeni.columns]; pd.concat([eski, yeni]).to_csv(GP, index=False)
    else:
        yeni.to_csv(GP, index=False)
    print("geçmişe eklenen satır:", len(yeni))
