# Biten maçların skorunu TFF'nin hafta sayfasından alır ve data/canli/sonuclar.json dosyasına yazar.
# 15 dakikada bir çalışır: asıl olarak kullanıcının hep açık bilgisayarındaki zamanlanmış görev (sonuc_gorev.py) çalıştırır;
# .github/workflows/sonuc.yml yedektir (GitHub'ın zamanlayıcısı sık turları saatlerce geciktiriyor).
# Uygulamadaki "Kuponlarım" bölümü bu dosyayı okuyup
# kuponları sonuçlandırır. Modeli ve index.html'i değiştirmez; onlar günlük işle güncellenir.
#
# TFF'ye yalnız gerektiğinde bakılır: bir maçın başlamasının üstünden en az BEKLE dakika geçmiş ve skoru
# henüz yazılmamışsa, o haftanın sayfası tek istekle alınır. Bakılacak maç yoksa hiç istek yapılmaz.
# Kullanım (depo kökünde): python sonuc.py
import csv, datetime, html, json, os, re, subprocess, sys, urllib.request

SEZON = "2026-27"
BEKLE = 135     # dk: başlama saatinden sonra en az bu kadar geçmeden skor "maç bitti" sayılmaz (devam eden maç yazılmasın)
TEKRAR = 45     # dk: skor yazıldıktan sonra bu kadar süre yeniden bakılır (düzeltme olursa yakalansın)
SIK = 360       # dk: başlama saatinden sonraki ilk 6 saat her turda bakılır
IZLE = 2880     # dk: sonrasında 2 güne kadar yalnız saat başı turlarında bakılır; ondan sonrası günlük işe kalır
KOK = os.path.dirname(os.path.abspath(__file__))
MACLAR = os.path.join(KOK, "data", "temiz", SEZON, "maclar.csv")          # günlük işin kesinleştirdiği sonuçlar
HAFTA = os.path.join(KOK, "data", "tff", SEZON, "hafta")                  # günlük işin kaydettiği hafta sayfaları (maç saatleri)
CIKTI = os.path.join(KOK, "data", "canli", "sonuclar.json")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
AD = {  # TFF'deki ad -> uygulamadaki ad (motor/guncelle.py'deki TM + AD ile aynı)
    "AMED SPORTİF FAALİYETLER": "Amedspor", "ARCA ÇORUM FK": "Çorum FK", "BEŞİKTAŞ A.Ş.": "Beşiktaş", "CORENDON ALANYASPOR": "Alanyaspor",
    "ERZURUMSPOR FK": "Erzurumspor FK", "EYÜPSPOR": "Eyüpspor", "FENERBAHÇE A.Ş.": "Fenerbahçe", "GALATASARAY A.Ş.": "Galatasaray",
    "GAZİANTEP FUTBOL KULÜBÜ A.Ş.": "Gaziantep FK", "GENÇLERBİRLİĞİ": "Gençlerbirliği", "GÖZTEPE A.Ş.": "Göztepe", "KASIMPAŞA A.Ş.": "Kasımpaşa",
    "KOCAELİSPOR": "Kocaelispor", "SAMSUNSPOR A.Ş.": "Samsunspor", "TRABZONSPOR A.Ş.": "Trabzonspor", "TÜMOSAN KONYASPOR": "Konyaspor",
    "ÇAYKUR RİZESPOR A.Ş.": "Rizespor", "İSTANBUL BAŞAKŞEHİR FK": "Başakşehir"}
SATIR = re.compile(r'dtlHaftaninMaclari_ctl\d+_lblTarih">\s*([\d.]*)\s*</span>.*?_lblSaat">\s*([\d:]*)\s*</span>.*?_Label4">(.*?)</span>'
                   r'.*?macId=(\d+).*?_Label5">\s*(\d*)\s*</span>.*?_Label6">\s*(\d*)\s*</span>.*?_Label1">(.*?)</span>', re.S)

def uyar(m): print(f"::warning::{m}")
def simdi():   # Türkiye saati (UTC+3); deneme için SONUC_SIMDI=2026-12-04T22:30
    s = os.environ.get("SONUC_SIMDI")
    return datetime.datetime.fromisoformat(s) if s else datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + datetime.timedelta(hours=3)

def satirlar(metin):
    """Hafta sayfasındaki maç satırları: (macId, başlama zamanı | None, ev, dep, ev gol | None, dep gol | None)"""
    out = []
    for t, s, ev, mid, g1, g2, dep in SATIR.findall(metin):
        try: bas = datetime.datetime.strptime(f"{t} {s}", "%d.%m.%Y %H:%M")
        except ValueError: bas = None
        ad = lambda x: " ".join(html.unescape(re.sub(r"<[^>]+>", "", x)).split())
        out.append((mid, bas, ad(ev), ad(dep), int(g1) if g1 else None, int(g2) if g2 else None))
    return out

