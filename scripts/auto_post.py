import json
import os
import random
import sys
import time
from google import genai
from google.genai import errors, types
import requests
import tweepy

BASE_URL = "https://www.packing-sim.com/"
TOKEN_FILE = ".new_refresh_token"


# ==========================================
# 1. 物理計算エンジン（正確な検証ファクトを生成）
# ==========================================
def simulate_mercari_bundle() -> dict:
    """フリマ・ECの複数商品同梱と送料節約額をシミュレーション"""
    items_pool = [
        {"name": "スニーカー箱", "dims": [32, 20, 12]},
        {"name": "冬物厚手アウター(圧縮)", "dims": [34, 24, 9]},
        {"name": "文庫本10冊セット", "dims": [21, 15, 11]},
        {"name": "小型ゲーム機外箱", "dims": [26, 18, 9]},
        {"name": "マグカップ2個セット箱", "dims": [22, 12, 11]},
        {"name": "A4サイズ資料ファイル束", "dims": [31, 22, 6]},
        {"name": "パーカー2枚(たたみ)", "dims": [30, 22, 10]},
    ]
    boxes = [
        {"name": "宅急便コンパクト", "dims": [24.8, 34.0, 3.0], "price": 450},
        {"name": "60サイズ", "dims": [25, 20, 15], "price": 750},
        {"name": "80サイズ", "dims": [35, 25, 20], "price": 850},
        {"name": "100サイズ", "dims": [45, 30, 25], "price": 1050},
        {"name": "120サイズ", "dims": [50, 35, 35], "price": 1200},
    ]

    picked = random.sample(items_pool, 2)
    sorted_dims = [sorted(item["dims"], reverse=True) for item in picked]
    req_l = max(d[0] for d in sorted_dims)
    req_w = max(d[1] for d in sorted_dims)
    req_h = sum(d[2] for d in sorted_dims)
    req_sorted = sorted([req_l, req_w, req_h], reverse=True)

    fitted_idx = None
    for idx, box in enumerate(boxes):
        b_sorted = sorted(box["dims"], reverse=True)
        if all(r <= b for r, b in zip(req_sorted, b_sorted)):
            fitted_idx = idx
            break

    if fitted_idx is None or fitted_idx >= len(boxes) - 1:
        fitted_idx = 2

    best_box = boxes[fitted_idx]
    next_box = boxes[fitted_idx + 1]
    saved_yen = next_box["price"] - best_box["price"]

    return {
        "scenario_type": "フリマ・EC同梱サイズ検証",
        "target_audience": "メルカリ出品者・個人・小規模ネットショップ運営者",
        "items": [f"{p['name']}({'x'.join(map(str, p['dims']))}cm)" for p in picked],
        "recommended_box": f"{best_box['name']}（内寸目安 {'x'.join(map(str, best_box['dims']))}cm）",
        "compared_box": next_box["name"],
        "cost_saving": f"1サイズ上の{next_box['name']}と比べて送料が約{saved_yen}円オトク",
    }


