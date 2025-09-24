# app.py — Keyfiyyət artırılmış: çox-mənbə skorlama, ehtiyat regex ekstraksiya,
# güvən (confidence) hesabı, mənbə detalı, serverdən JSON/CSV yükləmə.
import os
import re
import json
import uuid
import threading
import time
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any, Optional
from urllib.parse import urlparse

import pandas as pd
import requests
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
from ddgs import DDGS
import google.generativeai as genai
import logging
from concurrent.futures import ThreadPoolExecutor
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# ============================
# Konfiqurasiya və hazırlıq
# ============================
BASE_DIR = Path(__file__).parent.resolve()
UPLOAD_FOLDER = str(BASE_DIR / "uploads")
RESULTS_FOLDER = str(BASE_DIR / "results")
LOGS_FOLDER = str(BASE_DIR / "logs")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(RESULTS_FOLDER, exist_ok=True)
os.makedirs(LOGS_FOLDER, exist_ok=True)

# Logging qurulumu
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(os.path.join(LOGS_FOLDER, "app.log")),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

load_dotenv(dotenv_path=os.path.join(BASE_DIR, "config.env"))

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
cfg_path = os.path.join(BASE_DIR, "config.json")
if (not GOOGLE_API_KEY) and os.path.exists(cfg_path):
    try:
        with open(cfg_path, 'r', encoding='utf-8') as f:
            GOOGLE_API_KEY = json.loads(f.read()).get("google_api_key")
    except Exception as e:
        logger.warning(f"Config.json oxunmadı: {e}")
        GOOGLE_API_KEY = None

if GOOGLE_API_KEY:
    genai.configure(api_key=GOOGLE_API_KEY)
    logger.info("Google Generative AI konfiqurasiya edildi")
else:
    logger.warning("Google API key tapılmadı - yalnız regex ekstraksiya işləyəcək")

app = Flask(__name__)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50MB max upload
CORS(app)

tasks: Dict[str, Dict[str, Any]] = {}

# Domain "etibarlılıq" ağırlıqları (istehsalçı, böyük mağazalar və s.)
TRUSTED_DOMAINS = {
    # istehsalçılar
    "apple.com": 3.0, "samsung.com": 3.0, "dell.com": 3.0, "hp.com": 3.0, "lenovo.com": 3.0,
    "asus.com": 2.5, "acer.com": 2.5, "xiaomi.com": 2.5, "logitech.com": 2.5, "sony.com": 3.0,
    # böyük mağazalar/kataloqlar
    "amazon.": 2.0, "ebay.": 1.5, "aliexpress.": 1.5, "bestbuy.": 2.0, "newegg.": 2.0,
    "hepsiburada.": 1.6, "trendyol.": 1.6, "n11.": 1.5
}

# HTTP session hazırlığı (retry logic ilə)
def create_session() -> requests.Session:
    session = requests.Session()
    retry_strategy = Retry(
        total=3,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["HEAD", "GET", "OPTIONS"],  # Əvvəl method_whitelist idi
        backoff_factor=1
    )
    adapter = HTTPAdapter(max_retries=retry_strategy)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session

# ============================
# Köməkçi funksiyalar
# ============================
def _strip(x: Optional[str]) -> Optional[str]:
    if isinstance(x, str):
        x = x.strip()
        return x if x else None
    return None

def _to_float_maybe(val) -> Optional[float]:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        s = val.replace(",", ".")
        s = re.sub(r"[^0-9.\-]", "", s)
        try:
            return float(s) if s else None
        except Exception:
            return None
    return None

def _domain_weight(url: str) -> float:
    try:
        host = urlparse(url).netloc.lower()
        for k, w in TRUSTED_DOMAINS.items():
            if k in host:
                return w
        return 1.0
    except Exception:
        return 1.0

def _tokenize(s: str) -> List[str]:
    s = s.lower()
    s = re.sub(r"[^a-z0-9ğüşıöç\-\s]", " ", s)
    return [t for t in s.split() if t]

def _name_similarity(q: str, found: Optional[str]) -> float:
    if not q or not found:
        return 0.0
    a = set(_tokenize(q))
    b = set(_tokenize(found))
    if not a or not b:
        return 0.0
    inter = len(a & b)
    uni = len(a | b)
    return inter / uni

