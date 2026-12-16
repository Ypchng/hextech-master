from aramhelper.ocr import normalize_text


def test_counts(store):
    assert len(store.augments) == 239
    assert len(store.champions) == 173
    assert store.augment(1054).name == "物法皆修"          # 国服简体名（CommunityDragon zh_cn）
    assert store.augment(1054).rarity == "kPrismatic"
    assert store.patch == "16.24"


def test_augment_matching(store):
    assert store.match_augment("物法皆修")[0] == 1054
    assert store.match_augment("物 法 皆 修")[0] == 1054      # OCR 字间空格
    assert store.match_augment("物法皆修。")[0] == 1054
    assert store.match_augment("Master of Duality")[0] == 1054
    assert store.match_augment("物法皆休")[0] == 1054        # 1 字 OCR 误差（模糊匹配）
    aid, score = store.match_augment("和这条消息完全无关的聊天内容")
    assert aid is None
    # 2~3 字短名只接受精确匹配，避免聊天里误伤
    short = next(a for a in store.augments.values() if len(normalize_text(a.name)) <= 3)
    assert store.match_augment(short.name)[0] == short.id
    aid2, _ = store.match_augment("这里出现了" + short.name + "两个字")
    assert aid2 is None


def test_champion_matching(store):
    assert store.match_champion("Swain") == 50
    assert store.match_champion("斯维因") == 50
    assert store.match_champion("诺克萨斯统领") == 50
    assert store.match_champion("MonkeyKing") == 62
    assert store.match_champion("齐天大圣") == 62
    assert store.match_champion("Fiddlesticks") == 9
    assert store.match_champion("不存在的英雄xyz") is None
    assert store.match_champion_display("诺克萨斯统领") == 50


def test_items(store):
    assert store.item_name(3115) == "纳什之牙"
    assert store.item_gold(3115) == 2900
    assert store.item_name(3089)  # 国服译名来自 DDragon zh_CN
