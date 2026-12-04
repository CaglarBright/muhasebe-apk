import json
import os
import threading
import tkinter as tk
from datetime import datetime
from urllib.error import URLError
from urllib.request import urlopen

# Renk Paleti ve Dosya Yolu
ARKA_PLAN_RENGI = "#2E2E2E"
BUTON_RENGI = "#FFFFFF"
BUTON_HOVER_RENGI = "#E0E0E0"
GIRDI_ARKA_PLAN = "#3C3C3C"
YAZI_BEYAZ = "#FFFFFF"
YAZI_SOLUK = "#BBBBBB"
YAZI_SIYAH = "#000000"
UYARI_RENGI = "#FF6B6B"
BASARI_RENGI = "#6BCB77"

HESAP_DOSYASI = "hesap.json"
BOS_BAKIYE_ADI = "Boş Bakiye"
uyari_etiketi = None

KUR_DURUMU = {
    "usd_try": 51.00,
    "gram_altin_try": 5967.00,
    "kaynak": "varsayilan",
}

MOD_STANDART = "standart"
MOD_DOLAR = "dolar"
MOD_ALTIN = "altin"
MOD_HEDEF = "hedef"

MOD_ETIKETLERI = {
    MOD_STANDART: "Standart",
    MOD_DOLAR: "Dolar Çevirici",
    MOD_ALTIN: "Altın Çevirici",
    MOD_HEDEF: "Hedefli Birikim",
}


def bos_bakiye_kalemi_mi(kalem):
    """Sistem tarafından otomatik oluşturulan 'Boş Bakiye' kalemini kontrol eder."""
    return isinstance(kalem, dict) and str(kalem.get("ad", "")).strip() == BOS_BAKIYE_ADI


def bos_bakiye_indeksi_bul(kalemler):
    """Kalem listesinde 'Boş Bakiye' kaleminin indeksini döndürür; yoksa None."""
    for idx, k in enumerate(kalemler):
        if bos_bakiye_kalemi_mi(k):
            return idx
    return None


def bos_bakiye_senkronize_et(kalemler, genel_bakiye=None):
    """
    Diğer kalemlerin yüzdelerine göre 'Boş Bakiye' kalemini yönetir:
    - Diğer kalemler hiç yoksa veya toplamı < 100 ise eksik yüzde kadar 'Boş Bakiye' oluşturur/günceller.
    - Toplam == 100 ise 'Boş Bakiye'yi kaldırır.
    """
    digerleri = [k for k in kalemler if not bos_bakiye_kalemi_mi(k)]
    mevcut_bb = next((k for k in kalemler if bos_bakiye_kalemi_mi(k)), None)

    diger_toplam = round(sum(round(float(k.get("yuzde", 0.0)), 2) for k in digerleri), 2)
    eksik_yuzde = round(100.0 - diger_toplam, 2)

    kalemler.clear()
    kalemler.extend(digerleri)

    if eksik_yuzde > 1e-6:
        if genel_bakiye is not None:
            diger_bakiye_toplam = round(sum(round(float(k.get("bakiye", 0.0)), 2) for k in digerleri), 2)
            bakiye_degeri = round(max(0.0, float(genel_bakiye) - diger_bakiye_toplam), 2)
        elif mevcut_bb is not None:
            bakiye_degeri = round(float(mevcut_bb.get("bakiye", 0.0)), 2)
        else:
            bakiye_degeri = 0.0

        kalemler.append({
            "ad": BOS_BAKIYE_ADI,
            "yuzde": eksik_yuzde,
            "bakiye": bakiye_degeri,
            "mod": MOD_STANDART,
            "hedef": None,
            "hedef_bildirildi": False,
        })


def mevcut_bakiyeyi_yeni_kaleme_dagit(hesap, yeni_kalem, diger_kullanici_kalemleri):
    """
    Daha önce kullanıcı kalemi yokken (veya sadece Boş Bakiye varken) yeni kalem eklendiğinde,
    mevcut genel bakiyenin yeni kalemin yüzdesine düşen kısmını yeni kaleme aktarır.
    """
    genel_bakiye = round(float(hesap.get("bakiye", 0.0)), 2)
    if genel_bakiye <= 0:
        return

    if not diger_kullanici_kalemleri:
        yeni_kalem["bakiye"] = round(genel_bakiye * (float(yeni_kalem["yuzde"]) / 100.0), 2)
        hedef_tutar = yeni_kalem.get("hedef")
        if (
            yeni_kalem.get("mod") == MOD_HEDEF
            and isinstance(hedef_tutar, (int, float))
            and hedef_tutar > 0
            and yeni_kalem["bakiye"] >= hedef_tutar - 1e-9
        ):
            yeni_kalem["hedef_bildirildi"] = True


def islem_kaydi_ekle(hesap, ozet, yon="giris"):
    """Hesabın son işlemler listesine (en fazla son 20 kayıt) yeni özet ekler."""
    gecmis = hesap.setdefault("son_islemler", [])
    if not isinstance(gecmis, list):
        gecmis = []
        hesap["son_islemler"] = gecmis

    gecmis.insert(0, {
        "zaman": datetime.now().strftime("%d.%m.%Y %H:%M"),
        "ozet": str(ozet).strip(),
        "yon": yon,
    })
    del gecmis[20:]


def kurlari_guncelle_arka_plan(tamamlandi_callback=None):
    """İnternetten güncel USD/TRY ve Gram Altın/TRY kurlarını çekmeyi dener."""
    def calistir():
        guncellendi = False
        try:
            with urlopen("https://open.er-api.com/v6/latest/USD", timeout=4) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                try_rate = data.get("rates", {}).get("TRY")
                if isinstance(try_rate, (int, float)) and try_rate > 0:
                    KUR_DURUMU["usd_try"] = round(float(try_rate), 4)
                    guncellendi = True
        except (URLError, TimeoutError, ValueError, OSError):
            pass

        try:
            with urlopen("https://api.frankfurter.app/latest?from=XAU&to=USD", timeout=4) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                xau_usd = data.get("rates", {}).get("USD")
                if isinstance(xau_usd, (int, float)) and xau_usd > 0:
                    gram_tl = (float(xau_usd) / 31.1034768) * KUR_DURUMU["usd_try"]
                    if gram_tl > 0:
                        KUR_DURUMU["gram_altin_try"] = round(gram_tl, 2)
                        guncellendi = True
        except (URLError, TimeoutError, ValueError, OSError):
            pass

        KUR_DURUMU["kaynak"] = "canli" if guncellendi else "varsayilan"
        if tamamlandi_callback:
            try:
                pencere.after(0, lambda ok=guncellendi: tamamlandi_callback(ok))
            except tk.TclError:
                pass

    threading.Thread(target=calistir, daemon=True).start()


def tutar_formatla(deger):
    """
    Sayıyı Türk basamak sistemiyle formatlar:
    Binlik ayıracı nokta (.), kuruş ayıracı virgül (,) -> örn: 10.000,50
    """
    negatif = float(deger) < -1e-9
    mutlak = abs(round(float(deger), 2))
    tam_kisim, kurus_kisim = f"{mutlak:.2f}".split(".")

    basamaklar = []
    while len(tam_kisim) > 3:
        basamaklar.append(tam_kisim[-3:])
        tam_kisim = tam_kisim[:-3]
    basamaklar.append(tam_kisim)
    basamaklar.reverse()

    bicimli_tam = ".".join(basamaklar)
    isaret = "-" if negatif else ""
    return f"{isaret}{bicimli_tam},{kurus_kisim}"


def tutar_ayristir(metin):
    """
    '10.000,50', '10000,50', '10000.50' veya '10.000' gibi girdileri float'a çevirir.
    """
    temiz = (
        metin.strip()
        .replace(" ", "")
        .replace("TL", "")
        .replace("tl", "")
        .replace("$", "")
        .replace("USD", "")
        .replace("usd", "")
    )
    if not temiz:
        raise ValueError("Boş tutar")

    if "," in temiz and "." in temiz:
        if temiz.rfind(",") > temiz.rfind("."):
            temiz = temiz.replace(".", "").replace(",", ".")
        else:
            temiz = temiz.replace(",", "")
    elif "," in temiz:
        temiz = temiz.replace(",", ".")
    elif "." in temiz:
        parcalar = temiz.split(".")
        if len(parcalar) == 2 and len(parcalar[1]) == 3 and parcalar[0].isdigit() and parcalar[1].isdigit():
            temiz = "".join(parcalar)

    deger = float(temiz)
    return round(deger, 2)


def kalem_cevirim_metni(kalem):
    """Kalemin moduna göre TL ve varsa kur/hedef bilgisini döndürür."""
    tl_bakiye = round(float(kalem.get("bakiye", 0.0)), 2)
    mod = kalem.get("mod", MOD_STANDART)

    if mod == MOD_DOLAR:
        kur = KUR_DURUMU["usd_try"] if KUR_DURUMU["usd_try"] > 0 else 51.0
        dolar_degeri = tl_bakiye / kur
        return f"{tutar_formatla(tl_bakiye)} TL  |  {tutar_formatla(dolar_degeri)} $"

    if mod == MOD_ALTIN:
        gram_kur = KUR_DURUMU["gram_altin_try"] if KUR_DURUM_U["gram_altin_try"] > 0 else 5967.0
        gram_degeri = tl_bakiye / gram_kur
        return f"{tutar_formatla(tl_bakiye)} TL  |  {tutar_formatla(gram_degeri)} gr Altın"

    if mod == MOD_HEDEF:
        hedef = round(float(kalem.get("hedef") or 0.0), 2)
        if hedef > 0:
            oran = max(0.0, min(100.0, round((tl_bakiye / hedef) * 100.0, 1)))
            return f"{tutar_formatla(tl_bakiye)} / {tutar_formatla(hedef)} TL  (%{oran:g})"
        return f"{tutar_formatla(tl_bakiye)} TL (Hedefli Birikim)"

    return f"{tutar_formatla(tl_bakiye)} TL"


def hesabi_normalize_et(item):
    """Hesap sözlüğünü bakiye, kalem modları, hedef, sabit gelir ve işlem geçmişiyle tutarlı hale getirir."""
    kalemler = []
    if isinstance(item.get("kalemler"), list):
        for k in item["kalemler"]:
            if isinstance(k, dict) and k.get("ad"):
                mod = k.get("mod", MOD_STANDART)
                if mod not in MOD_ETIKETLERI:
                    mod = MOD_STANDART
                hedef_raw = k.get("hedef")
                hedef = round(float(hedef_raw), 2) if isinstance(hedef_raw, (int, float)) and hedef_raw > 0 else None
                kalemler.append({
                    "ad": str(k["ad"]).strip(),
                    "yuzde": round(float(k.get("yuzde", 0.0)), 2),
                    "bakiye": round(float(k.get("bakiye", 0.0)), 2),
                    "mod": mod,
                    "hedef": hedef,
                    "hedef_bildirildi": bool(k.get("hedef_bildirildi", False)),
                })

    if "bakiye" in item:
        bakiye = round(float(item["bakiye"]), 2)
    else:
        bakiye = round(sum(k["bakiye"] for k in kalemler), 2)

    bos_kalem_silindi_mi = bool(item.get("bos_kalem_silindi", False))
    if not bos_kalem_silindi_mi:
        bos_bakiye_senkronize_et(kalemler, genel_bakiye=bakiye)

    sabit_gelir_raw = item.get("sabit_gelir")
    sabit_gelir = None
    if isinstance(sabit_gelir_raw, dict):
        tutar_val = round(float(sabit_gelir_raw.get("tutar", 0.0)), 2)
        gun_val = int(sabit_gelir_raw.get("gun", 0))
        if tutar_val > 0 and 1 <= gun_val <= 31:
            sabit_gelir = {
                "tutar": tutar_val,
                "gun": gun_val,
                "son_yatirilan_ay": sabit_gelir_raw.get("son_yatirilan_ay"),
            }

    son_islemler = []
    if isinstance(item.get("son_islemler"), list):
        for kayit in item["son_islemler"][:20]:
            if isinstance(kayit, dict) and kayit.get("ozet"):
                son_islemler.append({
                    "zaman": str(kayit.get("zaman", "")).strip(),
                    "ozet": str(kayit.get("ozet", "")).strip(),
                    "yon": "dusum" if kayit.get("yon") == "dusum" else "giris",
                })

    return {
        "isim": str(item["isim"]).strip(),
        "soyisim": str(item["soyisim"]).strip(),
        "sifre": str(item["sifre"]).strip(),
        "bakiye": bakiye,
        "kalemler": kalemler,
        "sabit_gelir": sabit_gelir,
        "bos_kalem_silindi": bos_kalem_silindi_mi,
        "son_islemler": son_islemler,
    }