def search_duckduckgo(query: str, max_results: int = 8) -> List[Dict[str, str]]:
    results = []
    regions = ["wt-wt", "tr-tr", "ru-ru", "us-en"]
    seen = set()
    
    logger.info(f"DuckDuckGo axtarışı: '{query}'")
    
    for reg in regions:
        try:
            with DDGS() as ddgs:
                for r in ddgs.text(query, region=reg, safesearch="off", max_results=max_results):
                    url = r.get("href") or r.get("url")
                    title = r.get("title") or ""
                    if not url or url in seen:
                        continue
                    seen.add(url)
                    results.append({"title": title, "href": url})
                    logger.debug(f"Tapıldı: {title[:60]}... - {url}")
        except Exception as e:
            logger.warning(f"DuckDuckGo xətası region {reg}: {e}")
            continue
        if len(results) >= max_results:
            break
    
    logger.info(f"Cəmi {len(results)} URL tapıldı")
    return results[:max_results]

def fetch_url(url: str, timeout: int = 30) -> Optional[str]:
    headers = {
        "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/122.0.0.0 Safari/537.36"),
        "Accept-Language": "az,en;q=0.9,tr;q=0.8,ru;q=0.7",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Encoding": "gzip, deflate",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
    }
    
    session = create_session()
    try:
        logger.debug(f"URL yüklənir: {url}")
        r = session.get(url, headers=headers, timeout=timeout, allow_redirects=True)
        if r.status_code == 200 and r.text and len(r.text) > 400:
            logger.debug(f"Uğurla yükləndi: {len(r.text)} simvol")
            return r.text
        else:
            logger.warning(f"URL yüklənmə xətası: {r.status_code}, məzmun ölçüsü: {len(r.text) if r.text else 0}")
    except Exception as e:
        logger.warning(f"URL yüklənmə xətası {url}: {e}")
    finally:
        session.close()
    return None