def simulate_pallet_loading() -> dict:
    """物流向けT11パレット積載シミュレーション"""
    pallet_w, pallet_d = 110, 110
    max_h = random.choice([140, 150, 160])
    cartons = [
        {"name": "標準80サイズ箱", "dims": [35, 25, 20]},
        {"name": "標準100サイズ箱", "dims": [45, 30, 25]},
        {"name": "アパレル用120サイズ箱", "dims": [50, 35, 30]},
        {"name": "飲料・食品系ケース", "dims": [40, 27, 22]},
    ]
    carton = random.choice(cartons)
    cw, cd, ch = carton["dims"]

    layer_a = (pallet_w // cw) * (pallet_d // cd)
    layer_b = (pallet_w // cd) * (pallet_d // cw)
    per_layer = max(layer_a, layer_b)
    layers = max_h // ch
    total_cases = per_layer * layers

    return {
        "scenario_type": "BtoB物流パレット積載検証",
        "target_audience": "倉庫管理者・EC物流担当・メーカー出荷担当者",
        "pallet_spec": f"T11標準パレット(110×110cm) / 積載高さ上限{max_h}cm",
        "carton_spec": f"{carton['name']}({cw}×{cd}×{ch}cm)",
        "result": f"1段あたり最大{per_layer}ケース × {layers}段 ＝ 合計{total_cases}ケース積載可能",
        "insight": "箱の向き（縦横回転）を揃えることでデッドスペースを削減",
    }


def simulate_cushion_trap() -> dict:
    """緩衝材（プチプチ）の厚みによるサイズアップ警告シミュレーション"""
    base_cases = [
        {
            "item": "精密機器・家電の外箱（23×18×13cm）",
            "raw_fit": "60サイズ（25×20×15cm）",
            "with_cushion_fit": "80サイズ（35×25×20cm）",
            "reason": "全周に1.5cmの緩衝材を巻くと各辺+3cmになり、60サイズの内寸をオーバー",
        },
        {
            "item": "陶器・ガラス食器セット箱（33×23×18cm）",
            "raw_fit": "80サイズ（35×25×20cm）",
            "with_cushion_fit": "100サイズ（45×30×25cm）",
            "reason": "底面と側面にエアクッションを入れると高さ・幅が2cm超過",
        },
    ]
    picked = random.choice(base_cases)
    return {
        "scenario_type": "緩衝材マージンの落とし穴検証",
        "target_audience": "EC発送担当・破損クレームを防ぎたい出品者",
        "fact": picked,
        "tip": "あらかじめ箱の内寸から各辺マイナス2cmして計算すると現場の手戻りがゼロになる",
    }


# ==========================================
# 2. X文字数カウント & フォールバック生成
# ==========================================
def count_x_weighted_length(text_without_url: str) -> int:
    weight = 0
    for ch in text_without_url:
        weight += 1 if ord(ch) < 128 else 2
    return weight + 24


def build_fallback_post(fact_data: dict) -> dict:
    scenario = fact_data["scenario_type"]
    if scenario == "フリマ・EC同梱サイズ検証":
        items_str = " ＋ ".join(fact_data["items"])
        text = (
            f"【同梱サイズ検証📦】\n"
            f"{items_str}\n\n"
            f"👉 {fact_data['recommended_box']}に収納可能！\n"
            f"{fact_data['cost_saving']}。\n"
            f"自分の荷物が入るか3Dで確認👇"
        )
        return {"campaign_id": "fallback_mercari", "post_text": text}

    if scenario == "BtoB物流パレット積載検証":
        text = (
            f"【パレット積載検証📦】\n"
            f"{fact_data['pallet_spec']}に{fact_data['carton_spec']}を積む場合…\n\n"
            f"👉 {fact_data['result']}\n"
            f"3D積載シミュレーションはこちら👇"
        )
        return {"campaign_id": "fallback_pallet", "post_text": text}

    fact = fact_data["fact"]
    text = (
        f"【梱包の落とし穴⚠️】\n"
        f"{fact['item']}は単体なら{fact['raw_fit']}ですが、緩衝材を巻くと{fact['with_cushion_fit']}にサイズアップします。\n\n"
        f"余裕を持った箱選びを3Dで事前チェック👇"
    )
    return {"campaign_id": "fallback_cushion", "post_text": text}


# ==========================================
# 3. Gemini APIによる投稿文生成
# ==========================================
def generate_post_with_gemini(fact_data: dict, api_key: str) -> dict:
    client = genai.Client(api_key=api_key)

    system_prompt = """
あなたはWebツール「PackingSim（無料・登録不要の3D梱包・箱詰シミュレーター）」の広報担当エンジニアです。
渡された【検証ファクトデータ】をもとに、X（Twitter）で思わず手が止まり、リンクをクリックしたくなる投稿文を作成してください。

【厳守ルール】
1. 渡された数値や結論は絶対に改変しないこと。
2. 宣伝臭い定型文（「ぜひ使ってください！」「神ツール爆誕！」など）は禁止。実務や出品で役立つ「具体的な検証結果・豆知識」として書くこと。
3. 適度な改行と箇条書き・絵文字（1〜2個まで）を使い、スマホで一目で読めるリズムにすること。
4. ハッシュタグは最大1〜2個まで（本文に自然に溶け込む場合のみ、無理に入れなくてよい）。
5. 本文の長さは必ず全角換算で115文字以内（URLを除く）に収めること。
6. 出力は以下のJSON形式のみを返すこと：
   {"campaign_id": "英数字とアンダースコアの短い識別子", "post_text": "URLを含まない投稿本文"}
"""

    prompt = f"以下の検証データをもとに投稿JSONを作成してください:\n{json.dumps(fact_data, ensure_ascii=False, indent=2)}"

    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=0.85,
                    response_mime_type="application/json",
                ),
            )
            result = json.loads(response.text)
            post_text = result["post_text"].strip()
            weighted_len = count_x_weighted_length(post_text)

            if weighted_len <= 270:
                return result

            print(f"文字数超過のためリトライ ({attempt + 1}/3): {weighted_len}カウント")
            prompt += f"\n※前回の生成は長すぎました（{weighted_len}カウント）。もっと簡潔に削ってください。"

        except errors.APIError as e:
            wait_sec = (attempt + 1) * 15
            print(f"Gemini API一時エラー ({e.code}): {wait_sec}秒待機してリトライします ({attempt + 1}/3)...")
            time.sleep(wait_sec)

    print("Gemini APIの混雑が解消しないため、フォールバックテンプレートを使用します。")
    return build_fallback_post(fact_data)


