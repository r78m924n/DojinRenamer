import os
import csv
import re
import time
import math
import pickle
import requests
import shutil
from urllib.parse import urlsplit

from selenium import webdriver
from selenium.webdriver.common.by import By
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException

__version__ = "1.2.0"
PAGE_LOAD_TIMEOUT = 30
THUMB_EXTS = {".jpg", ".webp"}  # サムネイル保存に使う拡張子


def open_product_page(driver, url):
    print(f"  → 商品ページ移動開始: {url}", flush=True)
    driver.get(url)
    print(f"  → 商品ページ移動完了: {driver.current_url}", flush=True)


def close_browser(driver):
    print("ブラウザ終了処理を開始します...", flush=True)
    try:
        driver.quit()
    except Exception as e:
        print(f"⚠ ブラウザ終了失敗: {type(e).__name__}: {e}", flush=True)
    else:
        print("ブラウザを閉じました。", flush=True)

# ==========================================
# 1. ユーティリティ
# ==========================================
def sanitize_filename(name):
    if not name: return ""
    table = str.maketrans({'/': '／', ':': '：', '*': '＊', '?': '？', '<': '＜', '>': '＞', '|': '｜'})
    name = name.translate(table)
    name = re.sub(r'[\\"\x00-\x1f\x7f]', '', name)
    name = name.replace('\n', ' ').replace('\r', '').replace('\t', ' ')
    return re.sub(r'\s+', ' ', name).strip().rstrip('.')

def format_date(s):
    if not s: return ""
    m = re.search(r"\d{4}/\d{2}/\d{2}", s)
    if m: return m.group(0).replace("/", "")
    m = re.search(r"\d{8}", s)
    if m: return m.group(0)
    m = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", s)
    if m: return f"{m.group(1)}{int(m.group(2)):02d}{int(m.group(3)):02d}"
    return ""

def clean_title(title):
    if not title: return ""
    patterns = [r'\b[Vv]er\.?\s*[0-9]+(?:\.[0-9]+)*[a-zA-Z]?\b', r'\bv[-_]?\s*[0-9]+(?:\.[0-9]+)*[a-zA-Z]?\b']
    for p in patterns: title = re.sub(p, '', title)
    title = re.sub(r"^【[^】]*[%％]\s*OFF[^】]*】\s*", "", title, flags=re.IGNORECASE)
    return title.strip()

def get_dlsite_direct_thumb(cid):
    # RJやVJなどのアルファベット部分と、数字部分を分けて抽出
    m = re.match(r'([a-zA-Z]+)(\d+)', cid)
    if not m: return ""
    
    prefix = m.group(1).upper() # RJ や VJ
    num_str = m.group(2)
    folder_num = math.ceil(int(num_str) / 1000) * 1000
    
    folder_str = f"{prefix}{str(folder_num).zfill(len(num_str))}"
    return f"https://img.dlsite.jp/modpub/images2/work/doujin/{folder_str}/{cid.upper()}_img_main.jpg"

def download_image(url, save_path):
    if not url: return
    try:
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=15)
        if r.status_code == 200:
            with open(save_path, "wb") as f:
                f.write(r.content)
            # 🌟 成功したことが一目でわかるようにログを追加
            print(f"  🖼 画像保存完了: {os.path.basename(save_path)}")
        else:
            print(f"  ❌ 画像DL失敗: サーバーエラー (ステータスコード {r.status_code}) - {url}")
    except Exception as e:
        print(f"  ❌ 画像DL失敗: {e}")

# Cookie処理
def load_cookies(driver):
    if not os.path.exists("cookies.pkl"): return False
    with open("cookies.pkl", "rb") as f:
        cookies = pickle.load(f)
    for c in cookies:
        try: driver.add_cookie(c)
        except: pass
    return True

def save_cookies(driver):
    with open("cookies.pkl", "wb") as f:
        pickle.dump(driver.get_cookies(), f)


FANZA_YES = (By.XPATH, "//a[contains(normalize-space(.),'はい')] | //button[contains(normalize-space(.),'はい')]")


def fanza_age_page(driver):
    # 商品ページの「はい」や、ログインURL内の戻り先は判定に使わない。
    url = urlsplit(driver.current_url)
    return (
        url.hostname in {"www.dmm.co.jp", "dmm.co.jp", "www.fanza.jp", "fanza.jp"}
        and any(part in {"age", "age_check", "age_check.html"}
                for part in url.path.lower().split("/"))
    )