# ---------- Ehtiyat (regex) ekstraksiya ----------
_PRICE_PAT = re.compile(r"(?:AZN|₼|USD|\$|EUR|€)?\s*([0-9]{1,3}(?:[\\.,][0-9]{3})*(?:[\\.,][0-9]{2})?)", re.I)
_CURR_PAT = re.compile(r"(AZN|₼|USD|\$|EUR|€)", re.I)
_IMG_OG   = re.compile(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', re.I)
_TITLE_RE = re.compile(r"<title>(.*?)</title>", re.I | re.S)

def regex_extract(html: str, url: str) -> Dict[str, Any]:
    out = {
        "found_product_name": None,
        "price": None,
        "currency": None,
        "image_url": None,
        "manufacturer_name": None,
        "part_number": None,
        "attributes": None,
        "unspc_code": None,
        "additional_info": None
    }
    
    try:
        # Başlıq
        m = _TITLE_RE.search(html or "")
        if m:
            title = re.sub(r"\s+", " ", m.group(1)).strip()
            # Ümumi e-kommerс frazaları təmizlə
            title = re.sub(r"(?i)\s*[-|]\s*(satın al|buy now|shop|store|online).*$", "", title)
            out["found_product_name"] = _strip(title)
        
        # Open Graph şəkil
        m = _IMG_OG.search(html or "")
        if m:
            img_url = m.group(1)
            if img_url.startswith("//"):
                img_url = "https:" + img_url
            elif img_url.startswith("/"):
                base_url = f"{urlparse(url).scheme}://{urlparse(url).netloc}"
                img_url = base_url + img_url
            out["image_url"] = _strip(img_url)
        
        # Qiymət/valyuta
        pm = _PRICE_PAT.search(html or "")
        if pm:
            price_str = pm.group(1).replace(",", "").replace(".", "")
            try:
                price = float(price_str) / 100 if len(price_str) > 3 else float(price_str)
                out["price"] = price
            except:
                pass
                
        cm = _CURR_PAT.search(html or "")
        if cm:
            cur = cm.group(1).upper()
            if cur in ["AZN", "₼"]:
                out["currency"] = "AZN"
            elif cur in ["USD", "$"]:
                out["currency"] = "USD"
            elif cur in ["EUR", "€"]:
                out["currency"] = "EUR"
            else:
                out["currency"] = cur
                
        logger.debug(f"Regex ekstraksiya nəticəsi: {out['found_product_name'][:50] if out['found_product_name'] else 'boş'}")
        
    except Exception as e:
        logger.error(f"Regex ekstraksiya xətası: {e}")
    
    return out

# ---------- Gemini ekstraksiya ----------
GEMINI_MODEL_NAME = "gemini-1.5-pro"

def gemini_extract(raw_html: str, page_url: str, original_query: str) -> Optional[Dict[str, Any]]:
    if not GOOGLE_API_KEY:
        return None
        
    sys_prompt = (
        "You are a product info extraction engine. Return ONLY valid JSON. "
        "Missing fields must be null. No extra fields.\n"
        "Schema:\n"
        "{"
        '  "found_product_name": string or null,'
        '  "price": number or string or null,'
        '  "currency": string or null,'
        '  "image_url": string or null,'
        '  "manufacturer_name": string or null,'
        '  "part_number": string or null,'
        '  "attributes": array of strings or null,'
        '  "unspc_code": string or null,'
        '  "additional_info": string or null'
        "}\n"
        "Prefer prices on the page over ads. Use product details/spec tables. "
        "If multiple prices, choose the main single-unit price. "
        "Extract technical specifications as attributes array."
    )
    
    # HTML-i kəs (Gemini limiti üçün)
    truncated_html = raw_html[:100000] if raw_html else ""
    
    user_prompt = (
        f"ORIGINAL_QUERY: {original_query}\n"
        f"PAGE_URL: {page_url}\n"
        "HTML (possibly truncated):\n\n"
        f"{truncated_html}"
    )
    
    try:
        logger.debug(f"Gemini ekstraksiya başladı: {page_url}")
        model = genai.GenerativeModel(GEMINI_MODEL_NAME)
        
        # Retry mexanizmi
        for attempt in range(3):
            try:
                resp = model.generate_content([sys_prompt, user_prompt])
                text = (resp.text or "").strip()
                
                # JSON hissəsini tap
                m = re.search(r"\{[\s\S]*\}\s*$", text)
                if m:
                    text = m.group(0)
                
                data = json.loads(text)
                
                # Atributları düzgün format et
                if data.get("attributes") is not None and not isinstance(data["attributes"], list):
                    data["attributes"] = [str(data["attributes"])]
                
                logger.debug(f"Gemini uğurla tamamlandı: {data.get('found_product_name', 'N/A')[:50]}")
                return data
                
            except json.JSONDecodeError as e:
                logger.warning(f"Gemini JSON parse xətası (cəhd {attempt+1}): {e}")
                if attempt < 2:
                    time.sleep(1)
                    continue
                break
            except Exception as e:
                logger.warning(f"Gemini API xətası (cəhd {attempt+1}): {e}")
                if attempt < 2:
                    time.sleep(2)
                    continue
                break
                
    except Exception as e:
        logger.error(f"Gemini ekstraksiya ümumi xətası: {e}")
    
    return None

# ---------- Skorlama və ən yaxşı mənbənin seçilməsi ----------
def score_candidate(original_name: str, item: Dict[str, Any], url: str, title: str) -> Dict[str, Any]:
    # Ad oxşarlığı (ən vacib komponent)
    sim = _name_similarity(original_name, item.get("found_product_name")) * 4.0
    
    # Məlumat tamlığı ağırlıqları
    price_w = 1.5 if item.get("price") is not None else 0.0
    img_w = 0.7 if item.get("image_url") else 0.0
    brand_w = 0.8 if item.get("manufacturer_name") else 0.0
    attr_w = 0.5 if item.get("attributes") else 0.0
    
    # Domain etibarlılığı
    dom_w = _domain_weight(url)
    
    # Əsas xal
    raw_score = sim + price_w + img_w + brand_w + attr_w
    score = raw_score * dom_w
    
    return {
        "score": float(round(score, 3)),
        "breakdown": {
            "name_similarity": round(sim, 3),
            "has_price": price_w,
            "has_image": img_w,
            "has_brand": brand_w,
            "has_attributes": attr_w,
            "domain_weight": dom_w,
            "raw": round(raw_score, 3)
        }
    }

def analyze_one_product(name: str) -> Dict[str, Any]:
    query = name.strip()
    logger.info(f"Məhsul analizi başladı: '{query}'")
    
    # Axtarış nəticələrini əldə et
    serp = search_duckduckgo(query, max_results=8)
    if not serp:
        logger.warning(f"Heç bir axtarış nəticəsi tapılmadı: '{query}'")
        return create_empty_result(query, "Axtarış nəticəsi tapılmadı")
    
    best = None
    best_meta = None
    chosen_url = None
    chosen_title = None
    processed_count = 0
    
    # ThreadPoolExecutor ilə paralel işləmə
    def process_url(cand):
        url = cand.get("href")
        if not url:
            return None
            
        html = fetch_url(url, timeout=25)
        if not html:
            return None
            
        # 1) Gemini (əgər var)
        extracted = gemini_extract(html, url, query) if GOOGLE_API_KEY else None
        
        # 2) Ehtiyat regex
        if not extracted:
            extracted = regex_extract(html, url)
        
        if extracted:
            # Normalizasiya
            extracted["price"] = _to_float_maybe(extracted.get("price"))
            if isinstance(extracted.get("attributes"), list):
                attrs = [str(a).strip() for a in extracted["attributes"] if str(a).strip()]
                extracted["attributes"] = attrs if attrs else None
            
            meta = score_candidate(query, extracted, url, cand.get("title") or "")
            return {
                "extracted": extracted,
                "meta": meta,
                "url": url,
                "title": cand.get("title") or ""
            }
        return None
    
    # Paralel işləmə (maksimum 4 thread)
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(process_url, serp))
    
    # Ən yaxşı nəticəni seç
    for result in results:
        if result is None:
            continue
        processed_count += 1
        
        if (best is None) or (result["meta"]["score"] > best_meta["score"]):
            best = result["extracted"]
            best_meta = result["meta"]
            chosen_url = result["url"]
            chosen_title = result["title"]
    
    if processed_count == 0:
        logger.warning(f"Heç bir səhifə işlənmədi: '{query}'")
        return create_empty_result(query, "Səhifələr yüklənmədi")
    
    # yekun obyekt – həmişə bütün sahələr olsun
    out = create_result_object(query, chosen_url, chosen_title, best, best_meta)
    
    logger.info(f"Analiz tamamlandı: '{query}' - confidence: {out['confidence']:.2f}")
    return out

