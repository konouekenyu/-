"""正誤判定のテスト。  python -m tests.test_judge  （pytest でも動く）"""
from server.judge import is_correct

CASES = [
    ("徳川家康", "徳川家康", [], None, True),
    ("とくがわいえやす", "徳川家康", [], None, True),
    ("トクガワイエヤス", "徳川家康", [], None, True),
    ("徳川 家康", "徳川家康", [], None, True),
    ("富良野", "富良野市", ["富良野"], None, True),
    ("ふらのし", "富良野市", [], None, True),
    ("ＷＥＢＳＯＣＫＥＴ", "WebSocket", [], None, True),
    ("マーキュリー", "マーキュリー (惑星)", [], None, True),
    ("ベートーベン", "ベートーヴェン", ["ベートーベン"], None, True),
    ("豊臣秀吉", "徳川家康", [], None, False),
    ("", "徳川家康", [], None, False),
    ("ふらの", "富良野市", [], None, False),
]


def test_is_correct():
    for user, answer, aliases, reading, expected in CASES:
        assert is_correct(user, answer, aliases, reading) == expected, (user, answer)


if __name__ == "__main__":
    test_is_correct()
    print(f"OK {len(CASES)} 件")