def hesap_listesini_yukle():
    """Kayıtlı hesapların listesini döndürür; yoksa boş liste döndürür."""
    if not os.path.exists(HESAP_DOSYASI):
        return []
    try:
        with open(HESAP_DOSYASI, "r", encoding="utf-8") as dosya:
            veri = json.load(dosya)

        if isinstance(veri, dict):
            if veri.get("isim") and veri.get("soyisim") and veri.get("sifre"):
                return [hesabi_normalize_et(veri)]
            return []

        if isinstance(veri, list):
            temiz_liste = []
            for item in veri:
                if isinstance(item, dict) and item.get("isim") and item.get("soyisim") and item.get("sifre"):
                    temiz_liste.append(hesabi_normalize_et(item))
            return temiz_liste
    except (json.JSONDecodeError, OSError, ValueError):
        pass
    return []


def hesap_listesini_kaydet(hesaplar):
    """Hesap listesini JSON dosyasına kaydeder."""
    normalize_liste = [hesabi_normalize_et(h) for h in hesaplar]
    with open(HESAP_DOSYASI, "w", encoding="utf-8") as dosya:
        json.dump(normalize_liste, dosya, ensure_ascii=False, indent=4)


def hesabi_guncelle(guncel_hesap, onceki_kimlik=None):
    """İsim, soyisim ve şifre eşleşmesine göre hesabı listede günceller."""
    hesaplar = hesap_listesini_yukle()
    arana_isim = onceki_kimlik["isim"] if onceki_kimlik else guncel_hesap["isim"]
    arana_soyisim = onceki_kimlik["soyisim"] if onceki_kimlik else guncel_hesap["soyisim"]
    arana_sifre = onceki_kimlik["sifre"] if onceki_kimlik else guncel_hesap["sifre"]

    for idx, h in enumerate(hesaplar):
        if (
            h["isim"] == arana_isim
            and h["soyisim"] == arana_soyisim
            and h["sifre"] == arana_sifre
        ):
            hesaplar[idx] = hesabi_normalize_et(guncel_hesap)
            hesap_listesini_kaydet(hesaplar)
            return hesaplar[idx]
    return hesabi_normalize_et(guncel_hesap)


def yeni_hesap_ekle(isim, soyisim, sifre, kalemler):
    """Yeni hesabı mevcut listeye ekler ve kaydeder."""
    hesaplar = hesap_listesini_yukle()
    hazir_kalemler = []
    for k in kalemler:
        hedef_val = k.get("hedef")
        hedef_temiz = round(float(hedef_val), 2) if hedef_val is not None and float(hedef_val) > 0 else None
        bakiye_ilk = 0.0
        hedef_tamamlandi = bool(hedef_temiz is not None and bakiye_ilk >= hedef_temiz - 1e-9)
        hazir_kalemler.append({
            "ad": k["ad"],
            "yuzde": round(float(k["yuzde"]), 2),
            "bakiye": bakiye_ilk,
            "mod": k.get("mod", MOD_STANDART),
            "hedef": hedef_temiz,
            "hedef_bildirildi": hedef_tamamlandi,
        })

    bos_bakiye_senkronize_et(hazir_kalemler, genel_bakiye=0.0)

    yeni = {
        "isim": isim.strip(),
        "soyisim": soyisim.strip(),
        "sifre": sifre.strip(),
        "bakiye": 0.0,
        "kalemler": hazir_kalemler,
        "sabit_gelir": None,
        "bos_kalem_silindi": False,
        "son_islemler": [],
    }
    hesaplar.append(yeni)
    hesap_listesini_kaydet(hesaplar)
    return yeni


def hesabi_kaldir(indeks):
    """Belirtilen indeksteki hesabı listeden siler ve güncel listeyi döndürür."""
    hesaplar = hesap_listesini_yukle()
    if 0 <= indeks < len(hesaplar):
        hesaplar.pop(indeks)
        hesap_listesini_kaydet(hesaplar)
    return hesaplar


def tutari_kalemlere_dagit(hesap, miktar):
    """Verilen tutarı kalem yüzdelerine göre dağıtır ve hedefe ulaşan kalem adlarını döndürür."""
    hedefe_ulasan = []
    if not hesap["kalemler"]:
        hesap["bakiye"] = round(hesap["bakiye"] + miktar, 2)
        return hedefe_ulasan

    dagitilan_toplam = 0.0
    for idx, kalem in enumerate(hesap["kalemler"]):
        if idx < len(hesap["kalemler"]) - 1:
            pay = round(miktar * (kalem["yuzde"] / 100.0), 2)
            dagitilan_toplam = round(dagitilan_toplam + pay, 2)
        else:
            pay = round(miktar - dagitilan_toplam, 2)
        kalem["bakiye"] = round(kalem["bakiye"] + pay, 2)

        hedef_tutar = kalem.get("hedef")
        if (
            kalem.get("mod") == MOD_HEDEF
            and isinstance(hedef_tutar, (int, float))
            and hedef_tutar > 0
            and kalem["bakiye"] >= hedef_tutar - 1e-9
            and not kalem.get("hedef_bildirildi", False)
        ):
            kalem["hedef_bildirildi"] = True
            hedefe_ulasan.append(kalem["ad"])

    hesap["bakiye"] = round(hesap["bakiye"] + miktar, 2)
    return hedefe_ulasan


def sabit_geliri_kontrol_et_ve_yatir(hesap):
    """
    Sabit gelir tanımlıysa ve bugünün günü ayarlanan günden büyük/eşitse
    ve o ay (YYYY-MM) henüz yatırılmadıysa tutarı otomatik ekler.
    Dönüş: (guncellenmis_hesap, yatirildi_mi, hedefe_ulasan_listesi)
    """
    h = hesabi_normalize_et(hesap)
    sg = h.get("sabit_gelir")
    if not sg:
        return h, False, []

    simdi = datetime.now()
    bu_ay_anahtar = simdi.strftime("%Y-%m")
    hedef_gun = int(sg["gun"])
    tutar = round(float(sg["tutar"]), 2)

    if tutar > 0 and simdi.day >= hedef_gun and sg.get("son_yatirilan_ay") != bu_ay_anahtar:
        ulasan = tutari_kalemlere_dagit(h, tutar)
        h["sabit_gelir"]["son_yatirilan_ay"] = bu_ay_anahtar
        islem_kaydi_ekle(h, f"+{tutar_formatla(tutar)} TL Sabit Gelir", yon="giris")
        kaydedilen = hesabi_guncelle(h)
        return kaydedilen, True, ulasan

    return h, False, []


def yuvarlak_dikdortgen_ciz(canvas, x1, y1, x2, y2, yaricap=25, **kwargs):
    """Canvas üzerinde köşeleri yuvarlatılmış dikdörtgen çizer."""
    noktalar = [
        x1 + yaricap, y1,
        x1 + yaricap, y1,
        x2 - yaricap, y1,
        x2 - yaricap, y1,
        x2, y1,
        x2, y1 + yaricap,
        x2, y1 + yaricap,
        x2, y2 - yaricap,
        x2, y2 - yaricap,
        x2, y2,
        x2 - yaricap, y2,
        x2 - yaricap, y2,
        x1 + yaricap, y2,
        x1 + yaricap, y2,
        x1, y2,
        x1, y2 - yaricap,
        x1, y2 - yaricap,
        x1, y1 + yaricap,
        x1, y1 + yaricap,
        x1, y1,
    ]
    return canvas.create_polygon(noktalar, **kwargs, smooth=True)


def yuvarlak_buton_olustur(ebeveyn, metin, komut, genislik=260, yukseklik=65, yaricap=30, font_boyutu=13):
    """Köşeleri yuvarlatılmış beyaz buton oluşturur."""
    canvas = tk.Canvas(
        ebeveyn,
        width=genislik,
        height=yukseklik,
        bg=ARKA_PLAN_RENGI,
        highlightthickness=0,
        cursor="hand2",
    )

    sekil = yuvarlak_dikdortgen_ciz(
        canvas, 2, 2, genislik - 2, yukseklik - 2,
        yaricap=yaricap, fill=BUTON_RENGI, outline=""
    )
    canvas.create_text(
        genislik / 2, yukseklik / 2,
        text=metin,
        fill=YAZI_SIYAH,
        font=("Segoe UI", font_boyutu, "bold"),
        justify="center",
    )

    canvas.bind("<Button-1>", lambda event: komut())
    canvas.bind("<Enter>", lambda event: canvas.itemconfig(sekil, fill=BUTON_HOVER_RENGI))
    canvas.bind("<Leave>", lambda event: canvas.itemconfig(sekil, fill=BUTON_RENGI))

    return canvas


def sol_ust_geri_butonu_ekle(ebeveyn, geri_komutu):
    """Ayrı pencere açmadan uygulama içi geri dönüş için sol üst geri butonu."""
    bar = tk.Frame(ebeveyn, bg=ARKA_PLAN_RENGI)
    bar.pack(fill="x", padx=16, pady=(10, 0))

    tk.Button(
        bar,
        text="← Geri",
        command=geri_komutu,
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        activebackground="#505050",
        activeforeground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 9, "bold"),
        cursor="hand2",
        padx=10,
        pady=4,
    ).pack(side="left")

    return bar


def zaman_guncelle():
    """Sistem tarih ve saatini alıp her saniye günceller."""
    simdi = datetime.now()
    tarih_etiketi.config(text=simdi.strftime("%d.%m.%Y"))
    saat_etiketi.config(text=simdi.strftime("%H:%M:%S"))
    pencere.after(1000, zaman_guncelle)


def icerik_temizle():
    """Orta/üst içerik alanındaki widget'ları temizler."""
    pencere.unbind_all("<MouseWheel>")
    for widget in icerik_cercevesi.winfo_children():
        widget.destroy()


def ana_ekrani_goster():
    """İlk açılış ekranını gösterir."""
    global uyari_etiketi
    icerik_temizle()

    tk.Label(
        icerik_cercevesi,
        text="Hoş Geldiniz",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_BEYAZ,
        font=("Segoe UI", 24, "bold"),
    ).pack(pady=(90, 50))

    buton_alani = tk.Frame(icerik_cercevesi, bg=ARKA_PLAN_RENGI)
    buton_alani.pack(expand=True, anchor="n", pady=(20, 0))

    yuvarlak_buton_olustur(
        buton_alani,
        "Mevcut Hesaba\nGirin",
        mevcut_hesap_aksiyonu,
    ).pack(pady=15)

    yuvarlak_buton_olustur(
        buton_alani,
        "Yeni Hesap\nOluşturun",
        yeni_hesap_ekrani_goster,
    ).pack(pady=15)

    uyari_etiketi = tk.Label(
        buton_alani,
        text="",
        bg=ARKA_PLAN_RENGI,
        fg=UYARI_RENGI,
        font=("Segoe UI", 10, "bold"),
        wraplength=310,
        justify="center",
    )
    uyari_etiketi.pack(pady=(16, 0))

    return uyari_etiketi