def create_empty_result(query: str, error_msg: str = None) -> Dict[str, Any]:
    return {
        "found_product_name": None,
        "purchase_link": None,
        "price": None,
        "currency": None,
        "image_url": None,
        "manufacturer_name": None,
        "part_number": None,
        "attributes": None,
        "unspc_code": None,
        "additional_info": error_msg,
        "original_name": query,
        "source_title": None,
        "source_domain": None,
        "confidence": 0.0,
        "score_breakdown": None
    }

def create_result_object(query: str, chosen_url: str, chosen_title: str, best: Dict, best_meta: Dict) -> Dict[str, Any]:
    out = {
        "found_product_name": None,
        "purchase_link": chosen_url,
        "price": None,
        "currency": None,
        "image_url": None,
        "manufacturer_name": None,
        "part_number": None,
        "attributes": None,
        "unspc_code": None,
        "additional_info": None,
        "original_name": query,
        "source_title": chosen_title,
        "source_domain": urlparse(chosen_url).netloc if chosen_url else None,
        "confidence": best_meta["score"] if best_meta else 0.0,
        "score_breakdown": best_meta["breakdown"] if best_meta else None
    }
    
    if best:
        for k in ["found_product_name","price","currency","image_url","manufacturer_name",
                  "part_number","attributes","unspc_code","additional_info"]:
            out[k] = best.get(k, out[k])
    
    return out

def _flatten_for_csv(r: Dict[str, Any]) -> Dict[str, Any]:
    """CSV üçün məlumatları düzgün formatlayır - tamamilə ingilis adları ilə"""
    return {
        "Attributes_name": r.get("found_product_name") or "",
        "Attributes_value": " | ".join(r.get("attributes") or []) if isinstance(r.get("attributes"), list) else "",
        "Image_of_material": r.get("image_url") or "",
        "Link_where_item_can_be_bought": r.get("purchase_link") or "",
        "Price": r.get("price") if r.get("price") is not None else "",
        "Currency": r.get("currency") or "",
        "Additional_optional_information": r.get("additional_info") or "",
        "Part_number": r.get("part_number") or "",
        "Manufacturer_name": r.get("manufacturer_name") or "",
        "UNSPSC_code": r.get("unspc_code") or "",
        "Source_Title": r.get("source_title") or "",
        "Source_Domain": r.get("source_domain") or "",
        "Confidence": r.get("confidence") if r.get("confidence") is not None else "",
        "Original_Name": r.get("original_name") or "",
    }