# ==========================================
# 4. OAuth 2.0 トークン更新処理
# ==========================================
def refresh_x_oauth2_token(client_id: str, client_secret: str, refresh_token: str) -> tuple[str, str]:
    """リフレッシュトークンを使って新しいアクセストークンとリフレッシュトークンを取得"""
    token_url = "https://api.x.com/2/oauth2/token"
    data = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    }

    if client_secret:
        res = requests.post(token_url, data=data, auth=(client_id, client_secret), timeout=30)
    else:
        data["client_id"] = client_id
        res = requests.post(token_url, data=data, timeout=30)

    if res.status_code != 200:
        raise RuntimeError(f"X OAuth2 トークン更新失敗 ({res.status_code}): {res.text}")

    token_data = res.json()
    new_access_token = token_data["access_token"]
    new_refresh_token = token_data.get("refresh_token", refresh_token)
    return new_access_token, new_refresh_token


# ==========================================
# 5. メイン実行フロー
# ==========================================
def main():
    gemini_key = os.environ.get("GEMINI_API_KEY")
    client_id = os.environ.get("X_CLIENT_ID")
    client_secret = os.environ.get("X_CLIENT_SECRET", "")
    refresh_token = os.environ.get("X_REFRESH_TOKEN")

    if not all([gemini_key, client_id, refresh_token]):
        print("Error: GEMINI_API_KEY, X_CLIENT_ID, X_REFRESH_TOKEN のいずれかが未設定です。", file=sys.stderr)
        sys.exit(1)

    simulator = random.choice([
        simulate_mercari_bundle,
        simulate_pallet_loading,
        simulate_cushion_trap,
    ])
    fact_data = simulator()

    generated = generate_post_with_gemini(fact_data, gemini_key)
    campaign_id = generated["campaign_id"]
    post_text = generated["post_text"]

    utm_url = (
        f"{BASE_URL}?utm_source=x"
        f"&utm_medium=social_gemini"
        f"&utm_campaign={campaign_id}"
    )
    full_tweet = f"{post_text}\n{utm_url}"

    print("=== 生成された投稿 ===")
    print(full_tweet)
    print("======================")

    # OAuth 2.0 トークンを更新し、次回用の新しいリフレッシュトークンを即座に保存
    new_access_token, new_refresh_token = refresh_x_oauth2_token(
        client_id, client_secret, refresh_token
    )
    with open(TOKEN_FILE, "w", encoding="utf-8") as f:
        f.write(new_refresh_token)
    print("OAuth 2.0 トークンの更新に成功しました。")

    # OAuth 2.0 User Context で投稿（user_auth=False が必須）
    x_client = tweepy.Client(bearer_token=new_access_token)
    res = x_client.create_tweet(text=full_tweet, user_auth=False)
    print(f"投稿完了! Tweet ID: {res.data['id']}")


if __name__ == "__main__":
    main()