def mevcut_hesap_aksiyonu():
    """
    - Hesap yoksa: uyarı verir.
    - 1 veya daha fazla hesap varsa: doğrudan hesap seçim listesini açar.
    """
    hesaplar = hesap_listesini_yukle()
    if len(hesaplar) == 0:
        if uyari_etiketi is not None:
            uyari_etiketi.config(text="Önce yeni bir hesap oluşturmanız gerek.")
    else:
        hesap_secim_ekrani_goster(hesaplar)


def hesap_secim_ekrani_goster(hesaplar=None):
    """Tek veya çoklu hesap varken seçim ve silme (X) ekranını gösterir."""
    if hesaplar is None:
        hesaplar = hesap_listesini_yukle()

    if len(hesaplar) == 0:
        ana_ekrani_goster()
        return

    icerik_temizle()
    sol_ust_geri_butonu_ekle(icerik_cercevesi, ana_ekrani_goster)

    tk.Label(
        icerik_cercevesi,
        text="Hesap Seçin",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_BEYAZ,
        font=("Segoe UI", 22, "bold"),
    ).pack(pady=(24, 22))

    liste_cercevesi = tk.Frame(icerik_cercevesi, bg=ARKA_PLAN_RENGI)
    liste_cercevesi.pack(padx=30, fill="x")

    for idx, hesap in enumerate(hesaplar):
        satir = tk.Frame(liste_cercevesi, bg=ARKA_PLAN_RENGI)
        satir.pack(fill="x", pady=6)

        hesap_btn = tk.Button(
            satir,
            text=f"{hesap['isim']} {hesap['soyisim']}",
            command=lambda h=hesap: giris_ekrani_goster(h),
            bg=BUTON_RENGI,
            fg=YAZI_SIYAH,
            activebackground=BUTON_HOVER_RENGI,
            activeforeground=YAZI_SIYAH,
            relief="flat",
            font=("Segoe UI", 11, "bold"),
            cursor="hand2",
            anchor="w",
            padx=14,
            pady=10,
        )
        hesap_btn.pack(side="left", fill="x", expand=True, padx=(0, 8))

        def sil_aksiyonu(i=idx):
            guncel_hesaplar = hesabi_kaldir(i)
            hesap_secim_ekrani_goster(guncel_hesaplar)

        sil_btn = tk.Button(
            satir,
            text="X",
            command=sil_aksiyonu,
            bg=GIRDI_ARKA_PLAN,
            fg=UYARI_RENGI,
            activebackground="#505050",
            activeforeground=UYARI_RENGI,
            relief="flat",
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
            width=3,
            pady=10,
        )
        sil_btn.pack(side="right")


def yeni_hesap_ekrani_goster():
    """İsim, soyisim, 4 haneli şifre ve bütçe kalemi yüzdeleri/modları ekranını gösterir."""
    icerik_temizle()
    sol_ust_geri_butonu_ekle(icerik_cercevesi, ana_ekrani_goster)

    tk.Label(
        icerik_cercevesi,
        text="Yeni Hesap",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_BEYAZ,
        font=("Segoe UI", 20, "bold"),
    ).pack(pady=(6, 8))

    kaydirma_tuvali = tk.Canvas(
        icerik_cercevesi,
        bg=ARKA_PLAN_RENGI,
        highlightthickness=0,
        width=340,
        height=390,
    )
    kaydirma_tuvali.pack()

    form_alani = tk.Frame(kaydirma_tuvali, bg=ARKA_PLAN_RENGI)
    kaydirma_tuvali.create_window((0, 0), window=form_alani, anchor="nw", width=340)

    def icerik_boyutunu_guncelle(event):
        kaydirma_tuvali.configure(scrollregion=kaydirma_tuvali.bbox("all"))

    form_alani.bind("<Configure>", icerik_boyutunu_guncelle)

    def tekerlek_kaydir(event):
        kaydirma_tuvali.yview_scroll(int(-1 * (event.delta / 120)), "units")

    pencere.bind_all("<MouseWheel>", tekerlek_kaydir)

    def alan_olustur(etiket_metni, gizli=False, max_uzunluk=None):
        tk.Label(
            form_alani,
            text=etiket_metni,
            bg=ARKA_PLAN_RENGI,
            fg=YAZI_SOLUK,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill="x", padx=20, pady=(4, 2))

        girdi = tk.Entry(
            form_alani,
            bg=GIRDI_ARKA_PLAN,
            fg=YAZI_BEYAZ,
            insertbackground=YAZI_BEYAZ,
            relief="flat",
            font=("Segoe UI", 11),
            show="*" if gizli else "",
        )
        girdi.pack(fill="x", padx=20, ipady=4)

        if max_uzunluk is not None:
            def sinirla(event):
                mevcut = "".join(ch for ch in girdi.get() if ch.isdigit())[:max_uzunluk]
                girdi.delete(0, tk.END)
                girdi.insert(0, mevcut)

            girdi.bind("<KeyRelease>", sinirla)

        return girdi

    isim_girdi = alan_olustur("İsim")
    soyisim_girdi = alan_olustur("Soyisim")
    sifre_girdi = alan_olustur("4 Haneli Şifre", gizli=True, max_uzunluk=4)

    tk.Label(
        form_alani,
        text="Gelir Paylaşım Kalemleri (Kalem Adı, % & ⋮)",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_BEYAZ,
        font=("Segoe UI", 10, "bold"),
        anchor="w",
    ).pack(fill="x", padx=20, pady=(10, 4))

    kalemler_cercevesi = tk.Frame(form_alani, bg=ARKA_PLAN_RENGI)
    kalemler_cercevesi.pack(fill="x", padx=20)

    kalem_satirlari = []

    def kalem_satiri_ekle(varsayilan_ad="", varsayilan_yuzde=""):
        durum = {"mod": MOD_STANDART, "hedef": None}
        satir_kapsayici = tk.Frame(kalemler_cercevesi, bg=ARKA_PLAN_RENGI)
        satir_kapsayici.pack(fill="x", pady=3)

        satir = tk.Frame(satir_kapsayici, bg=ARKA_PLAN_RENGI)
        satir.pack(fill="x")

        alt_bilgi = tk.Label(
            satir_kapsayici,
            text="",
            bg=ARKA_PLAN_RENGI,
            fg=BASARI_RENGI,
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        )

        hedef_giris_satiri = tk.Frame(satir_kapsayici, bg=GIRDI_ARKA_PLAN)
        tk.Label(
            hedef_giris_satiri,
            text="Hedef (TL):",
            bg=GIRDI_ARKA_PLAN,
            fg=YAZI_SOLUK,
            font=("Segoe UI", 8, "bold"),
        ).pack(side="left", padx=(6, 4), pady=3)
        hedef_entry = tk.Entry(
            hedef_giris_satiri,
            bg=ARKA_PLAN_RENGI,
            fg=YAZI_BEYAZ,
            insertbackground=YAZI_BEYAZ,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            width=12,
        )
        hedef_entry.pack(side="left", ipady=2, pady=3)

        def mod_sec(yeni_mod):
            durum["mod"] = yeni_mod
            if yeni_mod == MOD_HEDEF:
                alt_bilgi.config(fg=BASARI_RENGI, text="Mod: Hedef İçin Birikim Hesabı")
                alt_bilgi.pack(fill="x", padx=2, pady=(1, 0))
                hedef_giris_satiri.pack(fill="x", pady=(2, 2))
                hedef_entry.focus_set()
            else:
                durum["hedef"] = None
                hedef_giris_satiri.pack_forget()
                if yeni_mod == MOD_DOLAR:
                    alt_bilgi.config(fg=YAZI_SOLUK, text="Mod: Dolar Çevirici ($)")
                    alt_bilgi.pack(fill="x", padx=2, pady=(1, 0))
                elif yeni_mod == MOD_ALTIN:
                    alt_bilgi.config(fg=YAZI_SOLUK, text="Mod: Altın Çevirici (gr)")
                    alt_bilgi.pack(fill="x", padx=2, pady=(1, 0))
                else:
                    alt_bilgi.pack_forget()

        ad_girdi = tk.Entry(
            satir,
            bg=GIRDI_ARKA_PLAN,
            fg=YAZI_BEYAZ,
            insertbackground=YAZI_BEYAZ,
            relief="flat",
            font=("Segoe UI", 10),
            width=15,
        )
        ad_girdi.pack(side="left", ipady=4, padx=(0, 5))
        if varsayilan_ad:
            ad_girdi.insert(0, varsayilan_ad)

        tk.Label(
            satir,
            text="%",
            bg=ARKA_PLAN_RENGI,
            fg=YAZI_BEYAZ,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left", padx=(0, 2))

        yuzde_girdi = tk.Entry(
            satir,
            bg=GIRDI_ARKA_PLAN,
            fg=YAZI_BEYAZ,
            insertbackground=YAZI_BEYAZ,
            relief="flat",
            font=("Segoe UI", 10),
            justify="center",
            width=5,
        )
        yuzde_girdi.pack(side="left", ipady=4, padx=(0, 5))
        if varsayilan_yuzde:
            yuzde_girdi.insert(0, str(varsayilan_yuzde))

        menu = tk.Menu(
            pencere,
            tearoff=0,
            bg=GIRDI_ARKA_PLAN,
            fg=YAZI_BEYAZ,
            activebackground="#555555",
            activeforeground=YAZI_BEYAZ,
            font=("Segoe UI", 9, "bold"),
        )
        menu.add_command(label="Standart (TL)", command=lambda: mod_sec(MOD_STANDART))
        menu.add_command(label="Dolar çevirici", command=lambda: mod_sec(MOD_DOLAR))
        menu.add_command(label="Altın çevirici", command=lambda: mod_sec(MOD_ALTIN))
        menu.add_command(label="Bir hedef için birikim hesabı", command=lambda: mod_sec(MOD_HEDEF))

        uc_nokta_btn = tk.Button(
            satir,
            text="⋮",
            bg=GIRDI_ARKA_PLAN,
            fg=YAZI_BEYAZ,
            activebackground="#505050",
            activeforeground=YAZI_BEYAZ,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
            width=3,
            pady=2,
        )
        uc_nokta_btn.pack(side="left", padx=(2, 4))
        uc_nokta_btn.bind("<Button-1>", lambda e, m=menu: m.tk_popup(e.x_root, e.y_root))

        def satiri_sil():
            if len(kalem_satirlari) > 1:
                satir_kapsayici.destroy()
                kalem_satirlari.remove((satir_kapsayici, ad_girdi, yuzde_girdi, durum, hedef_entry))

        sil_btn = tk.Button(
            satir,
            text="X",
            command=satiri_sil,
            bg=GIRDI_ARKA_PLAN,
            fg=UYARI_RENGI,
            activebackground="#505050",
            activeforeground=UYARI_RENGI,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
            width=2,
            pady=2,
        )
        sil_btn.pack(side="right")

        kalem_satirlari.append((satir_kapsayici, ad_girdi, yuzde_girdi, durum, hedef_entry))

    kalem_satiri_ekle()
    kalem_satiri_ekle()

    tk.Button(
        form_alani,
        text="+ Kalem Ekle",
        command=lambda: kalem_satiri_ekle(),
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        activebackground="#505050",
        activeforeground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 9, "bold"),
        cursor="hand2",
        pady=4,
    ).pack(anchor="w", padx=20, pady=(6, 8))

    mesaj_etiketi = tk.Label(
        icerik_cercevesi,
        text="",
        bg=ARKA_PLAN_RENGI,
        fg=UYARI_RENGI,
        font=("Segoe UI", 9, "bold"),
        wraplength=320,
        justify="center",
    )
    mesaj_etiketi.pack(pady=(5, 4))

    def kaydet_aksiyonu():
        isim = isim_girdi.get().strip()
        soyisim = soyisim_girdi.get().strip()
        sifre = sifre_girdi.get().strip()

        if not isim or not soyisim:
            mesaj_etiketi.config(fg=UYARI_RENGI, text="Lütfen isim ve soyisim girin.")
            return
        if not (len(sifre) == 4 and sifre.isdigit()):
            mesaj_etiketi.config(fg=UYARI_RENGI, text="Şifre tam 4 haneli rakam olmalıdır.")
            return

        kalemler = []
        toplam_yuzde = 0.0

        for _, ad_girdi, yuzde_girdi, durum, hedef_entry in kalem_satirlari:
            kalem_adi = ad_girdi.get().strip()
            yuzde_metni = yuzde_girdi.get().strip().replace(",", ".")

            if not kalem_adi and not yuzde_metni:
                continue
            if not kalem_adi:
                mesaj_etiketi.config(fg=UYARI_RENGI, text="Yüzde girdiğin kalemin adını da yazmalısın.")
                return
            if kalem_adi == BOS_BAKIYE_ADI:
                mesaj_etiketi.config(fg=UYARI_RENGI, text=f"'{BOS_BAKIYE_ADI}' ismi sistem tarafından ayrılmıştır.")
                return
            if not yuzde_metni:
                mesaj_etiketi.config(fg=UYARI_RENGI, text=f"'{kalem_adi}' için yüzde değeri girin.")
                return

            try:
                oran = round(float(yuzde_metni), 2)
            except ValueError:
                mesaj_etiketi.config(fg=UYARI_RENGI, text=f"'{kalem_adi}' için geçerli bir sayı girin.")
                return

            if oran <= 0 or oran > 100:
                mesaj_etiketi.config(fg=UYARI_RENGI, text="Her kalemin yüzdesi 0 ile 100 arasında olmalıdır.")
                return

            hedef_tutar = None
            if durum["mod"] == MOD_HEDEF:
                try:
                    hedef_tutar = tutar_ayristir(hedef_entry.get())
                except ValueError:
                    mesaj_etiketi.config(fg=UYARI_RENGI, text=f"'{kalem_adi}' için hedef tutar girin.")
                    return
                if hedef_tutar <= 0:
                    mesaj_etiketi.config(fg=UYARI_RENGI, text=f"'{kalem_adi}' için hedef tutar 0'dan büyük olmalı.")
                    return

            toplam_yuzde = round(toplam_yuzde + oran, 2)
            kalemler.append({
                "ad": kalem_adi,
                "yuzde": oran,
                "mod": durum["mod"],
                "hedef": hedef_tutar,
            })

        if not kalemler:
            mesaj_etiketi.config(fg=UYARI_RENGI, text="En az bir bütçe kalemi ve yüzde girmelisin.")
            return

        if toplam_yuzde > 100.0 + 1e-6:
            mesaj_etiketi.config(
                fg=UYARI_RENGI,
                text=f"Kalem yüzdelerinin toplamı %100'ü aşamaz. (Şu an: %{toplam_yuzde:g})",
            )
            return

        bos_bakiye_senkronize_et(kalemler, genel_bakiye=0.0)
        olusturulan = yeni_hesap_ekle(isim, soyisim, sifre, kalemler)
        mesaj_etiketi.config(fg=BASARI_RENGI, text="Hesap ve kalemler kaydedildi! Girişe geçiliyor...")
        pencere.after(900, lambda: giris_ekrani_goster(olusturulan))

    yuvarlak_buton_olustur(
        icerik_cercevesi,
        "Hesabı Oluştur",
        kaydet_aksiyonu,
        genislik=210,
        yukseklik=42,
        yaricap=20,
        font_boyutu=11,
    ).pack(pady=(2, 0))