# ============================
# CSV işləmə - Gücləndirilmiş
# ============================
def detect_product_column(df: pd.DataFrame) -> tuple[str, pd.Series]:
    """Ən uyğun məhsul sütununu tapır və geri qaytarır"""
    priority_names = ["Material_Adi", "Məhsul", "Product", "Name", "material", "product", "item"]
    
    # 1) Prioritet adları yoxla
    for col in df.columns:
        if str(col).strip() in priority_names:
            series = df[col].astype(str).str.strip()
            return str(col), series
    
    # 2) Ad oxşarlığı əsasında
    for col in df.columns:
        col_lower = str(col).lower()
        for priority in ["material", "product", "item", "name", "məhsul"]:
            if priority in col_lower:
                series = df[col].astype(str).str.strip()
                return str(col), series
    
    # 3) Ən dolu mətn sütunu
    best_col = None
    best_score = 0
    
    for col in df.columns:
        if df[col].dtype == 'object' or 'str' in str(df[col].dtype).lower():
            series = df[col].astype(str).str.strip()
            non_empty = (series != "") & (series != "nan") & series.notna()
            fill_ratio = non_empty.sum() / len(series)
            avg_len = series[non_empty].str.len().mean() if non_empty.any() else 0
            
            # Skor: doluluq nisbəti * orta uzunluq
            score = fill_ratio * avg_len
            
            if score > best_score:
                best_score = score
                best_col = col
    
    if best_col is not None:
        series = df[best_col].astype(str).str.strip()
        return str(best_col), series
    
    # 4) Son çarə - birinci sütun
    first_col = df.columns[0]
    series = df[first_col].astype(str).str.strip()
    return str(first_col), series

def process_csv_file(task_id: str, filepath: str):
    """CSV faylını işləyir və nəticələri yaradır"""
    tasks[task_id]["status"] = "processing"
    tasks[task_id]["started_at"] = datetime.utcnow().isoformat() + "Z"
    tasks[task_id]["current_index"] = 0
    tasks[task_id]["total"] = 0

    final_results: List[Dict[str, Any]] = []
    meta: Dict[str, Any] = {
        "used_column": None,
        "total_rows_in_csv": 0,
        "non_empty_names": 0,
        "empty_rows_skipped": 0,
        "unique_names": 0,
        "duplicates_dropped": 0,
        "processing_errors": 0
    }

    try:
        logger.info(f"CSV işləməyə başlandı: {filepath}")
        
        # CSV oxuma cəhdləri
        df = None
        for encoding in ['utf-8', 'utf-8-sig', 'latin-1', 'cp1251', 'iso-8859-1']:
            for sep in [None, ',', ';', '\t', '|']:
                try:
                    df = pd.read_csv(filepath, encoding=encoding, sep=sep, header=None)
                    logger.info(f"CSV uğurla oxundu: encoding={encoding}, sep={sep}, shape={df.shape}")
                    break
                except Exception as e:
                    continue
            if df is not None:
                break
        
        if df is None:
            raise Exception("CSV fayl heç bir encoding/separator ilə oxunmadı")
        
        meta["total_rows_in_csv"] = int(df.shape[0])
        
        # Məhsul sütununu tap
        used_column, series = detect_product_column(df)
        meta["used_column"] = used_column
        logger.info(f"İstifadə ediləcək sütun: '{used_column}'")
        
        # Məlumat təmizlənməsi
        meta["empty_rows_skipped"] = int((series == "").sum() + (series == "nan").sum())
        series = series.replace(["", "nan"], pd.NA).dropna()
        
        before = int(series.shape[0])
        series = series.drop_duplicates()
        after = int(series.shape[0])
        
        meta["non_empty_names"] = before
        meta["unique_names"] = after
        meta["duplicates_dropped"] = before - after
        
        products = series.tolist()
        tasks[task_id]["total"] = len(products)
        
        if not products:
            raise Exception("CSV-də emal ediləcək məhsul tapılmadı")
        
        logger.info(f"Emal ediləcək məhsul sayı: {len(products)}")
        
        # Hər məhsulu analiz et
        for idx, prod_name in enumerate(products, start=1):
            if tasks[task_id].get("status") == "cancelled":
                logger.info("Task dayandırıldı")
                break
                
            tasks[task_id]["current_index"] = idx
            tasks[task_id]["current_product"] = prod_name
            
            try:
                item = analyze_one_product(prod_name)
            except Exception as e:
                logger.error(f"Məhsul analizi xətası '{prod_name}': {e}")
                meta["processing_errors"] += 1
                item = create_empty_result(prod_name, f"Analiz xətası: {str(e)}")
            
            final_results.append(item)
            
            # Progress update hər 5 məhsulda bir
            if idx % 5 == 0:
                logger.info(f"İrəliləyiş: {idx}/{len(products)} məhsul tamamlandı")

        # Nəticələri yaz
        json_path = Path(RESULTS_FOLDER) / f"{task_id}.json"
        json_path.write_text(json.dumps(final_results, ensure_ascii=False, indent=2), encoding="utf-8")
        
        csv_path = Path(RESULTS_FOLDER) / f"{task_id}.csv"
        flat_rows = [_flatten_for_csv(r) for r in final_results]
        pd.DataFrame(flat_rows).to_csv(csv_path, index=False, encoding="utf-8")
        
        tasks[task_id]["result_file"] = json_path.name
        tasks[task_id]["csv_file"] = csv_path.name
        tasks[task_id]["meta"] = meta
        tasks[task_id]["status"] = "done"
        tasks[task_id]["finished_at"] = datetime.utcnow().isoformat() + "Z"
        
        logger.info(f"Task tamamlandı: {task_id}, nəticə sayı: {len(final_results)}")
        
    except Exception as e:
        logger.error(f"CSV işləmə xətası: {e}")
        tasks[task_id]["status"] = "failed"
        tasks[task_id]["error"] = str(e)
        tasks[task_id]["finished_at"] = datetime.utcnow().isoformat() + "Z"