def fanza_yes_button(driver):
    if not fanza_age_page(driver):
        return None
    return next((button for button in driver.find_elements(*FANZA_YES)
                 if button.is_displayed() and button.is_enabled()), None)


def wait_fanza_ready(driver):
    # URLと読み込み状態が連続して安定するまで、遅延リダイレクトを待つ。
    previous = None
    stable = 0

    def ready(browser):
        nonlocal previous, stable
        url = browser.current_url
        if browser.execute_script("return document.readyState") != "complete" or fanza_age_page(browser):
            stable = 0
            previous = None
            return False
        stable = stable + 1 if url == previous else 0
        previous = url
        return stable >= 2

    try:
        WebDriverWait(driver, PAGE_LOAD_TIMEOUT).until(ready)
    except TimeoutException as e:
        raise TimeoutException(f"FANZAの遷移完了待ちがタイムアウトしました: {driver.current_url}") from e


def confirm_fanza_age(driver):
    if fanza_age_page(driver):
        try:
            button = WebDriverWait(driver, PAGE_LOAD_TIMEOUT).until(fanza_yes_button)
        except TimeoutException as e:
            raise TimeoutException(f"FANZAの年齢確認ボタン待ちがタイムアウトしました: {driver.current_url}") from e
        print("  → FANZA年齢確認: はいをクリックします。", flush=True)
        button.click()
    wait_fanza_ready(driver)
    try:
        save_cookies(driver)
    except OSError as e:
        print(f"  ⚠ Cookie保存失敗: {e}", flush=True)


def setup_fanza(driver):
    driver.get("https://www.dmm.co.jp/")
    if load_cookies(driver):
        driver.refresh()
    # Cookieファイルの存在を年齢確認完了の根拠にしない。
    confirm_fanza_age(driver)


def open_fanza_product(driver, url):
    for attempt in range(2):
        open_product_page(driver, url)
        age_page = fanza_age_page(driver)
        if age_page:
            confirm_fanza_age(driver)
        else:
            wait_fanza_ready(driver)
        actual = urlsplit(driver.current_url)
        redirected = age_page or (
            actual.hostname in {"www.fanza.jp", "www.dmm.co.jp", "fanza.jp", "dmm.co.jp"}
            and actual.path.rstrip("/") in {"", "/top"}
        )
        if redirected:
            if attempt == 0:
                print("  → 年齢確認・トップ転送後のため、同じ商品を1回再取得します。", flush=True)
                continue
            raise RuntimeError(f"商品ページに到達できませんでした: {driver.current_url}")
        # 固定秒数ではなく、作品名とサークル名が揃うまで待つ。
        def product_ready(browser):
            titles = browser.find_elements(By.TAG_NAME, "h1")
            circles = browser.find_elements(By.CSS_SELECTOR, ".circleName__txt")
            return (any(e.text.strip() for e in titles)
                    and any((e.get_attribute("textContent") or "").strip() for e in circles))
        try:
            WebDriverWait(driver, PAGE_LOAD_TIMEOUT).until(product_ready)
        except TimeoutException as e:
            raise TimeoutException(f"作品情報の表示待ちがタイムアウトしました: {driver.current_url}") from e
        return

# ==========================================
# 2. スクレイパー群
# ==========================================
def fetch_fanza(driver, cid):
    print(f"🌐 FETCH FANZA: {cid}")
    url = f"https://www.dmm.co.jp/dc/doujin/-/detail/=/cid={cid}/"
    open_fanza_product(driver, url)

    data = {"cid": cid, "url": url, "circle": "", "title": "", "format": "", "release_date": "", "update_date": "", "version": "", "thumb": ""}

    try: data["title"] = driver.find_element(By.TAG_NAME, "h1").text
    except Exception as e:
        print(f"  ⚠ タイトル取得失敗: {type(e).__name__}: {e}", flush=True)
    try: data["circle"] = driver.find_element(By.CSS_SELECTOR, ".circleName__txt").get_attribute("textContent").strip()
    except Exception as e:
        print(f"  ⚠ サークル名取得失敗: {type(e).__name__}: {e}", flush=True)
    try: data["format"] = driver.find_element(By.CSS_SELECTOR, ".c_icon_productGenre").text.strip()
    except: pass

    try:
        for b in driver.find_elements(By.CSS_SELECTOR, "dl.informationList"):
            try:
                dt = b.find_element(By.CSS_SELECTOR, ".informationList__ttl").text
                dd = b.find_element(By.CSS_SELECTOR, ".informationList__txt").text.split("\n")[0].strip()
                if "配信開始日" in dt: data["release_date"] = dd
                elif "最終更新日" in dt: data["update_date"] = dd
            except: continue
    except: pass

    try:
        ver_text = driver.find_element(By.CSS_SELECTOR, ".updateInfo-item .version").text
        m = re.search(r'([0-9]+(?:\.[0-9]+)*[a-zA-Z]?)', ver_text)
        if m: data["version"] = f"Ver{m.group(1)}"
    except:
        m = re.search(r'[Vv]er\.?\s*([0-9]+(?:\.[0-9]+)*[a-zA-Z]?)', data["title"])
        if m: data["version"] = f"Ver{m.group(1)}"

    try:
        html = driver.page_source
        m = re.search(r'https://doujin-assets\.dmm\.co\.jp/[^"]+?pr\.jpg', html)
        if not m: m = re.search(r'https://doujin-assets\.dmm\.co\.jp/[^"]+?jp-\d+\.jpg', html)
        if m: data["thumb"] = m.group(0)
    except: pass

    return data