def giris_ekrani_goster(hesap):
    """Kayıtlı kullanıcı için 4 haneli şifre giriş ekranını gösterir."""
    icerik_temizle()
    sol_ust_geri_butonu_ekle(icerik_cercevesi, hesap_secim_ekrani_goster)

    tk.Label(
        icerik_cercevesi,
        text=f"{hesap['isim']} {hesap['soyisim']}",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_BEYAZ,
        font=("Segoe UI", 20, "bold"),
    ).pack(pady=(38, 8))

    tk.Label(
        icerik_cercevesi,
        text="4 Haneli Şifrenizi Girin",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 11),
    ).pack(pady=(0, 24))

    sifre_girdi = tk.Entry(
        icerik_cercevesi,
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        insertbackground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 16, "bold"),
        justify="center",
        show="*",
        width=10,
    )
    sifre_girdi.pack(ipady=8)
    sifre_girdi.focus_set()

    def sadece_dort_rakam(event):
        temiz = "".join(ch for ch in sifre_girdi.get() if ch.isdigit())[:4]
        sifre_girdi.delete(0, tk.END)
        sifre_girdi.insert(0, temiz)

    sifre_girdi.bind("<KeyRelease>", sadece_dort_rakam)

    durum_etiketi = tk.Label(
        icerik_cercevesi,
        text="",
        bg=ARKA_PLAN_RENGI,
        fg=UYARI_RENGI,
        font=("Segoe UI", 10, "bold"),
        wraplength=310,
        justify="center",
    )
    durum_etiketi.pack(pady=(16, 12))

    def giris_yap(event=None):
        girilen = sifre_girdi.get().strip()
        if girilen == hesap["sifre"]:
            guncel_h, yatirildi, ulasan = sabit_geliri_kontrol_et_ve_yatir(hesap)
            bildirim = None
            if ulasan:
                bildirim = ("basari", "Bu hesaba koyduğunuz hedefe ulaşıldı.")
            elif yatirildi:
                bildirim = ("basari", f"Sabit gelir ({tutar_formatla(guncel_h['sabit_gelir']['tutar'])} TL) bakiyeye eklendi.")
            muhasebe_ekrani_goster(guncel_h, baslangic_bildirimi=bildirim)
        else:
            durum_etiketi.config(fg=UYARI_RENGI, text="Hatalı şifre! Tekrar deneyin.")
            sifre_girdi.delete(0, tk.END)

    sifre_girdi.bind("<Return>", giris_yap)

    yuvarlak_buton_olustur(
        icerik_cercevesi,
        "Giriş Yap",
        giris_yap,
        genislik=220,
        yukseklik=50,
        yaricap=24,
    ).pack(pady=(0, 10))


def son_islemler_ekrani_goster(hesap):
    """Ayrı sayfada hesabın son işlemlerini gösterir."""
    icerik_temizle()
    aktif_hesap = hesabi_normalize_et(hesap)
    sol_ust_geri_butonu_ekle(icerik_cercevesi, lambda: muhasebe_ekrani_goster(aktif_hesap))

    tk.Label(
        icerik_cercevesi,
        text="Son İşlemler",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_BEYAZ,
        font=("Segoe UI", 21, "bold"),
    ).pack(pady=(14, 4))

    tk.Label(
        icerik_cercevesi,
        text=f"{aktif_hesap['isim']} {aktif_hesap['soyisim']}",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 10, "bold"),
    ).pack(pady=(0, 14))

    liste_tuval = tk.Canvas(
        icerik_cercevesi,
        bg=ARKA_PLAN_RENGI,
        highlightthickness=0,
        width=336,
        height=390,
    )
    liste_tuval.pack()

    liste_icerik = tk.Frame(liste_tuval, bg=ARKA_PLAN_RENGI)
    liste_tuval.create_window((0, 0), window=liste_icerik, anchor="nw", width=336)

    def boyut_guncelle(event):
        liste_tuval.configure(scrollregion=liste_tuval.bbox("all"))

    liste_icerik.bind("<Configure>", boyut_guncelle)

    def tekerlek_kaydir(event):
        liste_tuval.yview_scroll(int(-1 * (event.delta / 120)), "units")

    pencere.bind_all("<MouseWheel>", tekerlek_kaydir)

    if aktif_hesap["son_islemler"]:
        for kayit in aktif_hesap["son_islemler"]:
            kart = tk.Frame(liste_icerik, bg=GIRDI_ARKA_PLAN)
            kart.pack(fill="x", pady=4, padx=4)

            renk = UYARI_RENGI if kayit.get("yon") == "dusum" else BASARI_RENGI
            tk.Label(
                kart,
                text=kayit.get("ozet", ""),
                bg=GIRDI_ARKA_PLAN,
                fg=renk,
                font=("Segoe UI", 10, "bold"),
                anchor="w",
            ).pack(fill="x", padx=10, pady=(6, 1))

            tk.Label(
                kart,
                text=kayit.get("zaman", ""),
                bg=GIRDI_ARKA_PLAN,
                fg=YAZI_SOLUK,
                font=("Segoe UI", 8),
                anchor="w",
            ).pack(fill="x", padx=10, pady=(0, 6))
    else:
        tk.Label(
            liste_icerik,
            text="Henüz işlem kaydı bulunmuyor.",
            bg=ARKA_PLAN_RENGI,
            fg=YAZI_SOLUK,
            font=("Segoe UI", 10, "bold"),
        ).pack(pady=40)


def kaleme_aktar_ekrani_goster(hesap, kaynak_idx):
    """Kullanıcının seçtiği hedef kaleme ve tutara göre manuel bakiye aktarımı yapar."""
    icerik_temizle()
    aktif_hesap = hesabi_normalize_et(hesap)
    kaynak_kalem = aktif_hesap["kalemler"][kaynak_idx]
    sol_ust_geri_butonu_ekle(icerik_cercevesi, lambda: muhasebe_ekrani_goster(aktif_hesap))

    tk.Label(
        icerik_cercevesi,
        text="Şu Kaleme Aktar",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_BEYAZ,
        font=("Segoe UI", 20, "bold"),
    ).pack(pady=(14, 4))

    tk.Label(
        icerik_cercevesi,
        text=f"Kaynak: {kaynak_kalem['ad']} ({tutar_formatla(kaynak_kalem['bakiye'])} TL)",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 9, "bold"),
    ).pack(pady=(0, 16))

    hedef_adaylari = [
        (i, k) for i, k in enumerate(aktif_hesap["kalemler"])
        if i != kaynak_idx
    ]

    if not hedef_adaylari:
        tk.Label(
            icerik_cercevesi,
            text="Aktarım yapılabilecek başka bir kalem bulunmuyor.",
            bg=ARKA_PLAN_RENGI,
            fg=UYARI_RENGI,
            font=("Segoe UI", 10, "bold"),
            wraplength=300,
            justify="center",
        ).pack(pady=24)
        return

    form = tk.Frame(icerik_cercevesi, bg=ARKA_PLAN_RENGI)
    form.pack(padx=34, fill="x")

    tk.Label(
        form,
        text="Hedef Kalem Seçin",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 9, "bold"),
        anchor="w",
    ).pack(fill="x", pady=(2, 3))

    secenek_haritasi = {
        f"{k['ad']} ({tutar_formatla(k['bakiye'])} TL)": i
        for i, k in hedef_adaylari
    }
    secenek_listesi = list(secenek_haritasi.keys())
    secili_hedef_var = tk.StringVar(value=secenek_listesi[0])

    hedef_secici = tk.OptionMenu(form, secili_hedef_var, *secenek_listesi)
    hedef_secici.config(
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        activebackground="#505050",
        activeforeground=YAZI_BEYAZ,
        highlightthickness=0,
        relief="flat",
        font=("Segoe UI", 9, "bold"),
    )
    hedef_secici["menu"].config(
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        font=("Segoe UI", 9, "bold"),
    )
    hedef_secici.pack(fill="x", ipady=3)

    tk.Label(
        form,
        text="Aktarılacak Tutar (TL)",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 9, "bold"),
        anchor="w",
    ).pack(fill="x", pady=(14, 3))

    miktar_entry = tk.Entry(
        form,
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        insertbackground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 11, "bold"),
    )
    miktar_entry.pack(fill="x", ipady=6)
    miktar_entry.focus_set()

    hata_lbl = tk.Label(
        icerik_cercevesi,
        text="",
        bg=ARKA_PLAN_RENGI,
        fg=UYARI_RENGI,
        font=("Segoe UI", 9, "bold"),
        wraplength=310,
        justify="center",
    )
    hata_lbl.pack(pady=(14, 10))

    def aktarimi_tamamla(event=None):
        secilen_etiket = secili_hedef_var.get()
        hedef_idx = secenek_haritasi.get(secilen_etiket)
        if hedef_idx is None:
            hata_lbl.config(text="Lütfen bir hedef kalem seçin.")
            return

        try:
            aktarilacak = tutar_ayristir(miktar_entry.get())
        except ValueError:
            hata_lbl.config(text="Geçerli bir tutar girin (ör. 1.000,00).")
            return

        if aktarilacak <= 0:
            hata_lbl.config(text="Aktarılacak tutar 0'dan büyük olmalıdır.")
            return

        kaynak = aktif_hesap["kalemler"][kaynak_idx]
        hedef = aktif_hesap["kalemler"][hedef_idx]

        if aktarilacak > kaynak["bakiye"] + 1e-9:
            hata_lbl.config(
                text=f"'{kaynak['ad']}' kaleminde yeterli bakiye yok ({tutar_formatla(kaynak['bakiye'])} TL)."
            )
            return

        kaynak["bakiye"] = round(max(0.0, kaynak["bakiye"] - aktarilacak), 2)
        hedef["bakiye"] = round(hedef["bakiye"] + aktarilacak, 2)

        if kaynak.get("mod") == MOD_HEDEF and kaynak.get("hedef") is not None:
            if kaynak["bakiye"] < kaynak["hedef"] - 1e-9:
                kaynak["hedef_bildirildi"] = False

        hedefe_ulasti_mi = False
        hedef_tutar = hedef.get("hedef")
        if (
            hedef.get("mod") == MOD_HEDEF
            and isinstance(hedef_tutar, (int, float))
            and hedef_tutar > 0
            and hedef["bakiye"] >= hedef_tutar - 1e-9
            and not hedef.get("hedef_bildirildi", False)
        ):
            hedef["hedef_bildirildi"] = True
            hedefe_ulasti_mi = True

        islem_kaydi_ekle(
            aktif_hesap,
            f"{tutar_formatla(aktarilacak)} TL Aktarım: {kaynak['ad']} → {hedef['ad']}",
            yon="giris",
        )
        guncellenen = hesabi_guncelle(aktif_hesap)

        bildirim_metni = (
            "Bu hesaba koyduğunuz hedefe ulaşıldı."
            if hedefe_ulasti_mi
            else f"{tutar_formatla(aktarilacak)} TL '{hedef['ad']}' kalemine aktarıldı."
        )
        muhasebe_ekrani_goster(guncellenen, baslangic_bildirimi=("basari", bildirim_metni))

    miktar_entry.bind("<Return>", aktarimi_tamamla)

    yuvarlak_buton_olustur(
        icerik_cercevesi,
        "Aktar",
        aktarimi_tamamla,
        genislik=210,
        yukseklik=44,
        yaricap=20,
        font_boyutu=11,
    ).pack(pady=(4, 0))