# ============================
# API Endpoints
# ============================
@app.route("/", methods=["GET"])
def root():
    return jsonify({
        "ok": True, 
        "message": "Product Analyzer API is running",
        "version": "2.0",
        "gemini_enabled": bool(GOOGLE_API_KEY)
    })

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "healthy", "timestamp": datetime.utcnow().isoformat() + "Z"})

@app.route("/upload", methods=["POST"])
def upload():
    if "file" not in request.files:
        return jsonify({"error": "CSV faylı tapılmadı (form field: file)"}), 400
    
    file = request.files["file"]
    if file.filename == "":
        return jsonify({"error": "Fayl seçilməyib"}), 400
    
    # Fayl növü yoxlanması
    if not file.filename.lower().endswith(('.csv', '.tsv')):
        return jsonify({"error": "Yalnız CSV/TSV faylları dəstəklənir"}), 400

    task_id = str(uuid.uuid4())
    filename = f"{task_id}__{secure_filename(file.filename)}"
    save_path = Path(UPLOAD_FOLDER) / filename
    
    try:
        file.save(save_path)
        logger.info(f"Fayl yükləndi: {filename}, ölçü: {save_path.stat().st_size} bytes")
    except Exception as e:
        logger.error(f"Fayl saxlama xətası: {e}")
        return jsonify({"error": f"Fayl saxlanmadı: {str(e)}"}), 500

    tasks[task_id] = {
        "status": "queued",
        "file": filename,
        "created_at": datetime.utcnow().isoformat() + "Z",
    }
    
    # Background thread başlat
    threading.Thread(
        target=process_csv_file, 
        args=(task_id, str(save_path)), 
        daemon=True,
        name=f"ProcessTask-{task_id[:8]}"
    ).start()
    
    return jsonify({"task_id": task_id, "status": "queued"})

@app.route("/progress/<task_id>", methods=["GET"])
def progress(task_id: str):
    task = tasks.get(task_id)
    if not task:
        return jsonify({"error": "Task tapılmadı"}), 404
    
    # Əlavə məlumat əlavə et
    response = dict(task)
    if task.get("status") == "processing":
        progress_pct = 0
        if task.get("total", 0) > 0:
            progress_pct = round((task.get("current_index", 0) / task["total"]) * 100, 1)
        response["progress_percentage"] = progress_pct
    
    return jsonify(response)