def text_of(element):
    # 非表示要素でも取れるよう textContent を使う
    return re.sub(r'\s+', ' ', element.get_attribute("textContent") or "").strip()


def dlsite_product_info(driver):
    """作品情報の項目名 -> 値要素。2026年の新レイアウトと旧テーブルの両方に対応。"""
    info = {}
    items = driver.find_elements(By.CSS_SELECTOR, ".c-productInfo__item, #work_outline tr")
    for item in items:
        try:
            key = text_of(item.find_element(By.CSS_SELECTOR, ".c-productInfo__key, th"))
            value = item.find_element(By.CSS_SELECTOR, ".c-productInfo__value, td")
        except Exception:
            continue
        info.setdefault(key, value)
    return info


DLSITE_API = "https://www.dlsite.com/maniax/api/=/product.json?workno={cid}"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"


def fetch_dlsite_api(cid):
    """DLsite公式の作品情報JSON。フロア（maniax/aix/pro等）やページの作りに左右されない。
    更新情報はJSONに含まれない（update_date はファイル更新以外でも変わる）ため取らない。"""
    try:
        r = requests.get(DLSITE_API.format(cid=cid), headers={"User-Agent": USER_AGENT}, timeout=15)
        r.raise_for_status()
        items = r.json()
    except (requests.RequestException, ValueError) as e:
        print(f"  ⚠ 作品情報JSON取得失敗: {type(e).__name__}: {e}", flush=True)
        return {}
    work = next((x for x in items if isinstance(x, dict) and str(x.get("workno", "")).upper() == cid), None) \
        if isinstance(items, list) else None
    if not work:
        print("  ⚠ 作品情報JSONに該当作品がありません。", flush=True)
        return {}
    thumb = (work.get("image_main") or {}).get("url") or ""
    if thumb.startswith("//"):
        thumb = "https:" + thumb
    return {
        "title": (work.get("work_name") or "").strip(),
        "circle": (work.get("maker_name") or "").strip(),
        "format": (work.get("work_type_string") or "").strip(),
        "release_date": (work.get("regist_date") or "")[:10].replace("-", "/"),
        "thumb": thumb,
    }