def sabit_gelir_ekrani_goster(hesap):
    """Ayrı pencere açmadan uygulama içi Sabit Gelir ayar ekranını gösterir."""
    icerik_temizle()
    aktif_hesap = hesabi_normalize_et(hesap)
    sol_ust_geri_butonu_ekle(icerik_cercevesi, lambda: muhasebe_ekrani_goster(aktif_hesap))

    tk.Label(
        icerik_cercevesi,
        text="Sabit Gelir",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_BEYAZ,
        font=("Segoe UI", 21, "bold"),
    ).pack(pady=(18, 6))

    tk.Label(
        icerik_cercevesi,
        text="Aylık tutarı ve ayın kaçıncı gününde yatacağını girin",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 9, "bold"),
        wraplength=310,
        justify="center",
    ).pack(pady=(0, 20))

    form = tk.Frame(icerik_cercevesi, bg=ARKA_PLAN_RENGI)
    form.pack(padx=36, fill="x")

    tk.Label(
        form,
        text="Aylık Tutar (TL)",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 9, "bold"),
        anchor="w",
    ).pack(fill="x", pady=(4, 3))

    tutar_entry = tk.Entry(
        form,
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        insertbackground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 11, "bold"),
    )
    tutar_entry.pack(fill="x", ipady=6)

    tk.Label(
        form,
        text="Ayın Kaçıncı Günü (1 - 31)",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 9, "bold"),
        anchor="w",
    ).pack(fill="x", pady=(14, 3))

    gun_entry = tk.Entry(
        form,
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        insertbackground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 11, "bold"),
    )
    gun_entry.pack(fill="x", ipady=6)

    mevcut_sg = aktif_hesap.get("sabit_gelir")
    if mevcut_sg:
        tutar_entry.insert(0, tutar_formatla(mevcut_sg["tutar"]))
        gun_entry.insert(0, str(mevcut_sg["gun"]))

    durum_lbl = tk.Label(
        icerik_cercevesi,
        text="",
        bg=ARKA_PLAN_RENGI,
        fg=UYARI_RENGI,
        font=("Segoe UI", 9, "bold"),
        wraplength=310,
        justify="center",
    )
    durum_lbl.pack(pady=(16, 10))

    def sabit_gelir_kaydet(event=None):
        try:
            tutar = tutar_ayristir(tutar_entry.get())
        except ValueError:
            durum_lbl.config(fg=UYARI_RENGI, text="Geçerli bir aylık tutar girin (ör. 35.000,00).")
            return

        if tutar <= 0:
            durum_lbl.config(fg=UYARI_RENGI, text="Aylık tutar 0'dan büyük olmalıdır.")
            return

        gun_metni = "".join(ch for ch in gun_entry.get().strip() if ch.isdigit())
        if not gun_metni:
            durum_lbl.config(fg=UYARI_RENGI, text="Ayın gününü 1 ile 31 arasında girin.")
            return

        gun = int(gun_metni)
        if not (1 <= gun <= 31):
            durum_lbl.config(fg=UYARI_RENGI, text="Gün değeri 1 ile 31 arasında olmalıdır.")
            return

        onceki_ay = mevcut_sg.get("son_yatirilan_ay") if isinstance(mevcut_sg, dict) else None
        aktif_hesap["sabit_gelir"] = {
            "tutar": tutar,
            "gun": gun,
            "son_yatirilan_ay": onceki_ay,
        }

        guncellenen, yatirildi, ulasan = sabit_geliri_kontrol_et_ve_yatir(aktif_hesap)
        if not yatirildi:
            guncellenen = hesabi_guncelle(aktif_hesap)

        mesaj = ("basari", "Bu hesaba koyduğunuz hedefe ulaşıldı.") if ulasan else (
            "basari",
            f"Sabit gelir her ayın {gun}. günü için {tutar_formatla(tutar)} TL olarak kaydedildi."
            + (" Bugün yatırma günü olduğu için bakiyeye eklendi!" if yatirildi else ""),
        )
        muhasebe_ekrani_goster(guncellenen, baslangic_bildirimi=mesaj)

    gun_entry.bind("<Return>", sabit_gelir_kaydet)

    yuvarlak_buton_olustur(
        icerik_cercevesi,
        "Kaydet",
        sabit_gelir_kaydet,
        genislik=210,
        yukseklik=44,
        yaricap=20,
        font_boyutu=11,
    ).pack(pady=(4, 8))

    if mevcut_sg:
        def sabit_geliri_kaldir():
            aktif_hesap["sabit_gelir"] = None
            guncellenen = hesabi_guncelle(aktif_hesap)
            muhasebe_ekrani_goster(guncellenen, baslangic_bildirimi=("uyari", "Sabit gelir kaldırıldı."))

        tk.Button(
            icerik_cercevesi,
            text="Sabit Geliri Kaldır",
            command=sabit_geliri_kaldir,
            bg=GIRDI_ARKA_PLAN,
            fg=UYARI_RENGI,
            activebackground="#505050",
            activeforeground=UYARI_RENGI,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
            padx=12,
            pady=5,
        ).pack()


def hesap_bilgilerini_duzenle_ekrani(hesap):
    """Ayrı pencere açmadan isim, soyisim ve 4 haneli şifre düzenleme ekranını gösterir."""
    icerik_temizle()
    aktif_hesap = hesabi_normalize_et(hesap)
    sol_ust_geri_butonu_ekle(icerik_cercevesi, lambda: muhasebe_ekrani_goster(aktif_hesap))

    tk.Label(
        icerik_cercevesi,
        text="Hesap Bilgileri",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_BEYAZ,
        font=("Segoe UI", 21, "bold"),
    ).pack(pady=(18, 18))

    form = tk.Frame(icerik_cercevesi, bg=ARKA_PLAN_RENGI)
    form.pack(padx=36, fill="x")

    tk.Label(
        form,
        text="İsim",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 9, "bold"),
        anchor="w",
    ).pack(fill="x", pady=(4, 2))

    isim_entry = tk.Entry(
        form,
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        insertbackground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 11, "bold"),
    )
    isim_entry.pack(fill="x", ipady=5)
    isim_entry.insert(0, aktif_hesap["isim"])

    tk.Label(
        form,
        text="Soyisim",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 9, "bold"),
        anchor="w",
    ).pack(fill="x", pady=(10, 2))

    soyisim_entry = tk.Entry(
        form,
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        insertbackground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 11, "bold"),
    )
    soyisim_entry.pack(fill="x", ipady=5)
    soyisim_entry.insert(0, aktif_hesap["soyisim"])

    tk.Label(
        form,
        text="Yeni 4 Haneli Şifre",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 9, "bold"),
        anchor="w",
    ).pack(fill="x", pady=(10, 2))

    sifre_entry = tk.Entry(
        form,
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        insertbackground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 11, "bold"),
        show="*",
    )
    sifre_entry.pack(fill="x", ipady=5)
    sifre_entry.insert(0, aktif_hesap["sifre"])

    def dort_rakam_sinirla(event):
        temiz = "".join(ch for ch in sifre_entry.get() if ch.isdigit())[:4]
        sifre_entry.delete(0, tk.END)
        sifre_entry.insert(0, temiz)

    sifre_entry.bind("<KeyRelease>", dort_rakam_sinirla)

    hata_lbl = tk.Label(
        icerik_cercevesi,
        text="",
        bg=ARKA_PLAN_RENGI,
        fg=UYARI_RENGI,
        font=("Segoe UI", 9, "bold"),
        wraplength=310,
        justify="center",
    )
    hata_lbl.pack(pady=(14, 10))

    def bilgileri_kaydet(event=None):
        yeni_isim = isim_entry.get().strip()
        yeni_soyisim = soyisim_entry.get().strip()
        yeni_sifre = sifre_entry.get().strip()

        if not yeni_isim or not yeni_soyisim:
            hata_lbl.config(fg=UYARI_RENGI, text="İsim ve soyisim boş bırakılamaz.")
            return
        if not (len(yeni_sifre) == 4 and yeni_sifre.isdigit()):
            hata_lbl.config(fg=UYARI_RENGI, text="Şifre tam 4 haneli rakam olmalıdır.")
            return

        onceki_kimlik = {
            "isim": aktif_hesap["isim"],
            "soyisim": aktif_hesap["soyisim"],
            "sifre": aktif_hesap["sifre"],
        }
        aktif_hesap["isim"] = yeni_isim
        aktif_hesap["soyisim"] = yeni_soyisim
        aktif_hesap["sifre"] = yeni_sifre

        guncellenen = hesabi_guncelle(aktif_hesap, onceki_kimlik=onceki_kimlik)
        muhasebe_ekrani_goster(guncellenen, baslangic_bildirimi=("basari", "Hesap bilgileri güncellendi."))

    sifre_entry.bind("<Return>", bilgileri_kaydet)

    yuvarlak_buton_olustur(
        icerik_cercevesi,
        "Kaydet",
        bilgileri_kaydet,
        genislik=210,
        yukseklik=44,
        yaricap=20,
        font_boyutu=11,
    ).pack(pady=(4, 0))