@app.route("/results/<task_id>", methods=["GET"])
def results(task_id: str):
    task = tasks.get(task_id)
    if not task:
        return jsonify({"error": "Task tapılmadı"}), 404
    
    if task.get("status") == "failed":
        return jsonify({"error": f"Task uğursuz oldu: {task.get('error', 'Naməlum səbəb')}"}), 400
    
    if "result_file" not in task:
        return jsonify({"error": "Task hələ tamamlanmayıb"}), 404
    
    result_path = os.path.join(RESULTS_FOLDER, task["result_file"])
    if not os.path.exists(result_path):
        return jsonify({"error": "Nəticə faylı tapılmadı"}), 404
    
    try:
        with open(result_path, 'r', encoding='utf-8') as f:
            data = json.loads(f.read())
        payload = {
            "data": data,
            "meta": task.get("meta", {}),
            "csv_url": f"/results/{task_id}.csv",
            "json_url": f"/results/{task_id}.json",
            "task_info": {
                "created_at": task.get("created_at"),
                "started_at": task.get("started_at"),
                "finished_at": task.get("finished_at"),
                "total_processed": len(data)
            }
        }
        return jsonify(payload)
    except Exception as e:
        logger.error(f"Nəticə oxuma xətası: {e}")
        return jsonify({"error": f"Nəticə oxunmadı: {e}"}), 500

@app.route("/results/<task_id>.json", methods=["GET"])
def download_json_file(task_id: str):
    task = tasks.get(task_id)
    if not task or "result_file" not in task:
        return jsonify({"error": "Task tapılmadı və ya tamamlanmayıb"}), 404
    
    file_path = os.path.join(RESULTS_FOLDER, task["result_file"])
    if not os.path.exists(file_path):
        return jsonify({"error": "JSON fayl tapılmadı"}), 404
    
    return send_from_directory(RESULTS_FOLDER, task["result_file"], as_attachment=True)

@app.route("/results/<task_id>.csv", methods=["GET"])
def download_csv_file(task_id: str):
    task = tasks.get(task_id)
    if not task or "csv_file" not in task:
        return jsonify({"error": "Task tapılmadı və ya tamamlanmayıb"}), 404
    
    file_path = os.path.join(RESULTS_FOLDER, task["csv_file"])
    if not os.path.exists(file_path):
        return jsonify({"error": "CSV fayl tapılmadı"}), 404
    
    return send_from_directory(RESULTS_FOLDER, task["csv_file"], as_attachment=True)

@app.route("/cancel/<task_id>", methods=["POST"])
def cancel_task(task_id: str):
    task = tasks.get(task_id)
    if not task:
        return jsonify({"error": "Task tapılmadı"}), 404
    
    if task.get("status") in ["done", "failed", "cancelled"]:
        return jsonify({"message": f"Task artıq {task['status']} vəziyyətindədir"}), 400
    
    tasks[task_id]["status"] = "cancelled"
    tasks[task_id]["cancelled_at"] = datetime.utcnow().isoformat() + "Z"
    logger.info(f"Task dayandırıldı: {task_id}")
    
    return jsonify({"message": "Task dayandırıldı"})

@app.route("/stats", methods=["GET"])
def stats():
    """Sistem statistikaları"""
    total_tasks = len(tasks)
    status_counts = {}
    for task in tasks.values():
        status = task.get("status", "unknown")
        status_counts[status] = status_counts.get(status, 0) + 1
    
    return jsonify({
        "total_tasks": total_tasks,
        "status_breakdown": status_counts,
        "gemini_enabled": bool(GOOGLE_API_KEY),
        "uptime": "running",  # Əsl uptime hesablamaq üçün start time saxlamaq lazım
    })

# Xəta idarəetməsi
@app.errorhandler(413)
def too_large(e):
    return jsonify({"error": "Fayl çox böyükdür (maksimum 50MB)"}), 413

@app.errorhandler(500)
def internal_error(e):
    logger.error(f"Internal server error: {e}")
    return jsonify({"error": "Daxili server xətası"}), 500

@app.errorhandler(404)
def not_found(e):
    return jsonify({"error": "Endpoint tapılmadı"}), 404

if __name__ == "__main__":
    print("🚀 Product Analyzer API başlanır...")
    print(f"📁 Upload folder: {UPLOAD_FOLDER}")
    print(f"📁 Results folder: {RESULTS_FOLDER}")
    print(f"📁 Logs folder: {LOGS_FOLDER}")
    print(f"🤖 Gemini AI: {'✅ Aktiv' if GOOGLE_API_KEY else '❌ Deaktiv'}")
    print("="*50)
    app.run(host="0.0.0.0", port=5000, debug=False)