def fetch_dlsite_page(driver, cid):
    """作品ページから読める項目を返す。エラーページなら None。"""
    url = f"https://www.dlsite.com/maniax/work/=/product_id/{cid}.html"
    open_product_page(driver, url)
    time.sleep(2)

    # 年齢確認の再チェック（念のため）
    if "error/age" in driver.current_url or "age_check" in driver.current_url:
        try:
            btn = WebDriverWait(driver, 5).until(EC.element_to_be_clickable((By.CSS_SELECTOR, ".btn_yes, .btn-yes")))
            btn.click()
            time.sleep(2)
        except: pass

    if "error" in driver.current_url and "age" not in driver.current_url:
        print("   -> 🔒 作品ページはアクセス制限/404です。")
        return None

    data = {}
    try: data["title"] = driver.find_element(By.ID, "work_name").text.strip()
    except Exception: pass
    info = dlsite_product_info(driver)

    # サークル名（同人）またはブランド名（VJ等）の最初のリンク
    maker = info.get("サークル名") or info.get("ブランド名")
    try:
        if maker is not None:
            data["circle"] = text_of(maker.find_element(By.TAG_NAME, "a"))
        else:
            data["circle"] = text_of(driver.find_element(By.CSS_SELECTOR, ".maker_name a"))
    except Exception: pass

    # 作品形式は最初のタグのみ
    try:
        if "作品形式" in info:
            tags = [text_of(e) for e in info["作品形式"].find_elements(By.CSS_SELECTOR, "a, span")]
            data["format"] = next((t for t in tags if t), "")
        else:
            data["format"] = text_of(driver.find_element(By.ID, "category_type")).split()[0]
    except: pass

    for key, value in info.items():
        text = text_of(value)
        m = re.search(r'\d{4}年\d{1,2}月\d{1,2}日', text)
        if "販売日" in key:
            if m: data["release_date"] = m.group(0)
        elif "更新情報" in key or "更新日" in key:
            data["update_date"] = m.group(0) if m else text

    # サムネイル: OGPタグ → 旧DOM
    try:
        data["thumb"] = driver.find_element(By.CSS_SELECTOR, 'meta[property="og:image"]').get_attribute("content")
    except:
        try:
            thumb_url = driver.find_element(By.CSS_SELECTOR, ".product-slider-data div[data-src]").get_attribute("data-src")
            data["thumb"] = "https:" + thumb_url if thumb_url.startswith("//") else thumb_url
        except: pass
    return data


def fetch_dlsite(driver, cid):
    """作品情報JSONを優先し、JSONにない項目（更新情報など）だけ作品ページで補う。"""
    print(f"🌐 FETCH DLsite: {cid}")
    url = f"https://www.dlsite.com/maniax/work/=/product_id/{cid}.html"
    data = {"cid": cid, "url": url, "circle": "", "title": "", "format": "", "release_date": "", "update_date": "", "version": "", "thumb": ""}
    data.update({k: v for k, v in fetch_dlsite_api(cid).items() if v})
    from_api = has_required_metadata(data)

    try:
        page = fetch_dlsite_page(driver, cid)
    except Exception as e:
        if not from_api:
            raise
        print(f"  ⚠ 作品ページ取得失敗（作品情報JSONで続行）: {type(e).__name__}: {e}", flush=True)
        page = {}
    if page is None and not from_api:
        return None
    for key, value in (page or {}).items():
        if value and not data.get(key):
            data[key] = value

    if not data["title"]: print("  ⚠ タイトル取得失敗", flush=True)
    if not data["circle"]: print("  ⚠ サークル名取得失敗", flush=True)

    m = re.search(r'[Vv]er\.?\s*([0-9]+(?:\.[0-9]+)*[a-zA-Z]?)', data["title"])
    if m: data["version"] = f"Ver{m.group(1)}"
    if not data["thumb"]:
        # 最終手段: URL直接生成
        data["thumb"] = get_dlsite_direct_thumb(cid)
    return data

def get_metadata(driver, cid):
    cid_upper = cid.upper()
    # RJ または VJ で始まる場合はDLsiteへ
    if cid_upper.startswith("RJ") or cid_upper.startswith("VJ"):
        return fetch_dlsite(driver, cid_upper)
    elif cid.startswith("d_") or re.match(r'^[a-z]+', cid):
        return fetch_fanza(driver, cid)
    return None

# ==========================================
# 3. フォルダ/ファイル名生成ロジック
# ==========================================
def has_required_metadata(data):
    """実際の名前に使うタイトルとサークル名が取得できたか確認する。"""
    return bool(
        data
        and sanitize_filename(data.get("circle", ""))
        and clean_title(sanitize_filename(data.get("title", "")))
    )