def indir(w):
    url = f"https://www.tff.org/Default.aspx?pageID=198&hafta={w}"
    try:
        b = subprocess.run(["curl", "-sS", "-m", "40", "--retry", "2", "-A", UA, "-H", "Accept-Language: tr-TR,tr;q=0.9", url], capture_output=True, timeout=150).stdout
    except Exception:
        try: b = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=40).read()
        except Exception as e: uyar(f"TFF hafta {w} alınamadı: {type(e).__name__}"); return None
    if not b or len(b) < 2000: uyar(f"TFF hafta {w}: boş yanıt"); return None
    return b.decode("cp1254", "ignore")

def main():
    an = simdi(); dk = lambda bas: (an - bas).total_seconds() / 60
    # 1) fikstür: günlük işin kaydettiği hafta sayfalarından maç numarası -> (hafta, başlama zamanı)
    fiks = {}
    for w in range(1, 39):
        fp = os.path.join(HAFTA, f"hafta_{w:02d}.html")
        if not os.path.exists(fp): continue
        for mid, bas, *_ in satirlar(open(fp, encoding="utf-8", errors="ignore").read()):
            if bas: fiks[mid] = (w, bas)
    # 2) kesin sonuçlar (günlük iş) + önceki turlarda yazılanlar
    kesin = {}
    if os.path.exists(MACLAR):
        for r in csv.DictReader(open(MACLAR, encoding="utf-8")):
            ev, dep = AD.get(r["ev"]), AD.get(r["dep"])
            if not ev or not dep: uyar(f"takım adı eşleşmedi: {r['ev']} / {r['dep']}"); continue
            tarih = r["tarih"] or (fiks[r["macId"]][1].strftime("%Y-%m-%d") if r["macId"] in fiks else "")   # maç sayfasında tarih okunamadıysa fikstürden
            kesin[r["macId"]] = [tarih, ev, dep, int(r["ev_gol"]), int(r["dep_gol"]), int(r["macId"])]
    onceki = []
    if os.path.exists(CIKTI):
        try: onceki = json.load(open(CIKTI, encoding="utf-8")).get("maclar", [])
        except Exception: onceki = []
    sonuc = {str(m[5]): m for m in onceki if len(m) == 6}
    sonuc.update(kesin)
    # 3) hangi haftalara bakılacak: başlamasının üstünden BEKLE dk geçmiş, skoru henüz yok (ya da yeni yazılmış) maçlar
    bak = {w for mid, (w, bas) in fiks.items() if mid not in kesin and BEKLE <= dk(bas) <= IZLE
           and (mid not in sonuc or dk(bas) <= BEKLE + TEKRAR) and (dk(bas) <= SIK or an.minute < 15)}
    print(f"saat (TR) {an:%Y-%m-%d %H:%M} | fikstürde {len(fiks)} maç | kayıtlı sonuç {len(sonuc)} | bakılacak hafta: {sorted(bak) or 'yok'}")
    # 4) TFF'den o haftaların sayfası (hafta başına tek istek)
    for w in sorted(bak):
        metin = indir(w)
        if not metin: continue
        for mid, bas, ev, dep, g1, g2 in satirlar(metin):
            if mid in kesin or g1 is None or g2 is None or not bas or dk(bas) < BEKLE: continue
            e, d = AD.get(ev), AD.get(dep)
            if not e or not d: uyar(f"takım adı eşleşmedi: {ev} / {dep}"); continue
            yeni = [bas.strftime("%Y-%m-%d"), e, d, g1, g2, int(mid)]
            if sonuc.get(mid) != yeni: print(f"  yeni sonuç: {e} {g1}-{g2} {d} ({bas:%d.%m %H:%M})")
            sonuc[mid] = yeni
    # 5) yaz (yalnız içerik değiştiyse; dosyadaki saat son değişikliğin saati)
    liste = sorted(sonuc.values(), key=lambda m: (m[0], m[5]))
    if liste == sorted(onceki, key=lambda m: (m[0], m[5]) if len(m) == 6 else ("", 0)) and os.path.exists(CIKTI):
        print("değişiklik yok"); return
    os.makedirs(os.path.dirname(CIKTI), exist_ok=True)
    guncel = (an - datetime.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(CIKTI, "w", encoding="utf-8", newline="\n") as f:
        f.write('{"guncel":"%s","sezon":"%s","maclar":[\n' % (guncel, SEZON))
        f.write(",\n".join(json.dumps(m, ensure_ascii=False, separators=(",", ":")) for m in liste))
        f.write("\n]}\n")
    print(f"yazıldı: {len(liste)} maç")

if __name__ == "__main__":
    main()