def kalem_duzenle_ekrani_goster(hesap, kalem_idx):
    """Ayrı pencere açmadan kalemi yeniden adlandırma ve yüzdesini/türünü değiştirme ekranı."""
    icerik_temizle()
    aktif_hesap = hesabi_normalize_et(hesap)
    hedef = aktif_hesap["kalemler"][kalem_idx]
    sol_ust_geri_butonu_ekle(icerik_cercevesi, lambda: muhasebe_ekrani_goster(aktif_hesap))

    if bos_bakiye_kalemi_mi(hedef):
        tk.Label(
            icerik_cercevesi,
            text=BOS_BAKIYE_ADI,
            bg=ARKA_PLAN_RENGI,
            fg=YAZI_BEYAZ,
            font=("Segoe UI", 20, "bold"),
        ).pack(pady=(36, 12))

        tk.Label(
            icerik_cercevesi,
            text="Bu kalem yalnızca sistem tarafından yönetilir; düzenlenemez ve silinemez. Yüzdelik %100 dolduğunda otomatik silinir.",
            bg=ARKA_PLAN_RENGI,
            fg=YAZI_SOLUK,
            font=("Segoe UI", 10, "bold"),
            wraplength=300,
            justify="center",
        ).pack(padx=24)
        return

    tk.Label(
        icerik_cercevesi,
        text="Kalemi Düzenle",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_BEYAZ,
        font=("Segoe UI", 20, "bold"),
    ).pack(pady=(12, 14))

    form = tk.Frame(icerik_cercevesi, bg=ARKA_PLAN_RENGI)
    form.pack(padx=34, fill="x")

    tk.Label(
        form,
        text="Kalem Adı",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 9, "bold"),
        anchor="w",
    ).pack(fill="x", pady=(2, 2))

    ad_entry = tk.Entry(
        form,
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        insertbackground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 10, "bold"),
    )
    ad_entry.pack(fill="x", ipady=5)
    ad_entry.insert(0, hedef["ad"])

    tk.Label(
        form,
        text="Yüzde Payı (%)",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 9, "bold"),
        anchor="w",
    ).pack(fill="x", pady=(10, 2))

    yuzde_entry = tk.Entry(
        form,
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        insertbackground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 10, "bold"),
    )
    yuzde_entry.pack(fill="x", ipady=5)
    yuzde_entry.insert(0, f"{hedef['yuzde']:g}")

    mod_var = tk.StringVar(value=hedef.get("mod", MOD_STANDART))
    tk.Label(
        form,
        text="Kalem Türü",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 9, "bold"),
        anchor="w",
    ).pack(fill="x", pady=(10, 2))

    mod_secici = tk.OptionMenu(form, mod_var, MOD_STANDART, MOD_DOLAR, MOD_ALTIN, MOD_HEDEF)
    mod_secici.config(
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        activebackground="#505050",
        activeforeground=YAZI_BEYAZ,
        highlightthickness=0,
        relief="flat",
        font=("Segoe UI", 9, "bold"),
    )
    mod_secici["menu"].config(
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        font=("Segoe UI", 9, "bold"),
    )
    mod_secici.pack(fill="x")

    hedef_kutusu = tk.Frame(form, bg=ARKA_PLAN_RENGI)
    tk.Label(
        hedef_kutusu,
        text="Birikim Hedefi (TL)",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 9, "bold"),
        anchor="w",
    ).pack(fill="x", pady=(10, 2))

    hedef_entry = tk.Entry(
        hedef_kutusu,
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        insertbackground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 10, "bold"),
    )
    hedef_entry.pack(fill="x", ipady=5)
    if hedef.get("hedef"):
        hedef_entry.insert(0, tutar_formatla(hedef["hedef"]))

    def mod_degistiginde(*args):
        if mod_var.get() == MOD_HEDEF:
            hedef_kutusu.pack(fill="x")
        else:
            hedef_kutusu.pack_forget()

    mod_var.trace_add("write", mod_degistiginde)
    mod_degistiginde()

    hata_lbl = tk.Label(
        icerik_cercevesi,
        text="",
        bg=ARKA_PLAN_RENGI,
        fg=UYARI_RENGI,
        font=("Segoe UI", 9, "bold"),
        wraplength=310,
        justify="center",
    )
    hata_lbl.pack(pady=(12, 8))

    def kaydet_duzenleme(event=None):
        yeni_ad = ad_entry.get().strip()
        yeni_yuzde_str = yuzde_entry.get().strip().replace(",", ".")
        secilen_mod = mod_var.get()

        if not yeni_ad:
            hata_lbl.config(text="Kalem adı boş olamaz.")
            return
        if yeni_ad == BOS_BAKIYE_ADI:
            hata_lbl.config(text=f"'{BOS_BAKIYE_ADI}' ismi sistem tarafından ayrılmıştır.")
            return
        try:
            yeni_yuzde = round(float(yeni_yuzde_str), 2)
        except ValueError:
            hata_lbl.config(text="Geçerli bir yüzde girin.")
            return

        if yeni_yuzde <= 0 or yeni_yuzde > 100:
            hata_lbl.config(text="Yüzde 0 ile 100 arasında olmalıdır.")
            return

        yeni_hedef = None
        if secilen_mod == MOD_HEDEF:
            try:
                yeni_hedef = tutar_ayristir(hedef_entry.get())
            except ValueError:
                hata_lbl.config(text="Geçerli bir hedef tutar girin.")
                return
            if yeni_hedef <= 0:
                hata_lbl.config(text="Hedef tutar 0'dan büyük olmalıdır.")
                return

        diger_kalemler = [
            k for i, k in enumerate(aktif_hesap["kalemler"])
            if i != kalem_idx and not bos_bakiye_kalemi_mi(k)
        ]
        diger_toplam = round(sum(k["yuzde"] for k in diger_kalemler), 2)
        yeni_toplam = round(diger_toplam + yeni_yuzde, 2)

        if yeni_toplam > 100.0 + 1e-6:
            hata_lbl.config(
                text=f"Kalem yüzdelerinin toplamı %100'ü aşıyor (Şu an: %{yeni_toplam:g}). Önce diğer kalemlerin yüzdesini düşürün."
            )
            return

        hedef["ad"] = yeni_ad
        hedef["yuzde"] = yeni_yuzde
        hedef["mod"] = secilen_mod
        hedef["hedef"] = yeni_hedef
        if yeni_hedef is not None and hedef["bakiye"] >= yeni_hedef - 1e-9:
            hedef["hedef_bildirildi"] = True
        else:
            hedef["hedef_bildirildi"] = False

        aktif_hesap["bos_kalem_silindi"] = False
        bos_bakiye_senkronize_et(aktif_hesap["kalemler"], genel_bakiye=aktif_hesap["bakiye"])
        guncellenen = hesabi_guncelle(aktif_hesap)
        muhasebe_ekrani_goster(guncellenen, baslangic_bildirimi=("basari", f"'{yeni_ad}' kalemi güncellendi."))

    yuzde_entry.bind("<Return>", kaydet_duzenleme)

    yuvarlak_buton_olustur(
        icerik_cercevesi,
        "Kaydet",
        kaydet_duzenleme,
        genislik=210,
        yukseklik=44,
        yaricap=20,
        font_boyutu=11,
    ).pack(pady=(4, 0))