def load_failures(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {row["cid"].upper(): row for row in csv.DictReader(f)}


def save_failures(path, failures):
    """置き換えに成功するまで既存のエラーリストを保持する。"""
    temporary = path + ".tmp"
    try:
        with open(temporary, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["cid", "reason"])
            writer.writeheader()
            writer.writerows(failures.values())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def build_base_name(data, include_version=True):
    """拡張子抜きのベースとなるファイル/フォルダ名を生成"""
    clean_circle = sanitize_filename(data.get("circle", ""))
    clean_title_str = clean_title(sanitize_filename(data.get("title", "")))
    fmt = data.get("format", "")
    rel_date = format_date(data.get("release_date", ""))
    
    name = f"[{clean_circle}][{data['cid']}]"
    if fmt: name += f"[{fmt}]"
    if rel_date: name += f"[{rel_date}]"
    name += f" {clean_title_str}"
    
    # 🌟 画像用の名前を生成する時は、このバージョン付与処理をスキップする
    if include_version:
        ver_suffix = data.get("version", "")
        if not ver_suffix and data.get("update_date"):
            up_date = format_date(data.get("update_date", ""))
            if up_date:
                ver_suffix = f"Update_{up_date}"
        if ver_suffix:
            name += f" {ver_suffix}"
    
    return sanitize_filename(name)

# ==========================================
# 4. メイン処理
# ==========================================
def main():
    print(f"DojinRenamer v{__version__}", flush=True)
    base_dir = "targets"
    os.makedirs(base_dir, exist_ok=True)
    url_file = os.path.join(base_dir, "url.txt")
    failure_file = os.path.join(base_dir, "failed.csv")
    failures = load_failures(failure_file)

    url_cids = []
    if os.path.exists(url_file):
        with open(url_file, encoding="utf-8") as f:
            url_cids = [line.strip() for line in f if line.strip()]

	# 【修正前】
    # files = [f for f in os.listdir(base_dir) if os.path.isfile(os.path.join(base_dir, f)) and f != "url.txt"]
    # ...
    # for file in files:

    # ==========================================
    # 🌟 【修正後】ファイルもフォルダも両方拾う
    # ==========================================
    items = [f for f in os.listdir(base_dir) if f not in {"url.txt", "failed.csv", "failed.csv.tmp"}]

    # 処理対象は url.txt と targets 内のファイル/フォルダだけ。
    # failed.csv は失敗の記録であり、自動では再試行しない（再試行は url.txt に書き戻す）。
    # サイトごとの表記を統一し、入力・ファイル間の重複アクセスを防ぐ。
    def normalize_cid(cid):
        return cid.upper() if cid.upper().startswith(("RJ", "VJ")) else cid.lower()

    url_cids = list(dict.fromkeys(normalize_cid(cid) for cid in url_cids))
    target_cids = set(url_cids)
    file_targets = [] # (元の名前, CID) のリスト

    for item in items:
        # 本ツールが保存したサムネイル画像は作品ではないので対象外
        if os.path.isfile(os.path.join(base_dir, item)) and os.path.splitext(item)[1].lower() in THUMB_EXTS:
            continue
        # RJ, VJ, d_ を含む名前ならファイルでもフォルダでも検知
        m = re.search(r'(d_\d+|RJ\d+|VJ\d+)', item, flags=re.IGNORECASE)
        if m:
            cid = normalize_cid(m.group(1))
            target_cids.add(cid)
            file_targets.append((item, cid))

    if not target_cids:
        print("📁 処理対象のCIDやファイルが見つかりません。")
        input("Enterで終了...")
        return

    # --- ブラウザ初期化 ---
    options = webdriver.ChromeOptions()
    # options.add_argument("--headless=new")
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    driver.set_page_load_timeout(PAGE_LOAD_TIMEOUT)

    needs_dlsite = any(c.upper().startswith("RJ") or c.upper().startswith("VJ") for c in target_cids)
    needs_fanza = any(c.startswith("d_") or re.match(r'^[a-z]+', c) for c in target_cids)

    print("🔧 ブラウザの初期セットアップを実行中...")
    if needs_dlsite:
        driver.get("https://www.dlsite.com/maniax/")
        time.sleep(2)
        try:
            btn = driver.find_element(By.CSS_SELECTOR, ".btn_yes, .btn-yes, .work_welcome")
            btn.click()
            print("  -> DLsite 年齢確認を突破しました。画面遷移を待機します...")
            time.sleep(4) # 👈 ここが先ほどのエラーの特効薬です！
        except: pass

    if needs_fanza:
        try:
            setup_fanza(driver)
        except Exception as e:
            print(f"  ⚠ FANZA初期化失敗: {type(e).__name__}: {e}。各商品で再確認します。", flush=True)

    # --- 情報収集ループ ---
    print("\n🚀 情報取得を開始します...")
    data_map = {}
    failed_cids = set()
    for cid in target_cids:
        reason = "タイトルまたはサークル名を取得できませんでした（アクセス制限・情報欠落など）"
        try:
            data = get_metadata(driver, cid)
        except Exception as e:
            data = None
            reason = f"{type(e).__name__}: {e}"
        if has_required_metadata(data):
            data_map[cid] = data
            failures.pop(cid.upper(), None)
            print("  ✅ 取得完了")
        else:
            failed_cids.add(cid)
            failures[cid.upper()] = {"cid": cid, "reason": reason}
            print(f"  ⚠ {cid}: {reason}（既存の名前は保持）。", flush=True)

    # 終了処理が応答しなくても失敗理由とローカル処理結果が残るよう、保存を先に行う。
    print("\n✅ スクレイピング完了。取得結果を保存します。", flush=True)
    try:
        save_failures(failure_file, failures)
    except OSError as e:
        print(f"❌ failed.csv の保存に失敗しました。url.txt を保持して終了します: {e}")
        close_browser(driver)
        return

    # ==========================================
    # 🌟 ファイル/フォルダのローカル操作
    # ==========================================
    print("\n📦 フォルダ作成・ファイルリネームを開始します...")

    # 1. url.txt -> フォルダ作成
    for cid in url_cids:
        if cid in data_map:
            # フォルダ名はバージョンあり、画像名はバージョンなしで生成
            base_name = build_base_name(data_map[cid], include_version=True)
            img_base_name = build_base_name(data_map[cid], include_version=False)
            
            folder_path = os.path.join(base_dir, base_name)
            os.makedirs(folder_path, exist_ok=True)
            print(f"  📁 フォルダ作成: {base_name}")
            
            # サムネ保存 (.webp対応 ＆ 重複防止)
            thumb_url = data_map[cid].get("thumb")
            if thumb_url:
                img_ext = ".webp" if ".webp" in thumb_url.lower() else ".jpg"
                alt_ext = ".jpg" if img_ext == ".webp" else ".webp" # 新旧フォーマットの重複防止用
                
                img_path = os.path.join(base_dir, img_base_name + img_ext)
                alt_path = os.path.join(base_dir, img_base_name + alt_ext)
                
                # 既にjpgかwebpのどちらかが存在していればDLしない
                if not os.path.exists(img_path) and not os.path.exists(alt_path):
                    download_image(thumb_url, img_path)

    # 2. ファイル/既存フォルダ -> リネーム処理
    for item, cid in file_targets:
        if cid in data_map:
            src = os.path.join(base_dir, item)
            
            if not os.path.exists(src):
                continue
                
            is_dir = os.path.isdir(src)

            # リネーム用と画像用で名前を分ける
            base_name = build_base_name(data_map[cid], include_version=True)
            img_base_name = build_base_name(data_map[cid], include_version=False)
            
            if is_dir:
                new_filename = base_name
            else:
                ext = os.path.splitext(item)[1]
                new_filename = base_name + ext
            
            dst = os.path.join(base_dir, new_filename)
            
            # 💡 サムネ保存 (.webp対応 ＆ 重複防止)
            thumb_url = data_map[cid].get("thumb")
            if thumb_url:
                img_ext = ".webp" if ".webp" in thumb_url.lower() else ".jpg"
                alt_ext = ".jpg" if img_ext == ".webp" else ".webp"
                
                img_path = os.path.join(base_dir, img_base_name + img_ext)
                alt_path = os.path.join(base_dir, img_base_name + alt_ext)
                
                if not os.path.exists(img_path) and not os.path.exists(alt_path):
                    download_image(thumb_url, img_path)
            
            # 既に完璧な名前にリネーム済みの場合はスキップ
            if src == dst:
                continue
            
            try:
                os.rename(src, dst)
                if is_dir:
                    print(f"  📁 フォルダリネーム完了: {item} -> {new_filename}")
                else:
                    print(f"  📝 ファイルリネーム完了: {item} -> {new_filename}")
            except Exception as e:
                print(f"  ❌ リネーム失敗 ({item}): {e}")

    # ==========================================
    # 🌟 url.txt の更新（成功したCIDの削除）
    # ==========================================
    if os.path.exists(url_file) and url_cids:
        # 失敗したIDも、エラーリストへの保存後に処理対象から取り除く。
        remaining_cids = [cid for cid in url_cids if cid not in data_map and cid not in failed_cids]
        
        # 減っている場合のみ上書き保存を実行
        if len(remaining_cids) < len(url_cids):
            with open(url_file, "w", encoding="utf-8") as f:
                for cid in remaining_cids:
                    f.write(cid + "\n")
            print(f"\n📝 url.txt を更新しました（処理済み {len(url_cids) - len(remaining_cids)} 件を削除しました。取得失敗は failed.csv を確認してください）")

    print("\n✅ ローカル処理とリスト保存が完了しました。", flush=True)
    close_browser(driver)
    print("\n🏁 全ての処理が完了しました！")
    input("Enterキーを押すと画面を閉じます...")

if __name__ == "__main__":
    main()