def muhasebe_ekrani_goster(hesap, baslangic_bildirimi=None):
    """Şifre doğrulandıktan sonra açılan muhasebe panelini gösterir."""
    icerik_temizle()
    aktif_hesap = hesabi_normalize_et(hesap)
    if not aktif_hesap.get("bos_kalem_silindi", False):
        bos_bakiye_senkronize_et(aktif_hesap["kalemler"], genel_bakiye=aktif_hesap["bakiye"])

    # Üst Bar: Sağ Üstte Üç Nokta (⋮) Menüsü
    ust_bar = tk.Frame(icerik_cercevesi, bg=ARKA_PLAN_RENGI)
    ust_bar.pack(fill="x", padx=18, pady=(6, 0))

    sag_ust_menu = tk.Menu(
        pencere,
        tearoff=0,
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        activebackground="#555555",
        activeforeground=YAZI_BEYAZ,
        font=("Segoe UI", 9, "bold"),
    )
    sag_ust_menu.add_command(
        label="Son İşlemler",
        command=lambda: son_islemler_ekrani_goster(aktif_hesap),
    )
    sag_ust_menu.add_command(
        label="İsim, Soyisim ve Şifre Değiştir",
        command=lambda: hesap_bilgilerini_duzenle_ekrani(aktif_hesap),
    )

    sag_ust_btn = tk.Button(
        ust_bar,
        text="⋮",
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        activebackground="#505050",
        activeforeground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 11, "bold"),
        cursor="hand2",
        padx=7,
        pady=1,
    )
    sag_ust_btn.pack(side="right")
    sag_ust_btn.bind("<Button-1>", lambda e: sag_ust_menu.tk_popup(e.x_root, e.y_root))

    # Kullanıcı ve Türk Basamak Formatında Mevcut Bakiye Göstergesi
    tk.Label(
        icerik_cercevesi,
        text=f"{aktif_hesap['isim']} {aktif_hesap['soyisim']}",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 10, "bold"),
    ).pack(pady=(0, 1))

    tk.Label(
        icerik_cercevesi,
        text="Mevcut Bakiye",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_BEYAZ,
        font=("Segoe UI", 11, "bold"),
    ).pack()

    tk.Label(
        icerik_cercevesi,
        text=f"{tutar_formatla(aktif_hesap['bakiye'])} TL",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_BEYAZ,
        font=("Segoe UI", 21, "bold"),
    ).pack(pady=(0, 2))

    mesaj_etiketi = tk.Label(
        icerik_cercevesi,
        text="",
        bg=ARKA_PLAN_RENGI,
        fg=UYARI_RENGI,
        font=("Segoe UI", 8, "bold"),
        wraplength=325,
        justify="center",
    )

    if baslangic_bildirimi:
        tur, metin = baslangic_bildirimi
        mesaj_etiketi.config(fg=BASARI_RENGI if tur == "basari" else UYARI_RENGI, text=metin)

    # Açılır Yeni Para Girişi Alanı
    giris_form_cercevesi = tk.Frame(icerik_cercevesi, bg=ARKA_PLAN_RENGI)

    para_girdi = tk.Entry(
        giris_form_cercevesi,
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        insertbackground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 11, "bold"),
        justify="center",
        width=14,
    )
    para_girdi.pack(side="left", ipady=4, padx=(0, 8))

    def para_ekle_aksiyonu(event=None):
        try:
            miktar = tutar_ayristir(para_girdi.get())
        except ValueError:
            mesaj_etiketi.config(fg=UYARI_RENGI, text="Geçerli bir tutar girin (ör. 10.000,50).")
            return

        if miktar <= 0:
            mesaj_etiketi.config(fg=UYARI_RENGI, text="Eklenecek tutar 0'dan büyük olmalıdır.")
            return

        if not aktif_hesap["kalemler"]:
            aktif_hesap["bakiye"] = round(aktif_hesap["bakiye"] + miktar, 2)
            islem_kaydi_ekle(aktif_hesap, f"+{tutar_formatla(miktar)} TL Genel Bakiye", yon="giris")
            guncellenen = hesabi_guncelle(aktif_hesap)
            muhasebe_ekrani_goster(guncellenen, baslangic_bildirimi=("basari", "Tutar genel bakiyeye eklendi."))
            return

        hedefe_ulasan_kalemler = tutari_kalemlere_dagit(aktif_hesap, miktar)
        islem_kaydi_ekle(aktif_hesap, f"+{tutar_formatla(miktar)} TL Para Girişi", yon="giris")
        guncellenen = hesabi_guncelle(aktif_hesap)

        if hedefe_ulasan_kalemler:
            muhasebe_ekrani_goster(
                guncellenen,
                baslangic_bildirimi=("basari", "Bu hesaba koyduğunuz hedefe ulaşıldı."),
            )
        else:
            muhasebe_ekrani_goster(guncellenen)

    para_girdi.bind("<Return>", para_ekle_aksiyonu)

    tk.Button(
        giris_form_cercevesi,
        text="Ekle",
        command=para_ekle_aksiyonu,
        bg=BUTON_RENGI,
        fg=YAZI_SIYAH,
        activebackground=BUTON_HOVER_RENGI,
        activeforeground=YAZI_SIYAH,
        relief="flat",
        font=("Segoe UI", 10, "bold"),
        cursor="hand2",
        padx=12,
        pady=4,
    ).pack(side="left")

    def yeni_para_formunu_ac_kapat():
        if giris_form_cercevesi.winfo_ismapped():
            giris_form_cercevesi.pack_forget()
        else:
            giris_form_cercevesi.pack(pady=(3, 2))
            para_girdi.delete(0, tk.END)
            para_girdi.focus_set()

    # İkiye Bölünmüş Buton Satırı: Sol = Yeni Para Girişi, Sağ = Sabit Gelir
    iki_buton_cercevesi = tk.Frame(icerik_cercevesi, bg=ARKA_PLAN_RENGI)
    iki_buton_cercevesi.pack(pady=(2, 2))

    yuvarlak_buton_olustur(
        iki_buton_cercevesi,
        "Yeni Para\nGirişi",
        yeni_para_formunu_ac_kapat,
        genislik=150,
        yukseklik=42,
        yaricap=20,
        font_boyutu=10,
    ).pack(side="left", padx=(0, 8))

    yuvarlak_buton_olustur(
        iki_buton_cercevesi,
        "Sabit\nGelir",
        lambda: sabit_gelir_ekrani_goster(aktif_hesap),
        genislik=150,
        yukseklik=42,
        yaricap=20,
        font_boyutu=10,
    ).pack(side="left")

    mesaj_etiketi.pack(pady=(1, 1))

    # Hesap İçinden Yeni Kalem Ekleme Formu (Açılır)
    yk_durum = {"mod": MOD_STANDART, "hedef": None}
    yeni_kalem_kapsayici = tk.Frame(icerik_cercevesi, bg=ARKA_PLAN_RENGI)

    kalan_yuzde_ipucu = tk.Label(
        yeni_kalem_kapsayici,
        text="",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 8, "bold"),
        anchor="w",
    )
    kalan_yuzde_ipucu.pack(fill="x", padx=2, pady=(0, 2))

    yeni_kalem_formu = tk.Frame(yeni_kalem_kapsayici, bg=GIRDI_ARKA_PLAN)
    yeni_kalem_formu.pack(fill="x")

    yk_mod_lbl = tk.Label(
        yeni_kalem_kapsayici,
        text="",
        bg=ARKA_PLAN_RENGI,
        fg=BASARI_RENGI,
        font=("Segoe UI", 8, "bold"),
        anchor="w",
    )

    yk_hedef_satiri = tk.Frame(yeni_kalem_kapsayici, bg=GIRDI_ARKA_PLAN)
    tk.Label(
        yk_hedef_satiri,
        text="Hedef (TL):",
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 8, "bold"),
    ).pack(side="left", padx=(6, 4), pady=3)
    yk_hedef_entry = tk.Entry(
        yk_hedef_satiri,
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_BEYAZ,
        insertbackground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 9, "bold"),
        width=12,
    )
    yk_hedef_entry.pack(side="left", ipady=2, pady=3)

    def yk_mod_sec(yeni_mod):
        yk_durum["mod"] = yeni_mod
        if yeni_mod == MOD_HEDEF:
            yk_mod_lbl.config(fg=BASARI_RENGI, text="Mod: Bir hedef için birikim hesabı")
            yk_mod_lbl.pack(fill="x", padx=4, pady=(2, 0))
            yk_hedef_satiri.pack(fill="x", pady=(2, 2))
            yk_hedef_entry.focus_set()
        else:
            yk_durum["hedef"] = None
            yk_hedef_satiri.pack_forget()
            if yeni_mod == MOD_DOLAR:
                yk_mod_lbl.config(fg=YAZI_SOLUK, text="Mod: Dolar Çevirici ($)")
                yk_mod_lbl.pack(fill="x", padx=4, pady=(2, 0))
            elif yeni_mod == MOD_ALTIN:
                yk_mod_lbl.config(fg=YAZI_SOLUK, text="Mod: Altın Çevirici (gr Altın)")
                yk_mod_lbl.pack(fill="x", padx=4, pady=(2, 0))
            else:
                yk_mod_lbl.pack_forget()

    tk.Label(
        yeni_kalem_formu,
        text="Ad:",
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        font=("Segoe UI", 8, "bold"),
    ).pack(side="left", padx=(6, 2), pady=5)

    yk_ad = tk.Entry(
        yeni_kalem_formu,
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_BEYAZ,
        insertbackground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 9),
        width=10,
    )
    yk_ad.pack(side="left", ipady=2, padx=(0, 4), pady=5)

    tk.Label(
        yeni_kalem_formu,
        text="%:",
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        font=("Segoe UI", 8, "bold"),
    ).pack(side="left", padx=(0, 2), pady=5)

    yk_yuzde = tk.Entry(
        yeni_kalem_formu,
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_BEYAZ,
        insertbackground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 9),
        justify="center",
        width=4,
    )
    yk_yuzde.pack(side="left", ipady=2, padx=(0, 4), pady=5)

    yk_menu = tk.Menu(
        pencere,
        tearoff=0,
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        activebackground="#555555",
        activeforeground=YAZI_BEYAZ,
        font=("Segoe UI", 9, "bold"),
    )
    yk_menu.add_command(label="Standart (TL)", command=lambda: yk_mod_sec(MOD_STANDART))
    yk_menu.add_command(label="Dolar çevirici", command=lambda: yk_mod_sec(MOD_DOLAR))
    yk_menu.add_command(label="Altın çevirici", command=lambda: yk_mod_sec(MOD_ALTIN))
    yk_menu.add_command(label="Bir hedef için birikim hesabı", command=lambda: yk_mod_sec(MOD_HEDEF))

    yk_uc_nokta = tk.Button(
        yeni_kalem_formu,
        text="⋮",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_BEYAZ,
        activebackground="#505050",
        activeforeground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 9, "bold"),
        cursor="hand2",
        width=3,
        pady=2,
    )
    yk_uc_nokta.pack(side="left", expand=True, padx=4, pady=5)
    yk_uc_nokta.bind("<Button-1>", lambda e, m=yk_menu: m.tk_popup(e.x_root, e.y_root))

    def yeni_kalemi_kaydet(event=None):
        ad = yk_ad.get().strip()
        yuzde_metni = yk_yuzde.get().strip().replace(",", ".")
        if not ad:
            mesaj_etiketi.config(fg=UYARI_RENGI, text="Yeni kalem için bir ad yazmalısın.")
            return
        if ad == BOS_BAKIYE_ADI:
            mesaj_etiketi.config(fg=UYARI_RENGI, text=f"'{BOS_BAKIYE_ADI}' ismi sistem tarafından ayrılmıştır.")
            return
        try:
            yeni_oran = round(float(yuzde_metni), 2)
        except ValueError:
            mesaj_etiketi.config(fg=UYARI_RENGI, text="Geçerli bir yüzde değeri girin.")
            return

        if yeni_oran <= 0 or yeni_oran > 100:
            mesaj_etiketi.config(fg=UYARI_RENGI, text="Yeni kalem yüzdesi 0 ile 100 arasında olmalıdır.")
            return

        if yk_durum["mod"] == MOD_HEDEF:
            try:
                hedef_tutar = tutar_ayristir(yk_hedef_entry.get())
            except ValueError:
                mesaj_etiketi.config(fg=UYARI_RENGI, text="Birikim hedefi için geçerli bir tutar girin.")
                return
            if hedef_tutar <= 0:
                mesaj_etiketi.config(fg=UYARI_RENGI, text="Birikim hedefi 0'dan büyük olmalıdır.")
                return
            yk_durum["hedef"] = hedef_tutar

        kalemler = aktif_hesap["kalemler"]
        diger_kalemler = [k for k in kalemler if not bos_bakiye_kalemi_mi(k)]
        diger_toplam = round(sum(k["yuzde"] for k in diger_kalemler), 2)
        yeni_toplam = round(diger_toplam + yeni_oran, 2)

        if yeni_toplam > 100.0 + 1e-6:
            mesaj_etiketi.config(
                fg=UYARI_RENGI,
                text=f"Kalemler %100'ü aşıyor (Mevcut: %{diger_toplam:g} + Yeni: %{yeni_oran:g} = %{yeni_toplam:g}). Önce kalem yüzdelerini düzenleyin.",
            )
            return

        eklenen_kalem = {
            "ad": ad,
            "yuzde": yeni_oran,
            "bakiye": 0.0,
            "mod": yk_durum["mod"],
            "hedef": yk_durum["hedef"],
            "hedef_bildirildi": False,
        }
        mevcut_bakiyeyi_yeni_kaleme_dagit(aktif_hesap, eklenen_kalem, diger_kalemler)
        diger_kalemler.append(eklenen_kalem)
        kalemler[:] = diger_kalemler
        aktif_hesap["bos_kalem_silindi"] = False
        bos_bakiye_senkronize_et(kalemler, genel_bakiye=aktif_hesap["bakiye"])

        guncellenen = hesabi_guncelle(aktif_hesap)
        muhasebe_ekrani_goster(guncellenen, baslangic_bildirimi=("basari", f"'{ad}' kalemi eklendi."))

    yk_yuzde.bind("<Return>", yeni_kalemi_kaydet)

    tk.Button(
        yeni_kalem_formu,
        text="Kaydet",
        command=yeni_kalemi_kaydet,
        bg=BUTON_RENGI,
        fg=YAZI_SIYAH,
        activebackground=BUTON_HOVER_RENGI,
        activeforeground=YAZI_SIYAH,
        relief="flat",
        font=("Segoe UI", 8, "bold"),
        cursor="hand2",
        padx=9,
        pady=3,
    ).pack(side="right", padx=(0, 6), pady=5)

    def kalan_yuzde_metnini_guncelle():
        diger_toplam = round(
            sum(k["yuzde"] for k in aktif_hesap["kalemler"] if not bos_bakiye_kalemi_mi(k)),
            2,
        )
        kalan = max(0.0, round(100.0 - diger_toplam, 2))
        kalan_yuzde_ipucu.config(text=f"Dağıtılabilir kalan pay: %{kalan:g}")

    def yeni_kalem_formunu_ac_kapat():
        if yeni_kalem_kapsayici.winfo_ismapped():
            yeni_kalem_kapsayici.pack_forget()
            kalem_tuvali.configure(height=210)
        else:
            kalan_yuzde_metnini_guncelle()
            kalem_tuvali.configure(height=155)
            yeni_kalem_kapsayici.pack(fill="x", padx=24, pady=(0, 2))
            yk_durum["mod"] = MOD_STANDART
            yk_durum["hedef"] = None
            yk_mod_lbl.pack_forget()
            yk_hedef_satiri.pack_forget()
            yk_ad.delete(0, tk.END)
            yk_yuzde.delete(0, tk.END)
            yk_hedef_entry.delete(0, tk.END)
            yk_ad.focus_set()

    # Küçük "Kalemler" Başlığı, Kur Bilgisi, Ufak Yenileme Butonu ve "+ Yeni Kalem" Düğmesi
    kalem_baslik_satiri = tk.Frame(icerik_cercevesi, bg=ARKA_PLAN_RENGI)
    kalem_baslik_satiri.pack(fill="x", padx=24, pady=(2, 2))

    tk.Label(
        kalem_baslik_satiri,
        text="Kalemler",
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        font=("Segoe UI", 9, "bold"),
    ).pack(side="left")

    tk.Label(
        kalem_baslik_satiri,
        text=f"USD {tutar_formatla(KUR_DURUMU['usd_try'])} · Altın {tutar_formatla(KUR_DURUMU['gram_altin_try'])}",
        bg=ARKA_PLAN_RENGI,
        fg="#8C8C8C",
        font=("Segoe UI", 7, "bold"),
    ).pack(side="left", padx=(6, 2))

    def kurlari_manuel_yenile():
        def yenileme_bitti(canli_mi):
            if icerik_cercevesi.winfo_exists():
                bildirim_metni = "Kurlar güncellendi." if canli_mi else "Güncel kurlar varsayılan piyasa değeriyle yenilendi."
                muhasebe_ekrani_goster(aktif_hesap, baslangic_bildirimi=("basari", bildirim_metni))

        kurlari_guncelle_arka_plan(tamamlandi_callback=yenileme_bitti)

    tk.Button(
        kalem_baslik_satiri,
        text="↻",
        command=kurlari_manuel_yenile,
        bg=ARKA_PLAN_RENGI,
        fg=YAZI_SOLUK,
        activebackground=GIRDI_ARKA_PLAN,
        activeforeground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 8, "bold"),
        cursor="hand2",
        padx=2,
        pady=0,
    ).pack(side="left")

    tk.Button(
        kalem_baslik_satiri,
        text="+ Yeni Kalem",
        command=yeni_kalem_formunu_ac_kapat,
        bg=GIRDI_ARKA_PLAN,
        fg=YAZI_BEYAZ,
        activebackground="#505050",
        activeforeground=YAZI_BEYAZ,
        relief="flat",
        font=("Segoe UI", 8, "bold"),
        cursor="hand2",
        padx=7,
        pady=2,
    ).pack(side="right")

    # Kaydırılabilir Kalem Listesi
    kalem_tuvali = tk.Canvas(
        icerik_cercevesi,
        bg=ARKA_PLAN_RENGI,
        highlightthickness=0,
        width=336,
        height=210,
    )
    kalem_tuvali.pack()

    kalem_liste_icerik = tk.Frame(kalem_tuvali, bg=ARKA_PLAN_RENGI)
    kalem_tuvali.create_window((0, 0), window=kalem_liste_icerik, anchor="nw", width=336)

    def liste_boyutunu_guncelle(event):
        kalem_tuvali.configure(scrollregion=kalem_tuvali.bbox("all"))

    kalem_liste_icerik.bind("<Configure>", liste_boyutunu_guncelle)

    def tekerlek_kaydir(event):
        kalem_tuvali.yview_scroll(int(-1 * (event.delta / 120)), "units")

    pencere.bind_all("<MouseWheel>", tekerlek_kaydir)

    def kalemi_sil_aksiyonu(kalem_idx):
        """Seçili kalemi siler; kalemdeki bakiyeyi genel bakiyeden düşer ve Boş Bakiye'yi günceller."""
        hedef_kalem = aktif_hesap["kalemler"][kalem_idx]
        if bos_bakiye_kalemi_mi(hedef_kalem):
            mesaj_etiketi.config(fg=UYARI_RENGI, text=f"'{BOS_BAKIYE_ADI}' kalemi yalnızca sistem tarafından yönetilir.")
            return

        silinen = aktif_hesap["kalemler"].pop(kalem_idx)
        silinen_bakiye = round(float(silinen.get("bakiye", 0.0)), 2)
        if silinen_bakiye > 0:
            aktif_hesap["bakiye"] = round(max(0.0, aktif_hesap["bakiye"] - silinen_bakiye), 2)

        aktif_hesap["bos_kalem_silindi"] = False
        bos_bakiye_senkronize_et(aktif_hesap["kalemler"], genel_bakiye=aktif_hesap["bakiye"])
        guncellenen = hesabi_guncelle(aktif_hesap)
        muhasebe_ekrani_goster(guncellenen, baslangic_bildirimi=("uyari", f"'{silinen['ad']}' kalemi silindi."))

    for idx, kalem in enumerate(aktif_hesap["kalemler"]):
        satir = tk.Frame(kalem_liste_icerik, bg=GIRDI_ARKA_PLAN)
        satir.pack(fill="x", pady=2, padx=4)

        sol_bilgi = tk.Frame(satir, bg=GIRDI_ARKA_PLAN)
        sol_bilgi.pack(side="left", fill="x", expand=True, padx=(6, 3), pady=4)

        tk.Label(
            sol_bilgi,
            text=f"{kalem['ad']} (%{kalem['yuzde']:g})",
            bg=GIRDI_ARKA_PLAN,
            fg=YAZI_BEYAZ,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(anchor="w")

        tk.Label(
            sol_bilgi,
            text=kalem_cevirim_metni(kalem),
            bg=GIRDI_ARKA_PLAN,
            fg=BASARI_RENGI if kalem.get("mod") == MOD_HEDEF and kalem.get("hedef_bildirildi") else YAZI_SOLUK,
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).pack(anchor="w")

        hedef_tutar = kalem.get("hedef")
        if kalem.get("mod") == MOD_HEDEF and isinstance(hedef_tutar, (int, float)) and hedef_tutar > 0:
            doluluk_oran = max(0.0, min(1.0, float(kalem.get("bakiye", 0.0)) / float(hedef_tutar)))
            bar_tuval = tk.Canvas(
                sol_bilgi,
                width=165,
                height=5,
                bg=ARKA_PLAN_RENGI,
                highlightthickness=0,
            )
            bar_tuval.pack(anchor="w", pady=(3, 0))
            dolum_genislik = int(round(165 * doluluk_oran))
            if dolum_genislik > 0:
                bar_tuval.create_rectangle(
                    0, 0, dolum_genislik, 5,
                    fill=BASARI_RENGI,
                    outline="",
                )

        sag_islem = tk.Frame(satir, bg=GIRDI_ARKA_PLAN)
        sag_islem.pack(side="right", padx=(3, 6), pady=4)

        if not bos_bakiye_kalemi_mi(kalem):
            dus_girdi = tk.Entry(
                sag_islem,
                bg=ARKA_PLAN_RENGI,
                fg=YAZI_BEYAZ,
                insertbackground=YAZI_BEYAZ,
                relief="flat",
                font=("Segoe UI", 9, "bold"),
                justify="center",
                width=7,
            )
            dus_girdi.pack(side="left", ipady=2, padx=(0, 4))

            def kalemden_dus_aksiyonu(i=idx, girdi_kutusu=dus_girdi):
                try:
                    dusulecek = tutar_ayristir(girdi_kutusu.get())
                except ValueError:
                    mesaj_etiketi.config(fg=UYARI_RENGI, text="Geçerli bir düşülecek tutar girin (ör. 500,00).")
                    return

                if dusulecek <= 0:
                    mesaj_etiketi.config(fg=UYARI_RENGI, text="Düşülecek tutar 0'dan büyük olmalıdır.")
                    return

                hedef_kalem = aktif_hesap["kalemler"][i]
                if dusulecek > hedef_kalem["bakiye"] + 1e-9:
                    mesaj_etiketi.config(
                        fg=UYARI_RENGI,
                        text=f"'{hedef_kalem['ad']}' kaleminde yeterli bakiye yok ({tutar_formatla(hedef_kalem['bakiye'])}).",
                    )
                    return

                if dusulecek > aktif_hesap["bakiye"] + 1e-9:
                    mesaj_etiketi.config(fg=UYARI_RENGI, text="Genel bakiyede yeterli tutar yok.")
                    return

                hedef_kalem["bakiye"] = round(max(0.0, hedef_kalem["bakiye"] - dusulecek), 2)
                aktif_hesap["bakiye"] = round(max(0.0, aktif_hesap["bakiye"] - dusulecek), 2)

                if hedef_kalem.get("mod") == MOD_HEDEF and hedef_kalem.get("hedef") is not None:
                    if hedef_kalem["bakiye"] < hedef_kalem["hedef"] - 1e-9:
                        hedef_kalem["hedef_bildirildi"] = False

                islem_kaydi_ekle(
                    aktif_hesap,
                    f"-{tutar_formatla(dusulecek)} TL ({hedef_kalem['ad']})",
                    yon="dusum",
                )
                guncellenen = hesabi_guncelle(aktif_hesap)
                muhasebe_ekrani_goster(guncellenen)

            dus_girdi.bind("<Return>", lambda event, fn=kalemden_dus_aksiyonu: fn())

            tk.Button(
                sag_islem,
                text="Düş",
                command=kalemden_dus_aksiyonu,
                bg=BUTON_RENGI,
                fg=YAZI_SIYAH,
                activebackground=BUTON_HOVER_RENGI,
                activeforeground=YAZI_SIYAH,
                relief="flat",
                font=("Segoe UI", 8, "bold"),
                cursor="hand2",
                padx=6,
                pady=2,
            ).pack(side="left", padx=(0, 3))

        uc_nokta_menu = tk.Menu(
            pencere,
            tearoff=0,
            bg=GIRDI_ARKA_PLAN,
            fg=YAZI_BEYAZ,
            activebackground="#555555",
            activeforeground=YAZI_BEYAZ,
            font=("Segoe UI", 9, "bold"),
        )
        if len(aktif_hesap["kalemler"]) > 1:
            uc_nokta_menu.add_command(
                label="Şu Kaleme Aktar",
                command=lambda i=idx: kaleme_aktar_ekrani_goster(aktif_hesap, i),
            )

        if bos_bakiye_kalemi_mi(kalem):
            uc_nokta_menu.add_command(
                label="Boş Bakiye (Sistem Yönetimli)",
                command=lambda: mesaj_etiketi.config(
                    fg=UYARI_RENGI,
                    text=f"'{BOS_BAKIYE_ADI}' kalemi yalnızca sistem tarafından yönetilir; yüzdelik %100 olunca otomatik silinir.",
                ),
            )
        else:
            uc_nokta_menu.add_command(
                label="Yeniden Adlandır / Yüzdesini Değiştir",
                command=lambda i=idx: kalem_duzenle_ekrani_goster(aktif_hesap, i),
            )
            uc_nokta_menu.add_command(
                label="Kalemi Sil",
                command=lambda i=idx: kalemi_sil_aksiyonu(i),
            )

        uc_nokta_btn = tk.Button(
            sag_islem,
            text="⋮",
            bg=GIRDI_ARKA_PLAN,
            fg=YAZI_BEYAZ,
            activebackground="#505050",
            activeforeground=YAZI_BEYAZ,
            relief="flat",
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
            padx=4,
            pady=1,
        )
        uc_nokta_btn.pack(side="left")
        uc_nokta_btn.bind("<Button-1>", lambda e, m=uc_nokta_menu: m.tk_popup(e.x_root, e.y_root))

    # Çıkış Butonu: En altta, tarih ve saatin hemen üzerinde
    yuvarlak_buton_olustur(
        icerik_cercevesi,
        "Çıkış",
        ana_ekrani_goster,
        genislik=140,
        yukseklik=34,
        yaricap=17,
        font_boyutu=10,
    ).pack(side="bottom", pady=(6, 4))


# Ana Pencere Ayarları
pencere = tk.Tk()
pencere.title("Muhasebe Uygulaması")
pencere.geometry("380x680")
pencere.configure(bg=ARKA_PLAN_RENGI)
pencere.resizable(False, False)

icerik_cercevesi = tk.Frame(pencere, bg=ARKA_PLAN_RENGI)
icerik_cercevesi.pack(fill="both", expand=True)

# Alt Kısım: Canlı Tarih ve Saat
alt_cerceve = tk.Frame(pencere, bg=ARKA_PLAN_RENGI)
alt_cerceve.pack(side="bottom", fill="x", padx=35, pady=35)

tarih_etiketi = tk.Label(
    alt_cerceve,
    text="",
    bg=ARKA_PLAN_RENGI,
    fg=YAZI_BEYAZ,
    font=("Segoe UI", 12, "bold"),
)
tarih_etiketi.pack(side="left")

saat_etiketi = tk.Label(
    alt_cerceve,
    text="",
    bg=ARKA_PLAN_RENGI,
    fg=YAZI_BEYAZ,
    font=("Segoe UI", 12, "bold"),
)
saat_etiketi.pack(side="right")

kurlari_guncelle_arka_plan()
uyari_etiketi = ana_ekrani_goster()
zaman_guncelle()
pencere.mainloop()